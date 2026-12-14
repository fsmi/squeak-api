from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any, List, Optional, Set, Union

from sqlalchemy import select  # type: ignore[import]

from . import database
from .database import users
from .permission import Permission
from .utils.gql_annotations import gql_field, gql_input, gql_type, gql_interface, gql_enum
from squeak_api.scalars import AuthProviderId

from enum import Enum
from uuid import UUID

@gql_enum
class AuthFlowTypes(Enum):
    OIDC = "OIDC"
    PASSWORD = "PASSWORD"

@gql_type
class AuthProviderInfo:
    id: AuthProviderId
    flow_type: AuthFlowTypes

    def __init__(self, id: AuthProviderId, flow_type: AuthFlowTypes):
        self.id = id
        self.flow_type = flow_type

@gql_type
class KeyValuePair:
    key: str
    value: str

    def __init__(
        self,
        key: str,
        value: str,
    ):
        self.key = key
        self.value = value


@gql_input
class KeyValueInput:
    key: str
    value: str

@gql_enum
class UserRoles(Enum):
    """Currently only used to differentiate between assignable users (=clerk) or plain users (=customers)."""
    CLERK = "CLERK"
    CUSTOMER = "CUSTOMER"
    
    @staticmethod
    def from_str(value: str) -> UserRoles:
        if value == "CLERK":
            return UserRoles.CLERK
        elif value == "CUSTOMER":
            return UserRoles.CUSTOMER
        else:
            raise ValueError(f"Invalid role specified: {value}")

    @staticmethod
    def from_db_str(value: str) -> UserRoles:
        if value == "clerk":
            return UserRoles.CLERK
        elif value == "customer":
            return UserRoles.CUSTOMER
        else:
            raise ValueError(f"Invalid role specified: {value}")

    def to_db_str(self) -> UserRoles:
        if self == UserRoles.CLERK:
            return "clerk"
        elif self == UserRoles.CUSTOMER:
            return "customer"
        else:
            raise ValueError(f"Invalid role specified: {self}")

@gql_type
class User:
    id: UUID
    # The identifier is still unique, even though there is now an id field.
    identifier: str
    display_name: Optional[str]
    role: UserRoles

    @gql_field
    def user_specific_data(self) -> List[KeyValuePair]:
        """Key-value pairs of user specific data (e.g. preferences)."""
        # no need for a data loader here: this is called at most once per query
        with database.connect() as connection:
            stmt = (
                select(users.c.stored_data)
                .select_from(users)
                .where(users.c.identifier == self.identifier)
            )
            data_dict = connection.execute(stmt).scalar_one()
            return [KeyValuePair(k, v) for k, v in data_dict.items()]

    def __init__(
        self,
        id: UUID,
        identifier: str,
        role: UserRoles,
        display_name: Optional[str],
        groups: List[str] = list()
    ):
        self.id = id
        self.identifier = identifier
        self.role = role
        self.display_name = display_name
        self.groups = groups

    def permissions(self, provider: str) -> Set[Permission]:
        from squeak_api import cfg

        perms = cfg.auth.default_permissions.copy()
        for group in self.groups:
            perms.update(cfg.auth.permissions_for_group(group, provider))

        return perms


@gql_type
class UserData:
    """
    Data of a user that may be visible to other users
    (e.g. when assigned to a task.)
    """

    identifier: str
    display_name: Optional[str]

    def __init__(
        self,
        identifier: str,
        display_name: Optional[str]
    ):
        self.identifier = identifier
        self.display_name = display_name

    @staticmethod
    def from_db(row: Any) -> UserData:
        return UserData(row.identifier, row.display_name)

@gql_type
class Credentials:
    token: str
    user: User
    provider: str

    def __init__(self, token: str, user: User, provider: str):
        self.token = token
        self.user = user
        self.provider = provider

    @gql_field
    def permissions(self) -> Sequence[Permission]:
        return list(self.user.permissions(self.provider))


@gql_type
class Actor:
    user: Optional[User]
    provider: Optional[str]

    def __init__(self, user: Optional[User], provider: Optional[str] = None):
        self.user = user
        self.provider = provider

    @property
    def permission_set(self) -> Set[Permission]:
        from squeak_api import cfg

        if self.user is not None and self.provider is not None:
            return self.user.permissions(self.provider)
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
    