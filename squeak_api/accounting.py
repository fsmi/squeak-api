"""
Provides the implementation for all accounting related functionality.
Specifically, database tables related to accounting should be accessed only
through this module.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from enum import Enum
from typing import Any, List, Optional

from sqlalchemy.engine.base import Connection  # type: ignore[import]

from . import cfg
from .database import transactions
from .document import Lecture
from .scalars import AccountingPositionId, Money
from .utils.gql_annotations import gql_enum, gql_field, gql_type


@gql_enum
class TransactionType(Enum):
    """
    Different categories a transaction can belong to. Determines e.g.
    whether taxes are applied.
    """

    EXAM_PRINTED = "EXAM_PRINTED"
    DEPOSIT_TAKEN = "DEPOSIT_TAKEN"
    DEPOSIT_RETURNED = "DEPOSIT_RETURNED"
    ACCOUNTING_CORRECTION = "ACCOUNTING_CORRECTION"
    DONATION = "DONATION"

    def applies_taxes(self) -> bool:
        return self in [
            TransactionType.EXAM_PRINTED,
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
        elif self == TransactionType.DEPOSIT_RETURNED:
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
        elif val == "accounting_correction":
            return TransactionType.ACCOUNTING_CORRECTION
        elif val == "donation":
            return TransactionType.DONATION
        else:
            raise ValueError(f"Invalid value: {val}")


@gql_type
class Transaction:
    """
    A monetary transaction recorded for accounting. Once recorded, a
    transaction can not be modified. If a transaction needs to be undone,
    this can be achieved via a new (cancellation) transaction.
    """

    id: int
    value: Money = gql_field(
        """
        The monetary value of the transaction. A positive sign represents
        revenue, a negative sign represents expenditure.
        """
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
    lectures: Optional[List[Lecture]] = gql_field(
        """
        If the transaction is deposit taken/returned, contains the lectures
        associated to the deposit. This might be useful to distinguish
        between multiple deposits associated to the same order.
        """
    )

    def __init__(
        self,
        id: int,
        value: Money,
        transaction_type: TransactionType,
        associated_tag: Optional[str],
        timestamp: datetime.datetime,
        lectures: Optional[List[Lecture]] = None,
    ):
        assert (
            isinstance(id, int)
            and isinstance(value, Money)
            and isinstance(transaction_type, TransactionType)
            and (not associated_tag or isinstance(associated_tag, str))
            and isinstance(timestamp, datetime.datetime)
        )
        self.id = id
        self.value = value
        self.transaction_type = transaction_type
        self.associated_tag = associated_tag
        self.timestamp = timestamp
        self.lectures = lectures

    @staticmethod
    def from_db(row: Any) -> Transaction:
        return Transaction(
            row.transaction_id,
            Money.from_db(row.value),
            TransactionType.from_db_str(row.transaction_type),
            row.user_identifier,
            row.timestamp,
        )


def _taxes_to_db(taxes: Decimal) -> int:
    return int((taxes * 1000).to_integral_exact())


def record_transaction(
    connection: Connection,
    value: Money,
    transaction_type: TransactionType,
    accounting_position: AccountingPositionId,
    username: Optional[str],
    associated_tag: Optional[str] = None,
    lectures: Optional[List[Lecture]] = None,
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

    if username is None:
        # this should be prevented by the permission configuration of the
        # server, hence we can consider it an internal error
        raise ValueError("Tried to record transaction without login.")

    transaction_type.check_sign(value)
    taxes = 0
    if transaction_type.applies_taxes():
        taxes = _taxes_to_db(cfg.accounting.reduced_tax)
    stmt = transactions.insert(
        {
            "value": value.to_db(),
            "taxes": taxes,
            "transaction_type": transaction_type.to_db_str(),
            "accounting_position_id": accounting_position,
            "user_identifier": associated_tag,
            "username": username,
        }
    ).returning(
        transactions.c.transaction_id,
        transactions.c.value,
        transactions.c.transaction_type,
        transactions.c.user_identifier,
        transactions.c.timestamp,
    )
    result = Transaction.from_db(connection.execute(stmt).one())
    result.lectures = lectures
    return result
