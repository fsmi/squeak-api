from __future__ import annotations

from enum import Enum

import strawberry

from squeak_api.utils.gql_annotations import (gql_enum, gql_field, gql_input,
                                              gql_interface, gql_mutation,
                                              gql_type)


@gql_type
class Query:
    """
    Type docstring.
    """

    test_field: int = gql_field(
        """
        Field docstring.
        """
    )

    @gql_field
    def test_fn(self, input: X) -> Y:
        """
        Function docstring.
        """
        pass

    @gql_field(name="testFn2")
    def second_test_fn(self) -> Z:
        pass


@gql_type
class Mutation:
    @gql_mutation
    def mutation(self) -> int:
        pass


@gql_enum
class E1(Enum):
    """
    Enum docstring.
    """

    ZERO = "ZERO"


@gql_enum(name="E2")
class E2(Enum):
    __doc__ = None
    ONE = "ONE"


@gql_input(name="X")
class X:
    """
    Input docstring.
    """

    test_field: E1


@gql_interface
class Y:
    """
    Interface docstring.
    """

    test_field: int


@gql_type
class Z(Y):
    test_field_2: E2


expected_schema_result = '''"""Enum docstring."""
enum E1 {
  ZERO
}

enum E2 {
  ONE
}

type Mutation {
  mutation: Int!
}

"""Type docstring."""
type Query {
  """Field docstring."""
  testField: Int!

  """Function docstring."""
  testFn(input: X!): Y!
  testFn2: Z!
}

"""Input docstring."""
input X {
  testField: E1!
}

"""Interface docstring."""
interface Y {
  testField: Int!
}

type Z implements Y {
  testField: Int!
  testField2: E2!
}'''


def test_annotation_wrappers():
    schema = strawberry.Schema(Query, Mutation)
    assert str(schema) == expected_schema_result
