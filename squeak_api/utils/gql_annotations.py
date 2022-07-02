"""
The gql_* functions replace the corresponding strawberry annotations
and allow to include docstrings in the generated graphql schema.
"""

import inspect
from copy import deepcopy
from enum import EnumMeta
from typing import (TYPE_CHECKING, Any, Callable, List, Optional, TypeVar,
                    Union, overload)

import strawberry
from strawberry.field import StrawberryField
from strawberry.permission import BasePermission
from strawberry.types import Info

from squeak_api.permission import Access, Permission

from . import GQL_COMMENT_LINE_LENGTH
from .general import break_line

# necessary to break cyclic dependency
if TYPE_CHECKING:
    from squeak_api.context import GQLContext
else:
    from typing import Any as GQLContext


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


# Because gql_field might have a different return type depending ont he input,
# we need overloads for typing it correctly.

VariadicCallable = Callable  # type: ignore[type-arg]
T = TypeVar("T", bound=VariadicCallable)


@overload
def gql_field(
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
) -> Callable[[T], StrawberryField]:
    ...


@overload
def gql_field(
    resolver_or_doc: str,
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
) -> Any:
    ...


@overload
def gql_field(
    resolver_or_doc: VariadicCallable,
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
) -> StrawberryField:
    ...


def gql_field(
    resolver_or_doc: Optional[Union[str, VariadicCallable]] = None,
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
) -> Any:
    """
    Can be used instead of strawberry.field to include docstrings
    on functions.

    Alternatively, it can be used on the right side of a field declaration
    with the docstring as the first parameter.

    :param name: explicitly sets the GQL name of the field
    :param perm: permission that is required to access this field
    """

    return _field_or_mutation(resolver_or_doc, name, perm, False)


@overload
def gql_mutation(
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
    impl: Any = None,
) -> Callable[[T], StrawberryField]:
    ...


@overload
def gql_mutation(
    resolver_or_doc: VariadicCallable,
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
    impl: Any = None,
) -> StrawberryField:
    ...


def gql_mutation(
    resolver_or_doc: Optional[Union[str, VariadicCallable]] = None,
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
    impl: Any = None,
) -> Any:
    """
    Can be used instead of strawberry.mutation to include docstrings
    on functions.

    :param name: explicitly sets the GQL name of the mutation
    :param perm: permission that is required to access this mutation
    :param impl: function annotated with "possible_errors" that is used to
        automatically add the error codes to the documentation
    """
    error_codes = []
    if impl is not None:
        if not hasattr(impl, "errors"):
            raise ValueError(
                'missing @possible_errors annotation for "impl" argument'
            )
        error_codes = impl.errors

    return _field_or_mutation(resolver_or_doc, name, perm, True, error_codes)


def _field_or_mutation(
    resolver_or_doc: Optional[Union[str, VariadicCallable]],
    name: Optional[str],
    perm: Optional[Permission],
    is_mutation: bool,
    error_codes: List[str] = []
) -> Any:
    """Provides the implementation for gql_field and gql_mutation."""

    strawberry_decorator = strawberry.field
    if is_mutation:
        strawberry_decorator = strawberry.mutation

    permissions = []
    directives: List[Any] = []
    if perm is not None:
        msg = f"Access denied. Required permission: {perm.value}"

        # strawberry.field only accepts classes to define permissions.
        # Thus, we need a bit of metaprogramming to define the permission
        # within the decorator.
        PermissionClass = type(
            "Permission_" + perm.name,
            (BasePermission,),
            dict(message=msg, perm=perm, has_permission=_has_permission),
        )
        permissions = [PermissionClass]
        directives = [Access(perm)]

    def wrap(resolver: VariadicCallable) -> Any:
        doc = None
        if resolver.__doc__:
            doc = inspect.cleandoc(resolver.__doc__)
            if len(error_codes) > 0:
                doc += "\n\n"
                doc += "Possible errors:\n"
                error_line = f"  {', '.join(error_codes)}"
                doc += break_line(error_line, GQL_COMMENT_LINE_LENGTH)

        return strawberry_decorator(
            resolver,
            name=name,
            description=doc,
            permission_classes=permissions,
            directives=directives,
        )

    if resolver_or_doc is None:
        return wrap
    # this is a bit of a hack, but works
    elif isinstance(resolver_or_doc, str):
        return strawberry_decorator(
            name=name,
            description=inspect.cleandoc(resolver_or_doc),
            permission_classes=permissions,
            directives=directives,
        )

    return wrap(resolver_or_doc)


def _has_permission(
    self: Any, source: Any, info: Info[GQLContext, Any], **kwargs: Any
) -> bool:
    return info.context.user.has_permission(self.perm)


def gql_scalar(
    cls: Optional[type] = None,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    serialize: VariadicCallable = lambda x: str(x),
    parse_value: Optional[VariadicCallable] = None,
) -> Any:
    """
    Creates a custom GQL scalar.

    The problem with `strawberry.scalar` is that it discards class attributes
    (e.g. methods) and thus the result is not usable in the same way as the
    original class. This decorator solves the issue by returning a subclass
    of the original class.
    """

    def wrap(cls: type) -> Any:
        strawberry_scalar = strawberry.scalar(
            cls,
            # strawberry.scalar has incorrect type signature in current version
            name=name,  # type: ignore[arg-type]
            description=description,  # type: ignore[arg-type]
            serialize=serialize,
            parse_value=parse_value,
        )

        new_dict = deepcopy(strawberry_scalar.__dict__)
        return type(cls.__name__, (cls,), new_dict)

    if cls is None:
        return wrap

    return wrap(cls)
