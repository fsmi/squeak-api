"""
Provides the implementation for all accounting related functionality.
Specifically, database tables related to accounting should be accessed only
through this module.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Tuple
from uuid import UUID

from sqlalchemy import func  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from strawberry.types import Info
from strawberry import Private

from squeak_api import models
from squeak_api.auth import UserData
from squeak_api.database import (accounting_positions, all_deposits,
                                 payment_methods, uploads)
from squeak_api.document import Lecture
from squeak_api.error import DataKind
from squeak_api.permission import Permission
from squeak_api.scalars import (AccountingPositionId, BillingPointId, Cursor,
                                Money, PaymentMethodId, TransactionId, PreparedUndoTransactionId)
from squeak_api.utils.gql_annotations import gql_enum, gql_field, gql_type
from squeak_api.utils.query import uuid_to_data

# necessary to break cyclic dependency
if TYPE_CHECKING:
    from squeak_api.context import GQLContext
else:
    GQLContext = Any


class TaxRate(Enum):
    FULL = "full"
    REDUCED = "reduced"
    NONE = "none"


@gql_enum
class TransactionType(Enum):
    """
    Different categories a transaction can belong to. Determines e.g.
    whether taxes are applied.
    """

    EXAM_PRINTED = "EXAM_PRINTED"
    DEPOSIT_TAKEN = "DEPOSIT_TAKEN"
    DEPOSIT_RETURNED = "DEPOSIT_RETURNED"
    REWARD = "REWARD"
    ACCOUNTING_CORRECTION = "ACCOUNTING_CORRECTION"
    DONATION = "DONATION"

    def tax_rate(self) -> TaxRate:
        match self:
            case (
                TransactionType.EXAM_PRINTED
                | TransactionType.REWARD
                | TransactionType.ACCOUNTING_CORRECTION
            ):
                return TaxRate.REDUCED
            case (
                TransactionType.DONATION
                | TransactionType.DEPOSIT_TAKEN
                | TransactionType.DEPOSIT_RETURNED
            ):
                return TaxRate.NONE

    def check_sign(self, money: Money) -> None:
        if (
            self == TransactionType.EXAM_PRINTED
            or self == TransactionType.DEPOSIT_TAKEN
        ):
            if money.value < 0:
                raise ValueError(
                    "Value must be non-negative "
                    f"for transaction of type {self.name}"
                )
        elif (
            self == TransactionType.DEPOSIT_RETURNED
            or self == TransactionType.REWARD
        ):
            if money.value > 0:
                raise ValueError(
                    "Value must be non-positive "
                    f"for transaction of type {self.name}"
                )

    def to_db_str(self) -> str:
        if self == TransactionType.EXAM_PRINTED:
            return "exam_printed"
        elif self == TransactionType.DEPOSIT_TAKEN:
            return "deposit_taken"
        elif self == TransactionType.DEPOSIT_RETURNED:
            return "deposit_returned"
        elif self == TransactionType.REWARD:
            return "reward"
        elif self == TransactionType.ACCOUNTING_CORRECTION:
            return "accounting_correction"
        else:
            assert self == TransactionType.DONATION
            return "donation"

    @staticmethod
    def from_db_str(val: str) -> "TransactionType":
        if val == "exam_printed":
            return TransactionType.EXAM_PRINTED
        elif val == "deposit_taken":
            return TransactionType.DEPOSIT_TAKEN
        elif val == "deposit_returned":
            return TransactionType.DEPOSIT_RETURNED
        elif val == "reward":
            return TransactionType.REWARD
        elif val == "accounting_correction":
            return TransactionType.ACCOUNTING_CORRECTION
        elif val == "donation":
            return TransactionType.DONATION
        else:
            raise ValueError(f"Invalid value: {val}")


@gql_type
class AccountingPosition:
    id: AccountingPositionId
    name: str

    @gql_field
    async def billing_points(
        self, info: Info[GQLContext, Any]
    ) -> List[BillingPoint]:
        """All billing points of this accounting position (newest first)."""

        return await info.context.billing_points_of_accounting_position.load(
            self.id
        )

    def __init__(self, id: AccountingPositionId, name: str):
        self.id = id
        self.name = name

    @staticmethod
    def from_db(row: Any) -> AccountingPosition:
        return AccountingPosition(
            AccountingPositionId(row.accounting_position_id), row.name
        )


@gql_type
class PaymentMethod:
    """
    Represents the payment method which is used in a transaction.
    """

    id: PaymentMethodId
    name: str
    can_payout: bool
    failure_prone: bool

    def __init__(
        self, 
        id: PaymentMethodId, 
        name: str, 
        can_payout: bool, 
        failure_prone: bool
    ):
        self.id = id
        self.name = name
        self.can_payout = can_payout
        self.failure_prone = failure_prone

    @staticmethod
    def from_db(row: Any) -> PaymentMethod:
        return PaymentMethod(
            PaymentMethodId(row.payment_method_id), 
            row.name, 
            row.can_payout,
            row.failure_prone
        )


@gql_type
class BillingPoint:
    """
    Represents a point in time where the accounting of a specific accounting
    position is done. Each billing point is associated to transactions of this
    accounting position, starting with the previous billing point.
    """

    id: BillingPointId
    timestamp: datetime.datetime

    def __init__(
        self,
        id: BillingPointId,
        timestamp: datetime.datetime,
    ):
        self.id = id
        self.timestamp = timestamp

    @staticmethod
    def from_db(row: Any) -> BillingPoint:
        return BillingPoint(
            BillingPointId(row.billing_point_id),
            row.timestamp,
        )


@gql_type
class Transaction:
    """
    A monetary transaction recorded for accounting. Once recorded, a
    transaction can not be modified. If a transaction needs to be undone,
    this can be achieved via a new (cancellation) transaction.
    """

    id: TransactionId
    value: Money = gql_field(
        """
        The pre-tax (brutto) value of the transaction. A positive sign
        represents revenue, a negative sign represents expenditure.
        """
    )
    net_value: Money = gql_field(
        """
        The net (netto) value of the transaction. A positive sign
        represents revenue, a negative sign represents expenditure.
        """
    )
    taxes: int = gql_field(
        """Taxes for this transaction as tenth percent (e.g. 70 = 7%)."""
    )
    associated_tag: Optional[str] = gql_field(
        """
        Tag of the order or deposit that is associated to the transaction.
        """
    )
    comment: Optional[str]
    # Note: In most cases, we could instead save the associated order of the
    # transaction which also contains the tag. However, this would not work
    # for deposits that are added retroactively.

    transaction_type: TransactionType
    timestamp: datetime.datetime
    is_undone: bool = gql_field(
        """
        True if this transaction is undone (specifically, this means it is not
        possible to undo the transaction again).
        """
    )
    username: Optional[str] = gql_field(
        """
        Username of user who performed the transaction (null if user was not
        logged in).
        """
    )
    lectures: Optional[List[Lecture]] = gql_field(
        """
        If the transaction is deposit taken/returned, contains the lectures
        associated to the deposit. This might be useful to distinguish
        between multiple deposits associated to the same order.

        Note: For transactions that are read from the database instead of being
        created by the current mutation, this field is always null.
        """
    )

    @gql_field
    def is_storno(self) -> bool:
        """
        True if this is a storno transaction, i.e. a transaction that undoes
        another transaction.
        """
        # Note: we could also provide the (public) id of the undone
        # transaction, which would best be implemented with a loader
        return self.storno_id is not None

    @gql_field(perm=Permission.QUERY_FINANCE_DATA, name="serialId")
    def serial_id_gql(self) -> int:
        """Each transaction has a serial id in ascending order."""
        return self.serial_id

    @gql_field(perm=Permission.ACCESS_USER_DATA)
    async def user(self, info: Info[GQLContext, Any]) -> Optional[UserData]:
        """
        User who performed the transaction (null if user was not logged in).
        """
        if self.username is not None:
            return await info.context.user_data.load(self.username)
        return None

    @gql_field
    async def accounting_position(
        self, info: Info[GQLContext, Any]
    ) -> AccountingPosition:
        return await info.context.accounting_position_of_transaction.load(
            self.serial_id
        )

    def __init__(
        self,
        id: TransactionId,
        serial_id: int,
        value: Money,
        net_value: Money,
        taxes: int,
        transaction_type: TransactionType,
        associated_tag: Optional[str],
        timestamp: datetime.datetime,
        is_undone: bool,
        storno_id: Optional[int],
        username: Optional[str],
        lectures: Optional[List[Lecture]] = None,
        comment: Optional[str] = None,
    ):
        assert (
            isinstance(id, UUID)
            and isinstance(serial_id, int)
            and isinstance(value, Money)
            and isinstance(net_value, Money)
            and isinstance(taxes, int)
            and isinstance(transaction_type, TransactionType)
            and (not associated_tag or isinstance(associated_tag, str))
            and isinstance(timestamp, datetime.datetime)
            and isinstance(is_undone, bool)
            and (not storno_id or isinstance(storno_id, int))
            and (not username or isinstance(username, str))
        )
        self.id = id
        self.serial_id = serial_id
        self.value = value
        self.net_value = net_value
        self.taxes = taxes
        self.transaction_type = transaction_type
        self.associated_tag = associated_tag
        self.timestamp = timestamp
        self.is_undone = is_undone
        self.storno_id = storno_id
        self.username = username
        self.lectures = lectures
        self.comment = comment

    @staticmethod
    def from_db(row: Any) -> Transaction:
        return Transaction(
            row.public_id,
            row.transaction_id,
            Money.from_db(row.value),
            Money.from_db(row.net_value),
            row.taxes,
            TransactionType.from_db_str(row.transaction_type),
            row.user_identifier,
            row.timestamp,
            row.undone,
            row.storno_id,
            row.username,
            comment=row.comment
        )

@gql_type
class TransactionList:
    """
    A list of transactions. Needed for endpoints that return either multiple
    transaction or an error, as lists can not be used directly in GQL unions.
    """

    def __init__(self, transactions: List[Transaction]):
        self.transactions = transactions

    transactions: List[Transaction]


@gql_type
class TransactionCursor:
    results: List[Transaction]
    cursor: Optional[Cursor]
    total_available: int = gql_field(
        """Number of available results (starting with the first result)."""
    )

    def __init__(
        self,
        results: List[Transaction],
        cursor: Optional[Cursor],
        total_available: int,
    ):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor
        self.total_available = total_available

@gql_type
class PreparedUndoTransaction:
    """
    A prepared undo transaction recorded for accounting to undo already made transactions.
    """

    id: PreparedUndoTransactionId
    """serial transaction id to be undone"""
    transaction_id: Private[int]

    value: Money = gql_field(
        """
        The pre-tax (brutto) value of the transaction. A positive sign
        represents revenue, a negative sign represents expenditure.
        """
    )
    taxes: int = gql_field(
        """Taxes for this transaction as tenth percent (e.g. 70 = 7%)."""
    )
    transaction_type: TransactionType
    username: Optional[str] = gql_field(
        """
        Username of user who performed the transaction (null if user was not
        logged in).
        """
    )
    payment_method_id: PaymentMethodId
    accounting_position_id: AccountingPositionId

    @gql_field(perm=Permission.QUERY_FINANCE_DATA, name="transactionSerialId")
    def serial_id_gql(self) -> int:
        """Each transaction has a serial id in ascending order."""
        return self.transaction_id

    @gql_field(perm=Permission.ACCESS_USER_DATA)
    async def user(self, info: Info[GQLContext, Any]) -> Optional[UserData]:
        """
        User who performed the transaction (null if user was not logged in).
        """
        if self.username is not None:
            return await info.context.user_data.load(self.username)
        return None

    @gql_field
    async def accounting_position(
        self, info: Info[GQLContext, Any]
    ) -> AccountingPosition:
        return await info.context.accounting_positions_of_prepared_undo_transactions.load(
            self.id
        )

    @gql_field
    async def payment_method(
        self, info: Info[GQLContext, Any]
    ) -> PaymentMethod:
        return await info.context.payment_methods_of_prepared_undo_transactions.load(
            self.id
        )

    def __init__(
        self,
        id: PreparedUndoTransactionId,
        transaction_id: int,
        value: Money,
        taxes: int,
        accounting_position_id: AccountingPositionId,
        payment_method_id: PaymentMethodId,
        transaction_type: TransactionType,
        username: Optional[str],
    ):
        assert (
            isinstance(id, UUID)
            and isinstance(transaction_id, int)
            and isinstance(value, Money)
            and isinstance(taxes, int)
            and isinstance(transaction_type, TransactionType)
            and isinstance(accounting_position_id, UUID)
            and isinstance(payment_method_id, UUID)
            and (not username or isinstance(username, str))
        )
        self.id = id
        self.transaction_id = transaction_id
        self.value = value
        self.taxes = taxes
        self.transaction_type = transaction_type
        self.username = username
        self.accounting_position_id = accounting_position_id
        self.payment_method_id = payment_method_id

    @staticmethod
    def from_db(row: Any) -> PreparedUndoTransaction:
        return PreparedUndoTransaction(
            PreparedUndoTransactionId(row.id),
            row.transaction_id,
            Money.from_db(row.value),
            row.taxes,
            row.accounting_position_id,
            row.payment_method_id,
            TransactionType.from_db_str(row.transaction_type),
            row.username,
        )

    @staticmethod
    def from_model(model: models.PreparedUndoTransactions) -> PreparedUndoTransaction:
        return PreparedUndoTransaction(
            model.prepared_undo_transaction_id,
            model.transaction_id,
            Money.from_db(model.value),
            model.taxes,
            AccountingPositionId(model.accounting_position_id),
            PaymentMethodId(model.payment_method_id),
            TransactionType.from_db_str(str(model.transaction_type.value)),
            model.username,
        )

@gql_type
class FinalizePreparedUndoTransaction:
    invoice_reverted: bool = gql_field(
        """
        Whether the previously created invoice could be reverted or 
        a new one was used to finalize the undo transactions.
        """
    )
    transactions: List[Transaction]

    def __init__(self, transactions: List[Transaction], invoice_reverted: bool):
        self.invoice_reverted = invoice_reverted
        self.transactions = transactions


@gql_type
class TransactionSummary:
    total_value: Money = gql_field(
        """Total (gross/brutto) value of included transactions."""
    )
    per_tax: List[ValueForTaxes] = gql_field(
        """Summed tax values for included transactions, per tax."""
    )
    per_type: List[ValueForType] = gql_field(
        """Summed values per type of transaction."""
    )

    def __init__(
        self,
        total_value: Money,
        taxes: Iterable[Tuple[int, Money]],
        types: Iterable[Tuple[TransactionType, Money, Money]],
    ):
        self.total_value = total_value
        self.per_tax = [ValueForTaxes(t, v) for t, v in taxes if v.value != 0]
        self.per_type = [ValueForType(t, v, n) for t, v, n in types]


@gql_type
class ValueForTaxes:
    taxes: int
    value: Money

    def __init__(self, taxes: int, value: Money):
        self.taxes = taxes
        self.value = value


@gql_type
class ValueForType:
    transaction_type: TransactionType
    value: Money
    net_value: Money

    def __init__(
        self,
        transaction_type: TransactionType,
        value: Money,
        net_value: Money
    ):
        self.transaction_type = transaction_type
        self.value = value
        self.net_value = net_value


@gql_type
class DepositConfiscationResult:
    """The result of a deposit confiscation."""

    number_of_deposits: int = gql_field(
        """Total number of confiscated deposits."""
    )
    value: Money = gql_field(
        """Total (gross/brutto) value of confiscated deposits."""
    )
    net_value: Money = gql_field(
        """Total net value of the confiscation."""
    )
    taxes: int = gql_field(
        """
        Taxes that were applied to this confiscation as tenth percent
        (e.g. 70 = 7%).
        """
    )

    def __init__(
        self,
        number_of_deposits: int,
        value: Money,
        net_value: Money,
        taxes: int,
    ):
        self.number_of_deposits = number_of_deposits
        self.value = value
        self.net_value = net_value
        self.taxes = taxes


class UndoOperation(Enum):
    """
    An operation that defines state that needs to be reset when undoing a
    transaction.
    """

    DEPOSIT_AVAILABLE = "DEPOSIT_AVAILABLE"
    DEPOSIT_UNAVAILABLE = "DEPOSIT_UNAVAILABLE"
    REWARD_AVAILABLE = "REWARD_AVAILABLE"
    REWARD_UNAVAILABLE = "REWARD_UNAVAILABLE"
    DEPOSIT_DELETED = "DEPOSIT_DELETED"
    DEPOSIT_RESTORED = "DEPOSIT_RESTORED"

    def undo_and_get_inverse(
        self, connection: Connection, value: str
    ) -> Optional[Tuple[UndoOperation, str]]:
        """
        Undo a state change specified by this operation. Returns the inverse
        operation, i.e. an operation to undo this one (if any is available).
        """

        if self in [
            UndoOperation.DEPOSIT_AVAILABLE,
            UndoOperation.DEPOSIT_UNAVAILABLE,
        ]:
            upload_id = UUID(value)
            if self == UndoOperation.DEPOSIT_AVAILABLE:
                available = True
                inverse = UndoOperation.DEPOSIT_UNAVAILABLE
            else:
                available = False
                inverse = UndoOperation.DEPOSIT_AVAILABLE
            stmt = (
                uploads.update()
                .where(
                    uploads.c.upload_id == upload_id,
                    uploads.c.deposit_available != available,
                )
                .values(deposit_available=available)
                # return id so we can check whether the update was successful
                .returning(uploads.c.upload_id)
            )
            connection.execute(stmt).one()
            return inverse, value

        elif self in [
            UndoOperation.REWARD_AVAILABLE,
            UndoOperation.REWARD_UNAVAILABLE,
        ]:
            upload_id = UUID(value)
            if self == UndoOperation.REWARD_AVAILABLE:
                available = True
                inverse = UndoOperation.REWARD_UNAVAILABLE
            else:
                available = False
                inverse = UndoOperation.REWARD_AVAILABLE
            stmt = (
                uploads.update()
                .where(
                    uploads.c.upload_id == upload_id,
                    uploads.c.reward_available != available,
                )
                .values(reward_available=available)
                # return id so we can check whether the update was successful
                .returning(uploads.c.upload_id)
            )
            connection.execute(stmt).one()
            return inverse, value

        else:
            assert self in [
                UndoOperation.DEPOSIT_DELETED,
                UndoOperation.DEPOSIT_RESTORED,
            ]
            deposit_id = UUID(value)
            if self == UndoOperation.DEPOSIT_DELETED:
                deleted = True
                inverse = UndoOperation.DEPOSIT_RESTORED
            else:
                deleted = False
                inverse = UndoOperation.DEPOSIT_DELETED
            stmt = (
                all_deposits.update()
                .where(
                    all_deposits.c.deposit_id == deposit_id,
                    (all_deposits.c.deleted == None) == deleted,  # noqa: E711
                    # all_deposits.is_deleted != deleted
                )
                .values(deleted=func.now() if deleted else None)
                # return id so we can check whether the update was successful
                .returning(all_deposits.c.deposit_id)
            )
            connection.execute(stmt).one()
            return inverse, value

    def to_db_str(self) -> str:
        return self.name

    @staticmethod
    def from_db_str(value: str) -> UndoOperation:
        return UndoOperation[value]


def _taxes_to_db(taxes: Decimal) -> int:
    return int((taxes * 1000).to_integral_exact())


def _accounting_position_id_to_data(
        id: AccountingPositionId
) -> Dict[str, str]:
    return uuid_to_data(
        accounting_positions,
        id,
        "accounting_position_id",
        DataKind.ACCOUNTING_POSITION,
    )


def _payment_method_id_to_data(id: PaymentMethodId) -> Dict[str, str]:
    return uuid_to_data(
        payment_methods, id, "payment_method_id", DataKind.PAYMENT_METHOD
    )
