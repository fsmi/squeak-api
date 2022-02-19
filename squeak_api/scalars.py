"""
Custom scalars of the GraphQL-API, including parsing.

Note: Scalars in Strawberry are currently not compatible with mypy
(see https://github.com/strawberry-graphql/strawberry/issues/767).
Therefore, we need to introduce a separate type for internal use.
(Naming: Scalar -> ScalarType, the reexport in __init__.py removes
the suffix)
"""
from __future__ import annotations

import functools
import re
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any, NewType
from uuid import UUID

import strawberry


def _define_uuid_scalar(name: str) -> Any:
    return strawberry.scalar(
        NewType(name, UUID),
        serialize=lambda v: str(v),
        parse_value=lambda v: UUID(v),
        description="format: UUID string representation",
    )


DocumentIdType = NewType("DocumentIdType", UUID)
DocumentId: Any = _define_uuid_scalar("DocumentId")

FacultyIdType = NewType("FacultyIdType", UUID)
FacultyId: Any = _define_uuid_scalar("FacultyId")

LectureIdType = NewType("LectureIdType", UUID)
LectureId: Any = _define_uuid_scalar("LectureId")

ExaminerIdType = NewType("ExaminerIdType", UUID)
ExaminerId: Any = _define_uuid_scalar("ExaminerId")

OrderIdType = NewType("OrderIdType", UUID)
OrderId: Any = _define_uuid_scalar("OrderId")

DepositIdType = NewType("DepositIdType", UUID)
DepositId: Any = _define_uuid_scalar("DepositId")

UploadIdType = NewType("UploadIdType", UUID)
UploadId: Any = _define_uuid_scalar("UploadId")

UrlType = NewType("UrlType", str)
Url: Any = strawberry.scalar(
    NewType("Url", str),
    description="format: RFC 3986 URL",
)


_SEMESTER_REGEX = re.compile(r"(WS|SS) ?(\d{2}|\d{4})$")


class SemesterKind(Enum):
    WS = "WS"
    SS = "SS"


@functools.total_ordering
class SemesterType:
    def __init__(self, kind: SemesterKind, year: int):
        assert isinstance(kind, SemesterKind) and isinstance(year, int)
        self.kind = kind
        self.year = year

    def __str__(self) -> str:
        return f"{self.kind.name} {self.year:04}"

    def __repr__(self) -> str:
        return f"SemesterType({self.kind}, {self.year})"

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
    def parse(input: str) -> SemesterType:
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
            return SemesterType(kind, year)
        raise ValueError(f"Invalid semester: {input}")

    @staticmethod
    def from_db_str(input: str) -> SemesterType:
        year = int(input[0:4])
        kind_str = input[4:6]
        if kind_str == "WS":
            kind = SemesterKind.WS
        else:
            assert kind_str == "SS"
            kind = SemesterKind.SS
        return SemesterType(kind, year)

    def to_db_str(self) -> str:
        return f"{self.year:04}{self.kind.name}"


Semester: Any = strawberry.scalar(
    NewType("Semester", SemesterType),
    serialize=lambda v: str(v),
    parse_value=lambda v: SemesterType.parse(v),
    description=r"format: (WS|SS) ?(\d{2}|\d{4})",
)


@functools.total_ordering
class MoneyType:
    FRACTION = 1000

    def __init__(self, value: Decimal):
        assert isinstance(value, Decimal), (
            "MoneyType takes a Decimal not an integer or other type"
        )
        self.value = value

    def __str__(self) -> str:
        from . import cfg
        return f"{cfg.pricing.currency.symbol} {str(self.value)}"

    def __repr__(self) -> str:
        return f"MoneyType({self.value!r})"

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

    def serialize(self) -> int:
        from . import cfg
        return int((
            self.value
            * cfg.pricing.currency.minor_fraction
            * self.FRACTION
        ).to_integral_exact())

    @classmethod
    def parse(cls, input: int) -> MoneyType:
        from . import cfg
        return cls(
            Decimal(input)
            / cfg.pricing.currency.minor_fraction
            / cls.FRACTION
        )

    @classmethod
    def from_db(cls, input: int) -> MoneyType:
        from . import cfg
        return cls(
            Decimal(input)
            / cfg.pricing.currency.minor_fraction
        )


Money: Any = strawberry.scalar(
    NewType("Money", MoneyType),
    serialize=lambda v: v.serialize(),
    parse_value=lambda v: MoneyType.parse(v),
    description=(
        "format: Int (signed)\n"
        "unit: Thousandth of a minor currency unit"
    ),
)


class CursorKind(Enum):
    # the names of the enum variants are used for
    # serialization/deserialization and therefore lowercase
    DOCUMENT = "document"
    ORDER = "order"
    UPLOAD = "upload"
    DEPOSIT = "deposit"


class CursorType:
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
        return f"CursorType({self.kind}, {self.timestamp}, {self.id})"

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
    def parse(value: str) -> CursorType:
        split = value.split(";", 2)
        if len(split) == 3:
            kind = CursorKind(split[0])
            timestamp = datetime.fromisoformat(split[1])
            id = UUID(split[2])
            return CursorType(kind, timestamp, id)
        raise ValueError(f"Invalid cursor: {value}")


Cursor: Any = strawberry.scalar(
    NewType("Cursor", CursorType),
    serialize=lambda v: str(v),
    parse_value=lambda v: CursorType.parse(v),
    description="format: opaque",
)
