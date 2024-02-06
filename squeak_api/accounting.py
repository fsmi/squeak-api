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

from sqlalchemy import func, select  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]
from strawberry.types import Info

from . import cfg
from .auth import Actor, UserData
from .database import all_deposits, transactions, uploads
from .document import Lecture
from .error import GeneralError, UserError
from .permission import Permission
from .scalars import (AccountingPositionId, BillingPointId, Cursor, Money,
                      TransactionId)
from .utils.gql_annotations import gql_enum, gql_field, gql_type

# necessary to break cyclic dependency
if TYPE_CHECKING:
    from .context import GQLContext
else:
    GQLContext = Any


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

    def applies_taxes(self) -> bool:
        return self in [
            TransactionType.EXAM_PRINTED,
            TransactionType.REWARD,
            TransactionType.ACCOUNTING_CORRECTION,
        ]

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
    def from_db_str(val: str) -> TransactionType:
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


def _record_transaction_impl(
    connection: Connection,
    value: Money,
    transaction_type: TransactionType,
    accounting_position: AccountingPositionId,
    actor: Actor,
    associated_tag: Optional[str] = None,
    lectures: Optional[List[Lecture]] = None,
    undo_data: Dict[UndoOperation, str] = {},
    storno_transaction: Optional[int] = None,
    override_taxes: Optional[int] = None,
) -> Transaction:
    taxes = 0
    if override_taxes is not None:
        taxes = override_taxes
    elif transaction_type.applies_taxes():
        taxes = _taxes_to_db(cfg.accounting.reduced_tax)
    stmt = transactions.insert().values(
        {
            "value": value.to_db(),
            "taxes": taxes,
            "transaction_type": transaction_type.to_db_str(),
            "accounting_position_id": accounting_position,
            "user_identifier": associated_tag,
            "username": actor.user and actor.user.username,
            "storno_id": storno_transaction,
            "undo_data": {
                op.to_db_str(): val for op, val in undo_data.items()
            },
        }
    ).returning(
        transactions.c.transaction_id,
        transactions.c.public_id,
        transactions.c.value,
        transactions.c.net_value,
        transactions.c.taxes,
        transactions.c.transaction_type,
        transactions.c.user_identifier,
        transactions.c.timestamp,
        transactions.c.undone,
        transactions.c.storno_id,
        transactions.c.username,
    )
    result = Transaction.from_db(connection.execute(stmt).one())
    result.lectures = lectures
    return result


def record_transaction(
    connection: Connection,
    value: Money,
    transaction_type: TransactionType,
    accounting_position: AccountingPositionId,
    actor: Actor,
    associated_tag: Optional[str] = None,
    lectures: Optional[List[Lecture]] = None,
    undo_data: Dict[UndoOperation, str] = {},
) -> Transaction:
    """
    Writes a new monetary transaction to the database. A positive value is
    considered a revenue, a negative value is considered an expenditure.
    The appropriate taxes are added depending on the transaction type.

    Optionally, the tag of the associated order/deposit can be specified for
    traceability. The result can also be linked to specified lectures, which
    allows e.g. to differentiate between deposit entries. Note that these are
    not written to the database.
    """
    transaction_type.check_sign(value)

    return _record_transaction_impl(
        connection,
        value,
        transaction_type,
        accounting_position,
        actor,
        associated_tag,
        lectures,
        undo_data,
    )


def undo_transaction(
    connection: Connection,
    transaction_id: TransactionId,
    actor: Actor,
) -> Transaction:
    # read the data of the transaction
    stmt = (
        select(
            transactions.c.transaction_id,
            transactions.c.value,
            transactions.c.net_value,
            transactions.c.taxes,
            transactions.c.transaction_type,
            transactions.c.accounting_position_id,
            transactions.c.user_identifier,
            transactions.c.undo_data,
        )
        .select_from(transactions)
        .where(transactions.c.public_id == transaction_id)
    )
    row = connection.execute(stmt).one_or_none()
    if row is None:
        raise UserError(GeneralError("UNDO_TRANSACTION_FAILED"))

    # undo any state changes related to this transaction by applying the undo
    # operations stored in "undo_data", while simultaneously calculating the
    # inverse operations (which would be needed to undo the new transaction)
    new_undo_data = {}
    try:
        for undo_op_name, value in row.undo_data.items():
            op = UndoOperation.from_db_str(undo_op_name)
            inverse_op_data = op.undo_and_get_inverse(connection, value)
            if inverse_op_data is not None:  # pragma: no cover
                new_op, new_val = inverse_op_data
                new_undo_data[new_op] = new_val

    except NoResultFound:
        raise UserError(GeneralError("UNDO_TRANSACTION_FAILED"))

    # The storno transaction is represented by the same transaction type
    # but inversed value.
    return _record_transaction_impl(
        connection,
        Money.from_db(row.value).inversed(),
        TransactionType.from_db_str(row.transaction_type),
        row.accounting_position_id,
        actor,
        row.user_identifier,
        undo_data=new_undo_data,
        storno_transaction=row.transaction_id,
        override_taxes=row.taxes,
    )
