from typing import List, Set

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
    def permissions_set(self) -> Set[Permission]:
        from squeak_api import cfg

        perms: Set[Permission] = set()
        for group in self.groups:
            perms.update(cfg.auth.permissions_for_group(group))

        return perms

    @gql_field
    def permissions(self) -> List[str]:
        return [str(p) for p in self.permissions_set]

    def serialize_permissions(self) -> List[str]:
        # use p.name so that deserialization is possible via Permission[name]
        return [p.name for p in self.permissions_set]


@gql_type
class Credentials:
    token: str
    user: User

    def __init__(self, token: str, user: User):
        self.token = token
        self.user = user
