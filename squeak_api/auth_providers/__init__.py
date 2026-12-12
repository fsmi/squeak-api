"""
Providers for user authentication.
"""

from abc import ABC, abstractmethod
from typing import Dict

from squeak_api.auth import User, AuthFlowTypes

class AuthProvider(ABC):
    """
    Provides a generic interface for authentication providers.
    """

    @abstractmethod
    def flow_type(self) -> AuthFlowTypes:
        """
        Declares which kind of auth flow this provider expects.
        """
        pass

    @abstractmethod
    def __init__(self, config: Dict[str, Dict[str, str]]):
        """
        The __init__ function is passed the [auth] section of the config along
        with all its subsections.
        """
        pass

    @abstractmethod
    def authenticate(self, username: str, password: str, **kwargs) -> User:
        """
        Tries to authenticate the user using the given name and password.
        Returns an User with username, display name, groups and the associated role,
        but explicitly without an id.
        """
        pass
