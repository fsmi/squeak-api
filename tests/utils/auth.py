from collections.abc import Iterable
from typing import Optional, Union

from squeak_api.auth import Actor, User
from squeak_api.context import GQLContext, create_context
from squeak_api.permission import Permission


def context_with_permissions(
    permissions: Union[Iterable[Permission], Permission],
    user: Optional[User] = None,
) -> GQLContext:
    permission_set: set[Permission]
    if isinstance(permissions, Permission):
        permission_set = {permissions}
    else:
        permission_set = set(permissions)

    class MockActor(Actor):
        @property
        def permission_set(self) -> set[Permission]:
            return permission_set

    return create_context(MockActor(user))
