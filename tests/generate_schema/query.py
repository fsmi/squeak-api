from __future__ import annotations

from typing import Annotated, Union

import strawberry
from strawberry.schema.config import StrawberryConfig

from squeak_api.utils.gql_annotations import gql_field, gql_interface, gql_type

from .other import E as E0
from .other import TestScalar


@gql_type
class Query:
    scalar_field: TestScalar
    union_field: U

    @gql_field
    def test_fn(self) -> X:
        """
        Function docstring.
        """
        pass


# Test that the output is not generated for the wrong file,
# if a class with the same name as a graphql type is found.
class E:
    pass


@gql_interface
class Y:
    test_field_1: int


@gql_type
class X(Y):
    """
    Type docstring.
    """

    test_field_2: E0


@gql_type
class Z:
    dummy: int


U = Annotated[Union[X, Z], strawberry.union("U")]

schema = strawberry.Schema(
    Query,
    config=StrawberryConfig(scalar_map={
        TestScalar: strawberry.scalar(
            name="TestScalar",
            description="Scalar description.",
        )
    })
)
