from typing import Dict

from squeak_api.auth import User
from squeak_api.error import GeneralError, UserError

from . import AuthProvider


class EmptyAuthProvider(AuthProvider):
    """
    Simple authentication provider that always returns a user without any
    groups, no matter the provided name or password.
    This provider is helpful for tests.
    """

    def __init__(self, config: Dict[str, Dict[str, str]]):
        pass

    def authenticate(self, username: str, password: str) -> User:
        return User(
            username=username,
            display_name=username.capitalize(),
            groups=[]
        )


class InvalidAuthProvider(AuthProvider):
    """
    Simple authentication provider that always raises a INVALID_CREDENTIALS
    error, no matter the provided name or password.
    This provider is helpful for tests.
    """

    def __init__(self, config: Dict[str, Dict[str, str]]):
        pass

    def authenticate(self, username: str, password: str) -> User:
        raise UserError(GeneralError("INVALID_CREDENTIALS"))
