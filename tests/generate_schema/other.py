from __future__ import annotations

from enum import Enum
from typing import NewType

import strawberry

from squeak_api.utils.gql_annotations import gql_enum


@gql_enum
class E(Enum):
    """Enum description."""

    ZERO = "ZERO"


class Helper:
    pass


TestScalar = strawberry.scalar(
    NewType("TestScalar", int),
    description="Scalar description.",
)
