"""
Custom scalars of the GraphQL-API, including parsing.

Note: Scalars in Strawberry are currently not compatible with mypy
(see https://github.com/strawberry-graphql/strawberry/issues/767).
Therefore, we need to introduce a separate type for internal use.
(Naming: Scalar -> ScalarType, the reexport in __init__.py removes
the suffix)
"""
from __future__ import annotations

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
DocumentId = _define_uuid_scalar("DocumentId")

FacultyIdType = NewType("FacultyIdType", UUID)
FacultyId = _define_uuid_scalar("FacultyId")

LectureIdType = NewType("LectureIdType", UUID)
LectureId = _define_uuid_scalar("LectureId")

ExaminerIdType = NewType("ExaminerIdType", UUID)
ExaminerId = _define_uuid_scalar("ExaminerId")

UrlType = NewType("UrlType", str)
Url = strawberry.scalar(
    NewType("Url", str),
    description="format: RFC 3986 URL",
)
