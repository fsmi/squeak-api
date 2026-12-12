from typing import Dict

from uuid import uuid4

from squeak_api.auth import User, AuthFlowTypes, User, UserRoles
from squeak_api.error import GeneralError, UserError

from . import AuthProvider


class EmptyAuthProvider(AuthProvider):
    """
    Simple authentication provider that always returns a user without any
    groups, no matter the provided name or password.
    This provider is helpful for tests.
    """

    def flow_type(self) -> AuthFlowTypes:
        return AuthFlowTypes.PASSWORD

    def __init__(self, config: Dict[str, Dict[str, str]], role: UserRoles):
        self.role = role
        pass

    def authenticate(self, username: str, password: str) -> User:
        return User(
            id=uuid4(),
            role=self.role,
            identifier=username,
            display_name=username.capitalize(),
            groups=[]
        )
    
class EmptyUserAuthProvider(AuthProvider):
    """
    Simple authentication provider that always returns a user without any
    groups, no matter the provided name or password.
    This provider is helpful for tests.
    """

    def flow_type(self) -> AuthFlowTypes:
        return AuthFlowTypes.PASSWORD

    def __init__(self, config: Dict[str, Dict[str, str]], role: UserRoles):
        self.role = role
        pass

    def authenticate(self, username: str, password: str) -> User:
        return User(uuid4(),identifier=username, role=self.role, display_name=None)


class InvalidAuthProvider(AuthProvider):
    """
    Simple authentication provider that always raises a INVALID_CREDENTIALS
    error, no matter the provided name or password.
    This provider is helpful for tests.
    """

    def flow_type(self) -> AuthFlowTypes:
        return AuthFlowTypes.PASSWORD

    def __init__(self, config: Dict[str, Dict[str, str]], role: UserRoles):
        pass

    def authenticate(self, username: str, password: str) -> User:
        raise UserError(GeneralError("INVALID_CREDENTIALS"))
