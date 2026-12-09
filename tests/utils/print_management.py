from typing import AsyncGenerator, Tuple
from contextlib import asynccontextmanager
import asyncio
from pathlib import Path
from uuid import uuid4
from typing import Optional

from squeak_api.auth import Actor
from squeak_api.error import InvalidIdError, TransactionAbortedError
from squeak_api.scalars import PrintJobId, AccountingPositionId, PaymentMethodId

from squeak_api.print_management.printing import  PrintJobDefinition
from squeak_api.print_management import END
from squeak_api.print_management.client import InvoiceProxy, Subscription, PrintManagementClient
from squeak_api.print_management.server import SqueakPrintManagementService

class MockPrintManagementClient(PrintManagementClient):

    def __init__(self, server: Optional[SqueakPrintManagementService] = None, **kwargs):
        self.server = server or SqueakPrintManagementService(**kwargs)

    def _call(self, method, *args, **kwargs):
        return getattr(self.server, method)(*args, **kwargs)

    # --- everything else: delegate (ping, create_invoice, commit_invoice,
    #     revert_invoice, get_invoice, check_can_print, create_print_job,
    #     print_sync, get_print_job_state, get_result, cancel_print_job,
    #     mark_as_finished, updates, job, iter_updates, ...) ---
    def __getattr__(self, name):
        # called only for attributes NOT found normally -> delegate to the service.
        # (async helpers like `job`/`updates` are plain methods on ServiceClient;
        # if you want them too, mixin ServiceClient instead of delegating, see note)
        return getattr(self.server, name)

    def _subscribe(self, job_id) -> Subscription:
        result = self.server.subscribe(job_id)
        if isinstance(result, InvalidIdError):
            raise result
        return Subscription(result.sock)