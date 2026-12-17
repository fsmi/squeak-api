import logging
from typing import List, Tuple
import uuid

import pytest
from unittest.mock import MagicMock
from sqlalchemy import select  # type: ignore[import]
from starlette.testclient import TestClient
from strawberry.asgi.test import GraphQLTestClient

from squeak_api import database
from squeak_api.auth import User, AuthFlowTypes, UserRoles
from squeak_api.auth_providers import AuthProvider
from squeak_api.auth_providers.simple import (EmptyAuthProvider,
                                              InvalidAuthProvider)
from squeak_api.context import GraphQLWithContext
from squeak_api.database import users
from squeak_api.permission import Permission
from squeak_api.schema import schema
from tests.test_db import setup_db

from .utils.auth import context_with_permissions
from .utils.config import override_config

LOGIN_MUTATION = """
    mutation {
        login(username: "jonarbuckle", password: "garfield", provider: "test") {
            ... on Credentials {
                token
                user {
                    ... on User {
                        identifier
                        displayName
                    }
                }
                permissions
            }
            ... on Error {
                errorCode
            }
        }
    }
"""

ME_QUERY = """
    {
        me {
            user {
                identifier
                displayName
                userSpecificData {
                    key
                    value
                }
            }
            permissions
        }
    }
"""

# the documents query requires the permission QUERY_DOCUMENTS
DOCUMENTS_QUERY = """
    {
        documents(filters: []) {
            results {
                id
            }
        }
    }
"""


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_login")
def setup():
    with database.connect() as con:
        con.execute(
            users.insert(), [{"identifier": "test", "role": "clerk", "display_name": "test"}]
        )
        con.commit()


def test_invalid_login():
    with override_config({
        "auth.providers": { "test": { "provider": InvalidAuthProvider({}, UserRoles.CLERK) }},
    }):
        result = schema.execute_sync(
            LOGIN_MUTATION,
            context_value=context_with_permissions([])
        ).data

        assert result["login"] == {
            "errorCode": "INVALID_CREDENTIALS"
        }


def test_login_password_is_not_logged(caplog):
    # use custom handler to check whether password is logged
    class MyLoggingHandler(logging.Handler):
        def __init__(self) -> None:
            super().__init__(level=logging.NOTSET)
            self.logged_password = False

        def handle(self, record) -> None:
            # note: "garfield" is the password in our test query
            if "garfield" in record.message:
                self.logged_password = True

    class ErrorAuthProvider(AuthProvider):
        def flow_type(self):
            return AuthFlowTypes.PASSWORD

        def __init__(self):
            pass

        def authenticate(self, username: str, password: str) -> User:
            raise ValueError("an intentional error")

    with caplog.at_level(logging.DEBUG), override_config(
        "auth.providers", { "test": { "provider": ErrorAuthProvider() }}
    ):
        logger = logging.getLogger()
        my_handler = MyLoggingHandler()
        logger.addHandler(my_handler)

        schema.execute_sync(
            LOGIN_MUTATION,
            context_value=context_with_permissions([])
        )
        assert not my_handler.logged_password


def test_unauthorized_query():
    with override_config({
        "auth.default_permissions": set()
    }):
        context = GraphQLWithContext(schema, print_management=MagicMock)
        client = GraphQLTestClient(TestClient(context))

        # send an unauthorized query
        result = client.query(
            query=DOCUMENTS_QUERY,
            assert_no_errors=False
        )

        # The response data is supposed to be None because an error occurred
        # and no partial data is returned
        assert result.data is None

        # Due to the missing token in the request, the response errors should
        # contain an error message
        assert (
            "Access denied. Required permission: QUERY_DOCUMENTS"
            in result.errors[0]["message"]
        )


def test_invalid_token():
    with override_config({
        "auth.default_permissions": set()
    }):
        context = GraphQLWithContext(schema, print_management=MagicMock)
        client = GraphQLTestClient(TestClient(context))

        # send an query with invalid token
        result = client.query(
            query=DOCUMENTS_QUERY,
            headers={"authorization": "this-is-an-invalid-token"},
            assert_no_errors=False
        )

        # The response data is supposed to be None because an error occurred
        # and no partial data is returned
        assert result.data is None

        # Due to the missing token in the request, the response errors should
        # contain an error message
        assert (
            "Access denied. Required permission: QUERY_DOCUMENTS"
            in result.errors[0]["message"]
        )

        # send an query with invalid token
        result = client.query(
            query=DOCUMENTS_QUERY,
            headers={"authorization": "bearer this-is-an-invalid-token"},
            assert_no_errors=False
        )
        assert result.data is None
        assert (
            "Access denied. Required permission: QUERY_DOCUMENTS"
            in result.errors[0]["message"]
        )


def test_authorized_query():
    with override_config({
        "auth.providers": { "test": { 
            "provider": EmptyAuthProvider({}, UserRoles.CLERK), 
            "role": UserRoles.CLERK,
            "token_expiry": 30 }},
        "auth.default_permissions": {Permission.QUERY_DOCUMENTS}
    }):
        context = GraphQLWithContext(schema, print_management=MagicMock)
        client = GraphQLTestClient(TestClient(context))

        # Try to log in. As this test uses the EmptyAuthProvider, the mutation
        # will be successful and return a user without any permissions.
        result_login = schema.execute_sync(
            LOGIN_MUTATION,
            context_value=context
        ).data
        
        token = result_login["login"]["token"]

        assert result_login["login"] == {
            "token": token,
            "user": {
                "identifier": "jonarbuckle",
                "displayName": "Jonarbuckle",
            },
            "permissions": ["QUERY_DOCUMENTS"],
        }

        # send an authorized query
        result = client.query(
            query=DOCUMENTS_QUERY,
            headers={"authorization": "bearer " + token},
            assert_no_errors=False
        )
        print(result)
        # The response is supposed to be empty (but not None) because no
        # lectures were added to the test database.
        assert result.data["documents"]["results"] == []

        # The important thing is that no error occurred because of invalid
        # permissions
        assert result.errors is None


def test_authorized_query_with_group_mapping():
    group = "documents"

    class SingleGroupProvider(AuthProvider):
        def flow_type(self):
            return AuthFlowTypes.PASSWORD
        
        def __init__(self, config):
            pass

        def authenticate(self, username: str, password: str) -> User:
            return User(
                id=uuid.uuid4(),
                identifier=username,
                role=UserRoles.CLERK,
                display_name=username.capitalize(),
                groups=[group]
            )

    with override_config({
        "auth.providers": { "test": { 
            "provider": SingleGroupProvider({}), 
            "token_expiry": 0,
            "mapping": {"documents": set([Permission.QUERY_DOCUMENTS])} }},
        "auth.default_permissions": set(),
    }):
        context = GraphQLWithContext(schema, print_management=MagicMock)
        client = GraphQLTestClient(TestClient(context))

        # Log in. This should return a user with "query-documents" permission.
        result_login = schema.execute_sync(
            LOGIN_MUTATION,
            context_value=context
        ).data

        token = result_login["login"]["token"]

        assert result_login["login"] == {
            "token": token,
            "user": {
                "identifier": "jonarbuckle",
                "displayName": "Jonarbuckle",
            },
            "permissions": ["QUERY_DOCUMENTS"],
        }

        # send an authorized query
        result = client.query(
            query=DOCUMENTS_QUERY,
            headers={"authorization": "bearer " + token},
            assert_no_errors=False
        )

        assert result.data["documents"]["results"] == []
        assert result.errors is None

        # assert there are no issues with a second login
        result_login = schema.execute_sync(
            LOGIN_MUTATION,
            context_value=context
        ).data

        token = result_login["login"]["token"]

        assert result_login["login"] == {
            "token": token,
            "user": {
                "identifier": "jonarbuckle",
                "displayName": "Jonarbuckle",
            },
            "permissions": ["QUERY_DOCUMENTS"],
        }


def test_me_unauthenticated():
    context = context_with_permissions([])
    result = schema.execute_sync(ME_QUERY, context_value=context).data

    assert result['me'] == {
        "user": None,
        "permissions": [],
    }


def test_me_with_permissions():
    context = context_with_permissions(Permission.QUERY_DOCUMENTS)
    result = schema.execute_sync(ME_QUERY, context_value=context).data

    assert result['me'] == {
        "user": None,
        "permissions": [
            "QUERY_DOCUMENTS",
        ],
    }


def test_me_authenticated():
    user = User(uuid.uuid4(), 'test', UserRoles.CLERK, 'Test User', [])
    context = context_with_permissions([], user=user)
    result = schema.execute_sync(ME_QUERY, context_value=context).data
    assert result['me'] == {
        "user": {
            "identifier": "test",
            "displayName": "Test User",
            "userSpecificData": [],
        },
        "permissions": [],
    }


def _update_user_data_query(
    data: List[Tuple[str, str]], delete_old=False
) -> str:
    data_str = ",".join(f'{{key: "{k}", value: "{v}"}}' for (k, v) in data)
    return f"""
        mutation {{
            updateUserSpecificData(
                newData: [{data_str}], deleteOldData: {str(delete_old).lower()}
            ) {{
                ... on User {{
                    identifier
                    displayName
                    userSpecificData {{
                        key
                        value
                    }}
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """


def test_user_data_unauthenticated():
    context = context_with_permissions([])

    query = _update_user_data_query([])
    result = schema.execute_sync(query, context_value=context).data

    assert result['updateUserSpecificData'] == {
        "errorCode": "AUTHENTICATION_REQUIRED"
    }


def test_user_data_authenticated():
    with override_config({
        "auth.providers": { "test": { 
            "provider": InvalidAuthProvider({}, UserRoles.CLERK), 
            "user_data_max_size": 100
        }}
    }):
        user = User(uuid.uuid4(), 'test', UserRoles.CLERK, 'Test User', [])
        context = context_with_permissions([], user=user, provider="test")

        query = _update_user_data_query([])
        result = schema.execute_sync(query, context_value=context).data
        assert result['updateUserSpecificData'] == {
            "identifier": "test",
            "displayName": "Test User",
            "userSpecificData": []
        }

        query = _update_user_data_query([("k", "v")])
        result = schema.execute_sync(query, context_value=context).data
        assert result['updateUserSpecificData'] == {
            "identifier": "test",
            "displayName": "Test User",
            "userSpecificData": [{"key": "k", "value": "v"}],
        }

        query = _update_user_data_query([("k2", "v2")])
        result = schema.execute_sync(query, context_value=context).data
        assert result['updateUserSpecificData'] == {
            "identifier": "test",
            "displayName": "Test User",
            "userSpecificData": [
                {"key": "k", "value": "v"}, {"key": "k2", "value": "v2"}
            ],
        }

        query = _update_user_data_query([("k3", "v3")], delete_old=True)
        result = schema.execute_sync(query, context_value=context).data
        assert result['updateUserSpecificData'] == {
            "identifier": "test",
            "displayName": "Test User",
            "userSpecificData": [{"key": "k3", "value": "v3"}],
        }

        query = _update_user_data_query([], delete_old=True)
        result = schema.execute_sync(query, context_value=context).data
        assert result['updateUserSpecificData'] == {
            "identifier": "test",
            "displayName": "Test User",
            "userSpecificData": [],
        }

        context = context_with_permissions([], user=user, provider="test")
        long_string = "".join(["x" for x in range(0, 60)])
        query = _update_user_data_query([(long_string, long_string)])
        result = schema.execute_sync(query, context_value=context).data
        assert result['updateUserSpecificData'] == {
            "errorCode": "STRING_TOO_LARGE"
        }


def get_last_login(username: str):
    with database.connect() as connection:
        stmt = (
            select(users.c.last_login)
            .select_from(users)
            .where(users.c.identifier == username)
        )
        return connection.execute(stmt).scalar_one()


def test_login_creates_and_updates_user_data():
    user = User(uuid.uuid4(), 'new', UserRoles.CLERK, 'New User', [])
    context = context_with_permissions([], user=user, provider="test")

    class TestAuthProvider(EmptyAuthProvider):
        def authenticate(self, username: str, password: str) -> User:
            assert username == user.identifier
            return User(
                id=uuid.uuid4(),
                identifier=username,
                role=UserRoles.CLERK,
                display_name=user.display_name,
                groups=[]
            )

    with override_config({
        "auth.providers": { "test": { 
            "provider": TestAuthProvider({}, UserRoles.CLERK), 
            "user_data_max_size": 100,
            "token_expiry": 0
        }}
    }):
        new_login = """
            mutation {
                login(username: "new", password: "1234", provider: "test") {
                    ... on Credentials {
                        user {
                            identifier
                            displayName
                        }
                    }
                    ... on Error { errorCode }
                }
            }
        """
        result = schema.execute_sync(new_login, context_value=context).data
        assert result['login'] == {
            "user": {
                "identifier": "new",
                "displayName": "New User",
            }
        }
        first_login = get_last_login(user.identifier)

        query = _update_user_data_query([])
        result = schema.execute_sync(query, context_value=context).data
        assert result['updateUserSpecificData'] == {
            "identifier": "new",
            "displayName": "New User",
            "userSpecificData": [],
        }

        user.display_name = "Updated User"
        result = schema.execute_sync(new_login, context_value=context).data
        assert result['login'] == {
            "user": {
                "identifier": "new",
                "displayName": "Updated User",
            }
        }
        second_login = get_last_login(user.identifier)
        # assert that timestamp was updated
        assert second_login > first_login

def test_ip_based_permissions():
    context = context_with_permissions([], provider="test")
    result = schema.execute_sync(
        DOCUMENTS_QUERY,
        context_value=context
    )
    assert result.data["documents"]["results"] == []
    assert result.errors == None

    context = context_with_permissions([], provider="test", ip="127.0.0.2")
    result = schema.execute_sync(
        DOCUMENTS_QUERY,
        context_value=context,
    )
    assert result.data is None
    assert (
        "Access denied. Required permission: QUERY_DOCUMENTS"
        in result.errors[0].message
    )

    context = context_with_permissions([], provider="test")
    result = schema.execute_sync(
        DOCUMENTS_QUERY,
        context_value=context,
    )
    assert result.data["documents"]["results"] == []
    assert result.errors == None


    context = context_with_permissions([], provider="test", ip="127.0.1.195")
    result = schema.execute_sync(
        DOCUMENTS_QUERY,
        context_value=context
    )
    assert result.data["documents"]["results"] == []
    assert result.errors == None

    context = context_with_permissions([], provider="test", ip="::2")
    result = schema.execute_sync(
        DOCUMENTS_QUERY,
        context_value=context
    )
    assert result.data is None
    assert (
        "Access denied. Required permission: QUERY_DOCUMENTS"
        in result.errors[0].message
    )

    context = context_with_permissions([], provider="test", ip="::1")
    result = schema.execute_sync(
        DOCUMENTS_QUERY,
        context_value=context
    )
    assert result.data["documents"]["results"] == []
    assert result.errors == None

    context = context_with_permissions([], provider="test", ip="::1:ef")
    result = schema.execute_sync(
        DOCUMENTS_QUERY,
        context_value=context
    )
    assert result.data["documents"]["results"] == []
    assert result.errors == None

    context = context_with_permissions([], provider="test", ip="2a00:1398:5:fc0f:921b:eff:fefe:826e")
    result = schema.execute_sync(
        DOCUMENTS_QUERY,
        context_value=context
    )
    assert result.data is None
    assert (
        "Access denied. Required permission: QUERY_DOCUMENTS"
        in result.errors[0].message
    )