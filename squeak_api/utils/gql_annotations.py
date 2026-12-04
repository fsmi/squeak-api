"""
The gql_* functions replace the corresponding strawberry annotations
and allow to include docstrings in the generated graphql schema.
"""

import inspect
from enum import EnumMeta
from typing import (TYPE_CHECKING, Any, Callable, List, Optional, TypeVar,
                    Union, overload)

import strawberry
from strawberry.permission import BasePermission, PermissionExtension
from strawberry.types import Info
from strawberry.types.field import StrawberryField

from squeak_api.permission import Access, Permission

from . import GQL_COMMENT_LINE_LENGTH
from .general import break_line, none_if_empty

# necessary to break cyclic dependency
if TYPE_CHECKING:
    from squeak_api.context import GQLContext
else:
    from typing import Any as GQLContext


class APIPermission(BasePermission):

    def __init__(self, perm: Permission):
        from squeak_api.error import APIPermissionError

        self.error_class = APIPermissionError
        self.perm = perm
        self.message = f"Access denied. Required permission: {self.perm.value}"
        self._schema_directive = Access(perm)

    def has_permission(
        self, source: Any, info: Info[GQLContext, Any], **kwargs: Any
    ) -> bool:
        return info.context.actor.has_permissions(self.perm)


def gql_type[T: type](
    cls: Optional[T] = None,
    *,
    name: Optional[str] = None,
    is_input: bool = False,
    is_interface: bool = False,
) -> T:
    """Can be used instead of strawberry.type to include docstrings."""

    def wrap(cls: type) -> Any:
        doc = None
        if hasattr(cls, "__doc__") and cls.__doc__:
            doc = inspect.cleandoc(cls.__doc__)

        return strawberry.type(
            cls,
            name=name,
            is_input=is_input,
            is_interface=is_interface,
            description=doc,
        )

    if cls is None:
        return wrap

    return wrap(cls)


def gql_interface[T: type](
    cls: Optional[T] = None, *, name: Optional[str] = None
) -> T:
    """Can be used instead of strawberry.interface to include docstrings."""
    return gql_type(cls, name=name, is_interface=True)


def gql_input[T: type](
    cls: Optional[T] = None, *, name: Optional[str] = None
) -> T:
    """Can be used instead of strawberry.input to include docstrings."""
    return gql_type(cls, name=name, is_input=True)


def gql_enum[T: EnumMeta](
    cls: Optional[T] = None, *, name: Optional[str] = None
) -> T:
    """
    Can be used instead of strawberry.enum to include docstrings.
    """

    def wrap(cls: EnumMeta) -> Any:
        doc = None
        if hasattr(cls, "__doc__") and cls.__doc__:
            doc = inspect.cleandoc(cls.__doc__)

        return strawberry.enum(cls, name=name, description=doc)

    if cls is None:
        return wrap

    return wrap(cls)


def gql_enum_value(value: Any, doc: str) -> Any:
    """
    Can be used instead of strawberry.enum_value to include documentation for
    enum values in docstring syntax.
    """

    return strawberry.enum_value(value, description=inspect.cleandoc(doc))


# Because gql_field might have a different return type depending ont he input,
# we need overloads for typing it correctly.

VariadicCallable = Callable  # type: ignore[type-arg]
T = TypeVar("T", bound=VariadicCallable)


@overload
def gql_field(
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
    impl: Any = None,
) -> Callable[[T], StrawberryField]:
    ...


@overload
def gql_field(
    resolver_or_doc: str,
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
    impl: Any = None,
) -> Any:
    ...


@overload
def gql_field(
    resolver_or_doc: VariadicCallable,
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
    impl: Any = None,
) -> StrawberryField:
    ...


def gql_field(
    resolver_or_doc: Optional[Union[str, VariadicCallable]] = None,
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
    impl: Any = None,
) -> Any:
    """
    Can be used instead of strawberry.field to include docstrings
    on functions.

    Alternatively, it can be used on the right side of a field declaration
    with the docstring as the first parameter.

    :param name: explicitly sets the GQL name of the field
    :param perm: permission that is required to access this field
    """

    return _field_or_mutation_or_subscription(resolver_or_doc, name, perm, False, False, impl)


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
    return _field_or_mutation_or_subscription(resolver_or_doc, name, perm, True, False, impl)

@overload
def gql_subscription(
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
    impl: Any = None,
) -> Callable[[T], StrawberryField]:
    ...


@overload
def gql_subscription(
    resolver_or_doc: str,
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
    impl: Any = None,
) -> Any:
    ...


@overload
def gql_subscription(
    resolver_or_doc: VariadicCallable,
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
    impl: Any = None,
) -> StrawberryField:
    ...


def gql_subscription(
    resolver_or_doc: Optional[Union[str, VariadicCallable]] = None,
    *,
    name: Optional[str] = None,
    perm: Optional[Permission] = None,
    impl: Any = None,
) -> Any:
    """
    Can be used instead of strawberry.subscription to include docstrings
    on functions.

    Alternatively, it can be used on the right side of a field declaration
    with the docstring as the first parameter.

    :param name: explicitly sets the GQL name of the subscription
    :param perm: permission that is required to access this subscription
    :param impl: function annotated with "possible_errors" that is used to
        automatically add the error codes to the documentation
    """
    return _field_or_mutation_or_subscription(
        resolver_or_doc, name, perm, False, True, impl
    )

def _field_or_mutation_or_subscription(
    resolver_or_doc: Optional[Union[str, VariadicCallable]],
    name: Optional[str],
    perm: Optional[Permission],
    is_mutation: bool,
    is_subscription: bool,
    impl: Any,
) -> Any:
    """Provides the implementation for gql_field and gql_mutation."""

    strawberry_decorator: VariadicCallable = strawberry.field
    if is_mutation:
        strawberry_decorator = strawberry.mutation
    if is_subscription:
        strawberry_decorator = strawberry.subscription

    error_codes = []
    if impl is not None:
        if not hasattr(impl, "errors"):
            raise ValueError(
                'missing @possible_errors annotation for "impl" argument'
            )
        error_codes = impl.errors

    permissions: List[BasePermission] = []
    directives: List[Access] = []
    if perm is not None:
        permissions = [APIPermission(perm)]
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
            extensions=[
                PermissionExtension(permissions, use_directives=False)
            ],
            directives=directives,
        )

    if resolver_or_doc is None:
        return wrap
    # this is a bit of a hack, but works
    elif isinstance(resolver_or_doc, str):
        return strawberry_decorator(
            name=name,
            description=none_if_empty(inspect.cleandoc(resolver_or_doc)),
            extensions=[
                PermissionExtension(permissions, use_directives=False)
            ],
            directives=directives,
        )

    return wrap(resolver_or_doc)
