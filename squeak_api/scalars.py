"""
Custom scalars of the GraphQL-API, including parsing.
"""
from __future__ import annotations

import decimal
import functools
import re
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, Any, NewType
from uuid import UUID

import strawberry

from squeak_api.utils.gql_annotations import gql_scalar

if TYPE_CHECKING:
    from squeak_api.config import RoundingMode


def _define_id_scalar(name: str) -> Any:
    return strawberry.scalar(
        NewType(name, UUID),
        serialize=lambda v: str(v),
        parse_value=lambda v: UUID(v),
        description="format: opaque string representation",
    )


# Using strawberry, we would need to set the type of custom scalars to `Any`.
# To avoid this, we separately define newtypes in case of type checking.
if TYPE_CHECKING:
    DocumentId = NewType("DocumentId", UUID)
    FacultyId = NewType("FacultyId", UUID)
    LectureId = NewType("LectureId", UUID)
    ExaminerId = NewType("ExaminerId", UUID)
    OrderId = NewType("OrderId", UUID)
    DepositId = NewType("DepositId", UUID)
    UploadId = NewType("UploadId", UUID)
    RequestId = NewType("RequestId", UUID)
    PrinterId = NewType("PrinterId", UUID)
    AccountingPositionId = NewType("AccountingPositionId", UUID)
    TransactionId = NewType("TransactionId", UUID)
    BillingPointId = NewType("BillingPointId", UUID)
    Url = NewType("Url", str)
else:
    DocumentId = _define_id_scalar("DocumentId")
    FacultyId = _define_id_scalar("FacultyId")
    LectureId = _define_id_scalar("LectureId")
    ExaminerId = _define_id_scalar("ExaminerId")
    OrderId = _define_id_scalar("OrderId")
    DepositId = _define_id_scalar("DepositId")
    UploadId = _define_id_scalar("UploadId")
    RequestId = _define_id_scalar("RequestId")
    PrinterId = _define_id_scalar("PrinterId")
    AccountingPositionId = _define_id_scalar("AccountingPositionId")
    TransactionId = _define_id_scalar("TransactionId")
    BillingPointId = _define_id_scalar("BillingPointId")
    Url = strawberry.scalar(
        NewType("Url", str),
        description="format: RFC 3986 URL",
    )


_SEMESTER_REGEX = re.compile(r"(WS|SS) ?(\d{2}|\d{4})$")


class SemesterKind(Enum):
    WS = "WS"
    SS = "SS"


@gql_scalar(
    serialize=lambda v: str(v),
    parse_value=lambda v: Semester.parse(v),
    description=r"format: (WS|SS) ?(\d{2}|\d{4})",
)
@functools.total_ordering
class Semester:
    def __init__(self, kind: SemesterKind, year: int):
        assert isinstance(kind, SemesterKind) and isinstance(year, int)
        self.kind = kind
        self.year = year

    def __str__(self) -> str:
        return f"{self.kind.name} {self.year:04}"

    def __repr__(self) -> str:
        return f"Semester({self.kind}, {self.year})"

    def __eq__(self, other: Any) -> bool:
        if type(other) is type(self):
            return bool(self.kind == other.kind and self.year == other.year)
        return False

    def __lt__(self, other: Any) -> bool:
        if type(other) is type(self):
            return self.year < other.year or (
                self.year == other.year
                and self.kind == SemesterKind.SS
                and other.kind == SemesterKind.WS
            )
        return NotImplemented

    def __hash__(self) -> int:
        return hash((self.kind, self.year))

    @staticmethod
    def parse(input: str) -> Semester:
        """Parses the GQL representation of a semester."""

        match = _SEMESTER_REGEX.match(input)
        if match:
            kind_group = match.groups()[0]
            year_group = match.groups()[1]
            if kind_group == "WS":
                kind = SemesterKind.WS
            else:
                assert kind_group == "SS"
                kind = SemesterKind.SS
            year = int(year_group)
            if year < 100:
                # normalize year if only two digits are used
                year += 2000
            return Semester(kind, year)
        raise ValueError(f"Invalid semester: {input}")

    @staticmethod
    def from_db_str(input: str) -> Semester:
        year = int(input[0:4])
        kind_str = input[4:6]
        if kind_str == "WS":
            kind = SemesterKind.WS
        else:
            assert kind_str == "SS"
            kind = SemesterKind.SS
        return Semester(kind, year)

    def to_db_str(self) -> str:
        return f"{self.year:04}{self.kind.name}"


@gql_scalar(
    serialize=lambda v: v.serialize(),
    parse_value=lambda v: Money.parse(v),
    description=(
        "format: Int (signed)\n"
        "unit: Thousandth of a minor currency unit"
    ),
)
@functools.total_ordering
class Money:
    FRACTION = 1000

    def __init__(self, value: Decimal):
        assert isinstance(value, Decimal), (
            "Money takes a Decimal not an integer or other type"
        )
        self.value = value

    def __str__(self) -> str:
        from . import cfg
        return f"{cfg.pricing.currency.symbol} {str(self.value)}"

    def __repr__(self) -> str:
        return f"Money({self.value!r})"

    def __eq__(self, other: Any) -> bool:
        if type(other) is type(self):
            return bool(self.value == other.value)
        return False

    def __lt__(self, other: Any) -> bool:
        if type(other) is type(self):
            return bool(self.value < other.value)
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self.value)

    def __add__(self, other: Money) -> Money:
        if type(other) is type(self):
            return Money(self.value + other.value)
        raise TypeError(f"expected type Money, got {type(other)}")

    def __sub__(self, other: Money) -> Money:
        if type(other) is type(self):
            return Money(self.value - other.value)
        raise TypeError(f"expected type Money, got {type(other)}")

    def serialize(self) -> int:
        from . import cfg
        return int((
            self.value
            * cfg.pricing.currency.minor_fraction
            * self.FRACTION
        ).to_integral_exact())

    def round(self, target: Money, mode: RoundingMode) -> Money:
        return Money((
                self.value / target.value
            ).to_integral_value(mode.to_decimal_mode())
            * target.value
        )

    def divide_and_round_to_minor(
        self, divisor: Decimal, mode: RoundingMode
    ) -> Money:
        with decimal.localcontext() as ctx:
            # we need to disable the trap for this operation since division can
            # not always be exact (e.g. 1/3)
            ctx.traps[decimal.Inexact] = False
            return Money(self.value / divisor).round_to_minor(mode)

    def round_to_minor(self, mode: RoundingMode) -> Money:
        from . import cfg
        return self.round(
            Money(Decimal(1) / cfg.pricing.currency.minor_fraction),
            mode,
        )

    def inversed(self) -> Money:
        return Money(-self.value)

    @classmethod
    def parse(cls, input: int) -> Money:
        from . import cfg
        return cls(
            Decimal(input)
            / cfg.pricing.currency.minor_fraction
            / cls.FRACTION
        )

    def to_db(self) -> int:
        from . import cfg
        from .error import GeneralError, UserError

        minor_currency_val = self.value * cfg.pricing.currency.minor_fraction
        if minor_currency_val != minor_currency_val.to_integral_value():
            raise UserError(GeneralError("INVALID_MONETARY_VALUE"))

        return int(minor_currency_val)

    @classmethod
    def from_db(cls, input: int) -> Money:
        from . import cfg
        return cls(
            Decimal(input)
            / cfg.pricing.currency.minor_fraction
        )

    def formatted(
        self, separator: str = ".", include_symbol: bool = True
    ) -> str:
        """Formats with the correct number of minor digits (e.g. "1,00 €")."""

        from . import cfg
        format_str = f"{{0:.{cfg.pricing.currency.minor_digits}f}}"
        result = format_str.format(self.value).replace(".", separator)
        if include_symbol:
            result += f" {cfg.pricing.currency.symbol}"
        return result


class CursorKind(Enum):
    # the names of the enum variants are used for
    # serialization/deserialization and therefore lowercase
    DOCUMENT = "document"
    ORDER = "order"
    UPLOAD = "upload"
    REQUEST = "request"
    DEPOSIT = "deposit"
    TRANSACTION = "transaction"


@gql_scalar(
    serialize=lambda v: str(v),
    parse_value=lambda v: Cursor.parse(v),
    description="format: opaque",
)
class Cursor:
    """
    Used for cursor-based pagination. Format is opaque for the client.

    Note that a cursor is always relative to the query where it was created.
    """
    # Internal format: CursorKind;timestamp;id
    # The position of the cursor is determined based on timestamp and id.

    def __init__(self, kind: CursorKind, timestamp: datetime, id: UUID):
        assert (
            isinstance(kind, CursorKind)
            and isinstance(timestamp, datetime)
            and isinstance(id, UUID)
        )
        self.kind = kind
        self.timestamp = timestamp
        self.id = id

    def __str__(self) -> str:
        return f"{self.kind.value};{self.timestamp.isoformat()};{self.id}"

    def __repr__(self) -> str:
        return f"Cursor({self.kind}, {self.timestamp}, {self.id})"

    def __eq__(self, other: Any) -> bool:
        if type(other) is type(self):
            return bool(
                self.kind == other.kind
                and self.timestamp == other.timestamp
                and self.id == other.id
            )
        return False

    def __hash__(self) -> int:
        return hash((self.kind, self.timestamp, self.id))

    @staticmethod
    def parse(value: str) -> Cursor:
        split = value.split(";", 2)
        if len(split) == 3:
            kind = CursorKind(split[0])
            timestamp = datetime.fromisoformat(split[1])
            id = UUID(split[2])
            return Cursor(kind, timestamp, id)
        raise ValueError(f"Invalid cursor: {value}")
