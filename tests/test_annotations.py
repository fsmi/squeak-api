from __future__ import annotations

from enum import Enum

import strawberry

from squeak_api.utils.gql_annotations import (gql_enum, gql_field, gql_input,
                                              gql_interface, gql_mutation,
                                              gql_scalar, gql_type)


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


@gql_scalar
class A:
    CONSTANT = 1

    @classmethod
    def cls_method(cls):
        return 2

    @staticmethod
    def static_method():
        return 3


@gql_scalar(name="ClassScalar")
class B:
    CONSTANT = 4

    def __init__(self):
        self.val = 5

    def __str__(self):
        return str(self.val)


@gql_type
class QueryScalars:
    @gql_field
    def test(self) -> B:
        return B()


def test_class_scalar_wrapper():
    assert A.CONSTANT == 1
    assert A.cls_method() == 2
    assert A.static_method() == 3
    assert A.__name__ == "A"
    assert B.CONSTANT == 4
    assert B.__name__ == "B"


def test_class_scalar_query():
    schema = strawberry.Schema(QueryScalars)
    result = schema.execute_sync("{ test }")
    assert result.data["test"] == "5"


def test_class_scalar_name():
    schema = strawberry.Schema(QueryScalars)
    assert "B" not in str(schema)
    assert "ClassScalar" in str(schema)
