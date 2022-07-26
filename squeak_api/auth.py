from collections.abc import Iterable, Sequence
from typing import List, Optional, Set, Union

from .permission import Permission
from .utils.gql_annotations import gql_field, gql_type


@gql_type
class User:
    username: str
    display_name: str

    def __init__(
        self,
        username: str,
        display_name: str,
        groups: List[str] = list()
    ):
        self.username = username
        self.display_name = display_name
        self.groups = groups

    @property
    def permissions(self) -> Set[Permission]:
        from squeak_api import cfg

        perms = cfg.auth.default_permissions.copy()
        for group in self.groups:
            perms.update(cfg.auth.permissions_for_group(group))

        return perms


@gql_type
class Credentials:
    token: str
    user: User

    def __init__(self, token: str, user: User):
        self.token = token
        self.user = user

    @gql_field
    def permissions(self) -> Sequence[Permission]:
        return list(self.user.permissions)


@gql_type
class Actor:
    user: Optional[User]

    def __init__(self, user: Optional[User]):
        self.user = user

    @property
    def permission_set(self) -> Set[Permission]:
        from squeak_api import cfg

        if self.user is not None:
            return self.user.permissions
        else:
            return cfg.auth.default_permissions

    @gql_field
    def permissions(self) -> Sequence[Permission]:
        return list(self.permission_set)

    def has_permissions(
        self,
        permissions: Union[Iterable[Permission], Permission],
    ) -> bool:
        if isinstance(permissions, Permission):
            permissions = {permissions}
        else:
            permissions = set(permissions)

        return permissions.issubset(self.permission_set)
