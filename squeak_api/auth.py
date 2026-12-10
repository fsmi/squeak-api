from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any, List, Optional, Set, Union

from sqlalchemy import select  # type: ignore[import]

from . import database
from .database import users
from .permission import Permission
from .utils.gql_annotations import gql_field, gql_input, gql_type, gql_interface, gql_enum
from squeak_api.scalars import AuthProviderId

from abc import ABC, abstractmethod
from enum import Enum

@gql_enum
class AuthFlowTypes(Enum):
    OIDC = "OIDC"
    PASSWORD = "PASSWORD"

@gql_type
class AuthProviderInfo:
    id: AuthProviderId
    flow_type: AuthFlowTypes

    def __init__(self, id: AuthProviderId, flow_type: AuthFlowTypes):
        print(id, flow_type)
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
    USER = "USER"
    CUSTOMER = "CUSTOMER"

    @staticmethod
    def from_str(value: str) -> UserRoles:
        if value == "USER":
            return UserRoles.USER
        elif value == "CUSTOMER":
            return UserRoles.CUSTOMER
        else:
            raise f"Invalid role specified: {value}"

@gql_interface
class BasicUser(ABC):
    identifier: str
    role: UserRoles

    def __init__(
        self,
        identifier: str,
        role: UserRoles
    ):
        self.identifier = identifier
        self.role = role

    @abstractmethod
    def permissions(self, provider: str) -> Set[Permission]:
        pass

@gql_type
class User(BasicUser):
    identifier: str
    username: str
    display_name: str
    role: UserRoles

    @gql_field
    def user_specific_data(self) -> List[KeyValuePair]:
        """Key-value pairs of user specific data (e.g. preferences)."""
        # no need for a data loader here: this is called at most once per query
        with database.connect() as connection:
            stmt = (
                select(users.c.stored_data)
                .select_from(users)
                .where(users.c.username == self.username)
            )
            data_dict = connection.execute(stmt).scalar_one()
            return [KeyValuePair(k, v) for k, v in data_dict.items()]

    def __init__(
        self,
        username: str,
        display_name: str,
        groups: List[str] = list()
    ):
        self.identifier = username
        self.username = username
        self.display_name = display_name
        self.groups = groups
        self.role = UserRoles.USER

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

    username: str
    display_name: str

    def __init__(
        self,
        username: str,
        display_name: str
    ):
        self.username = username
        self.display_name = display_name

    @staticmethod
    def from_db(row: Any) -> UserData:
        return UserData(row.username, row.display_name)
    
@gql_type
class Customer(BasicUser):
    identifier: str
    role: UserRoles

    def __init__(self, identifier: str):
        self.identifier = identifier
        self.role = UserRoles.CUSTOMER

    def permissions(self, provider: str) -> Set[Permission]:
        # TODO: Get permissions of a customer
        from squeak_api import cfg
        return cfg.auth.default_permissions

@gql_type
class Credentials:
    token: str
    user: BasicUser
    provider: str

    def __init__(self, token: str, user: BasicUser, provider: str):
        self.token = token
        self.user = user
        self.provider = provider

    @gql_field
    def permissions(self) -> Sequence[Permission]:
        return list(self.user.permissions(self.provider))


@gql_type
class Actor:
    user: Optional[BasicUser]
    provider: Optional[str]

    def __init__(self, user: Optional[BasicUser], provider: Optional[str] = None):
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
    