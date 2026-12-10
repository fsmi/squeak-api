"""
Custom scalars of the GraphQL-API, including parsing.
"""
from __future__ import annotations

import functools
import re
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, List, NewType, Optional, Tuple
from uuid import UUID

import langcodes
import strawberry
from strawberry.types.scalar import ScalarDefinition

if TYPE_CHECKING:
    from starlette.datastructures import UploadFile

    from squeak_api.config import RoundingMode
    Upload = UploadFile
else:
    import strawberry.file_uploads
    Upload = strawberry.file_uploads.Upload


scalar_map: Dict[object, ScalarDefinition] = {}


def _define_id_scalar(id_type: type) -> Any:
    scalar_map[id_type] = strawberry.scalar(
        name=str(id_type).split(".")[-1],
        serialize=lambda v: str(v),
        parse_value=lambda v: UUID(v),
        description="format: opaque string representation",
    )


# define scalar types for ids
DocumentId = NewType("DocumentId", UUID)
_define_id_scalar(DocumentId)

FacultyId = NewType("FacultyId", UUID)
_define_id_scalar(FacultyId)

LectureId = NewType("LectureId", UUID)
_define_id_scalar(LectureId)

ExaminerId = NewType("ExaminerId", UUID)
_define_id_scalar(ExaminerId)

OrderId = NewType("OrderId", UUID)
_define_id_scalar(OrderId)

DepositId = NewType("DepositId", UUID)
_define_id_scalar(DepositId)

UploadId = NewType("UploadId", UUID)
_define_id_scalar(UploadId)

RequestId = NewType("RequestId", UUID)
_define_id_scalar(RequestId)

PrinterId = NewType("PrinterId", UUID)
_define_id_scalar(PrinterId)

AccountingPositionId = NewType("AccountingPositionId", UUID)
_define_id_scalar(AccountingPositionId)

PaymentMethodId = NewType("PaymentMethodId", UUID)
_define_id_scalar(PaymentMethodId)

TransactionId = NewType("TransactionId", UUID)
_define_id_scalar(TransactionId)

PreparedUndoTransactionId = NewType("PreparedUndoTransactionId", UUID)
_define_id_scalar(PreparedUndoTransactionId)

BillingPointId = NewType("BillingPointId", UUID)
_define_id_scalar(BillingPointId)

InformationBannerId = NewType("InformationBannerId", UUID)
_define_id_scalar(InformationBannerId)

PrintJobId = NewType("PrintJobId", UUID)
_define_id_scalar(PrintJobId)
AuthProviderId = NewType("AuthProviderId", str)
_define_id_scalar(AuthProviderId)

CustomerId = NewType("CustomerId", UUID)
_define_id_scalar(CustomerId)

OrderHistoryId = NewType("OrderHistoryId", UUID)
_define_id_scalar(OrderHistoryId)

Url = NewType("Url", str)
scalar_map[Url] = strawberry.scalar(
    name="Url",
    description="format: RFC 3986 URL",
)


_SEMESTER_REGEX = re.compile(r"(WS|SS) ?(\d{2}|\d{4})$")


class SemesterKind(Enum):
    WS = "WS"
    SS = "SS"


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


scalar_map[Semester] = strawberry.scalar(
    name="Semester",
    description=r"format: (WS|SS) ?(\d{2}|\d{4})",
    serialize=lambda v: str(v),
    parse_value=lambda v: Semester.parse(v),
)


class Language:
    def __init__(self, language_tag: str):
        self.tag = language_tag

    def __str__(self) -> str:
        return self.tag

    def __repr__(self) -> str:
        return f"Language(\"{self.tag}\")"

    def __eq__(self, other: Any) -> bool:
        if type(other) is type(self):
            return bool(self.tag == other.tag)
        return False

    def __hash__(self) -> int:
        return hash(self.tag)

    @staticmethod
    def normalize(language: str) -> str:
        try:
            # hacky way to check whether this is a generally known language
            langcodes.Language.get(language).to_alpha3()
        except Exception:
            raise ValueError(f"Invalid or unknown language tag: {language}")
        return langcodes.standardize_tag(language, macro=True)


scalar_map[Language] = strawberry.scalar(
    name="Language",
    description="format: normalized language tag",
    serialize=lambda v: str(v),
    parse_value=lambda v: Language(v),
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


scalar_map[Money] = strawberry.scalar(
    name="Money",
    description=(
        "format: Int (signed)\n"
        "unit: Thousandth of a minor currency unit"
    ),
    serialize=lambda v: v.serialize(),
    parse_value=lambda v: Money.parse(v),
)


class CursorKind(Enum):
    # the names of the enum variants are used for
    # serialization/deserialization and therefore lowercase
    DOCUMENT = "document"
    ORDER = "order"
    UPLOAD = "upload"
    REQUEST = "request"
    DEPOSIT = "deposit"
    TRANSACTION = "transaction"
    INFORMATION_BANNER = "information_banner"
    ORDER_HISTORY = "order_history"


class Cursor:
    """
    Used for cursor-based pagination. Format is opaque for the client.

    Note that a cursor is always relative to the query where it was created.
    """
    # Internal format: CursorKind;timestamp;id(!CursorKind;timestamp;id)*
    # The position of the cursor is determined based on timestamp and id.
    # A cursor can consist of multiple elementary cursors, we call this a
    # "chained cursor". Also, some parts of a chained cursor might be null

    def __init__(
        self,
        kind: Optional[CursorKind],
        timestamp: Optional[datetime],
        id: Optional[UUID],
    ):
        assert (
            (not kind or isinstance(kind, CursorKind))
            and (not timestamp or isinstance(timestamp, datetime))
            and (not id or isinstance(id, UUID))
        )
        self.kind = kind
        self.timestamp = timestamp
        self.id = id
        self.child: Optional[Cursor] = None

    def __str__(self) -> str:
        if self.kind is None or self.timestamp is None or self.id is None:
            result = "null"
        else:
            result = (
                f"{self.kind.value};{self.timestamp.isoformat()};"
                f"{self.id}"
            )
        if self.child:
            result += f"!{self.child}"
        return result

    def __repr__(self) -> str:
        return (
            f"Cursor({self.kind}, {self.timestamp}, {self.id}, "
            f"{repr(self.child)})"
        )

    def __eq__(self, other: Any) -> bool:
        if type(other) is type(self):
            return bool(
                self.kind == other.kind
                and self.timestamp == other.timestamp
                and self.id == other.id
                and self.child == other.child
            )
        return False

    def __hash__(self) -> int:
        return hash((self.kind, self.timestamp, self.id, self.child))

    def to_list(self) -> List[Optional[Cursor]]:
        """Unpacks a chained cursor into a list of elementary cursors."""

        result: List[Optional[Cursor]]
        if self.kind is None or self.timestamp is None or self.id is None:
            result = [None]
        else:
            result = [Cursor(self.kind, self.timestamp, self.id)]
        if self.child:
            result += self.child.to_list()
        return result

    @staticmethod
    def from_list(list: List[Optional[Cursor]]) -> Cursor:
        """Creates a chained cursor from a list of elementary cursors."""

        cursor = list[0] or Cursor(None, None, None)
        if len(list) > 1:
            # create copy to not mutate the input
            cursor = Cursor(cursor.kind, cursor.timestamp, cursor.id)
            cursor.child = Cursor.from_list(list[1:])
        return cursor

    @staticmethod
    def parse(value: str) -> Cursor:
        list_of_cursors = value.split("!")
        result, valid = Cursor._parse_recursive(
            list_of_cursors[0], list_of_cursors[1:]
        )
        if not valid or len(list_of_cursors) > 5:
            raise ValueError(f"Invalid cursor: {value}")
        return result

    @staticmethod
    def _parse_recursive(
        value: str, children: List[str]
    ) -> Tuple[Cursor, bool]:
        # note: the returned bool checks whether any component is non-null
        any_non_null = False
        split = value.split(";", 2)
        if len(split) == 3:
            kind = CursorKind(split[0])
            timestamp = datetime.fromisoformat(split[1])
            id = UUID(split[2])
            result = Cursor(kind, timestamp, id)
        elif split == ["null"]:
            result = Cursor(None, None, None)
        else:
            raise ValueError(f"Invalid cursor: {value}")

        if len(children) > 0:
            result.child, any_non_null = Cursor._parse_recursive(
                children[0], children[1:]
            )
        return result, any_non_null or (len(split) == 3)


scalar_map[Cursor] = strawberry.scalar(
    name="Cursor",
    description="format: opaque",
    serialize=lambda v: str(v),
    parse_value=lambda v: Cursor.parse(v),
)

AuthProviderId = NewType("AuthProviderId", str)
scalar_map[AuthProviderId] = strawberry.scalar(
    name="AuthProviderId",
    description="format: clear",
    serialize=lambda v: str(v),
    parse_value=lambda v: str(v)
)
