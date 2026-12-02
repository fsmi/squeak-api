from collections.abc import Iterable
from typing import Optional, Union

from squeak_api.printing.job import PrintJobWorker
from squeak_api.auth import Actor, User
from squeak_api.context import GQLContext, create_context
from squeak_api.permission import Permission
from unittest.mock import MagicMock

from types import SimpleNamespace

def context_with_permissions(
    permissions: Union[Iterable[Permission], Permission],
    user: Optional[User] = None,
    print_worker: Optional[PrintJobWorker | MagicMock] = None,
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
        
    mock_request = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={},
        app=SimpleNamespace(
            state=SimpleNamespace(
                print_worker=print_worker or MagicMock()
            )
        ),
    )

    return create_context(MockActor(user), mock_request)
