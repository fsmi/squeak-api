"""
The gql_* functions replace the corresponding strawberry annotations
and allow to include docstrings in the generated graphql schema.
Note that for a plain field (i.e. not a function), gql_doc and not gql_field
must be used.
"""

import inspect
from enum import EnumMeta
from typing import Any, List, Optional, Type

import strawberry
from strawberry.permission import BasePermission


def gql_type(
    cls: Optional[type] = None,
    *,
    name: Optional[str] = None,
    is_input: bool = False,
    is_interface: bool = False,
) -> Any:
    """Can be used instead of strawberry.type to include docstrings."""

    def wrap(cls: type) -> Any:
        doc = None
        if cls.__doc__:
            doc = inspect.cleandoc(cls.__doc__)

        # We need "type: ignore" to allow None values, because the function
        # signature of strawberry.type is a bit weird (and probably not
        # intended to be called from a wrapper).
        return strawberry.type(
            cls,
            name=name,  # type: ignore
            is_input=is_input,
            is_interface=is_interface,
            description=doc,  # type: ignore
        )

    if cls is None:
        return wrap

    return wrap(cls)


def gql_interface(
    cls: Optional[type] = None, *, name: Optional[str] = None
) -> Any:
    """Can be used instead of strawberry.interface to include docstrings."""
    return gql_type(cls, name=name, is_interface=True)


def gql_input(
    cls: Optional[type] = None, *, name: Optional[str] = None
) -> Any:
    """Can be used instead of strawberry.input to include docstrings."""
    return gql_type(cls, name=name, is_input=True)


def gql_enum(
    cls: Optional[EnumMeta] = None, *, name: Optional[str] = None
) -> Any:
    """
    Can be used instead of strawberry.enum to include docstrings.

    Note: Strawberry currently doesn't support descriptions for enum values.
    Blocking PR: https://github.com/strawberry-graphql/strawberry/pull/1026
    """

    def wrap(cls: EnumMeta) -> Any:
        doc = None
        if cls.__doc__:
            doc = inspect.cleandoc(cls.__doc__)

        return strawberry.enum(cls, name=name, description=doc)

    if cls is None:
        return wrap

    return wrap(cls)


def gql_field(
    resolver: Optional[Any] = None,
    *,
    name: Optional[str] = None,
    permission_classes: Optional[List[Type[BasePermission]]] = None,
) -> Any:
    """
    Can be used instead of strawberry.field to include docstrings
    (but only on functions).
    """

    def wrap(resolver: type) -> Any:
        doc = None
        if resolver.__doc__:
            doc = inspect.cleandoc(resolver.__doc__)

        return strawberry.field(
            resolver,
            name=name,
            description=doc,
            permission_classes=permission_classes,
        )

    if resolver is None:
        return wrap

    return wrap(resolver)


def gql_doc(description: str) -> Any:
    """
    Defines the description for a graphql field.
    """
    doc = inspect.cleandoc(description)

    return strawberry.field(description=doc)
