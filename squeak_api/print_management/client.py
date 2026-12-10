import pickle, select
import socket
from typing import Optional, List, AsyncGenerator, Tuple, Callable, Any
from contextlib import asynccontextmanager
import asyncio
from pathlib import Path
from uuid import uuid4
import logging
import tempfile
import shutil

from squeak_api.accounting import Transaction
from squeak_api.accounting.cash_register import Invoice
from squeak_api.auth import Actor
from squeak_api.error import InvalidIdError, GeneralError, TransactionAbortedError
from squeak_api.scalars import PrintJobId, AccountingPositionId, PaymentMethodId

from .rpc import FdReply, RpcClient
from .printing import PrintJobStateDescription, PrintJobDefinition
from . import _End
from .runtime import ManagementUnavailable, connect

class Subscription:
    """Handle to the kernel queue. Usable sync, or async via its fileno()."""
    sock: socket.socket
    closed: bool
    _eof: bool

    def __reduce__(self):
        raise TypeError(
            "_FdQueue must never be pickled; hand over only .peer via send_handle "
            "(FdReply(sock=q.peer), value must be plain data)")

    def __init__(self, sock):
        self.sock = sock
        self.closed = False
        self._eof = False

    def fileno(self) -> int:
        return self.sock.fileno()

    def recv(self, timeout: float | None = None):
        """Next event, or None on timeout. Raises ServiceUnavailable on EOF/service death."""
        packet = self.sock.recv(65536)    
        if not packet:
            self._eof = True
            raise ManagementUnavailable("subscription ended")
        item = pickle.loads(packet)
        if isinstance(item, _End):
            self._eof = True
            raise ManagementUnavailable("subscription ended")
        return item

    def close(self):
        if not self.closed:
            self.closed = True
            try:
                self.sock.close()         # server's next put() fails -> auto-cleanup
            except OSError:
                pass

# set of operations which are safe to repeat if failed to retrieve the result
_IDEMPOTENT = frozenset({
    "ping",
    "has_invoice",
    "revert_invoice",
    "invalidate_invoice",
    "check_can_print",
    "get_print_job_state",
    "get_result",
    "cancel_print_job",
    "mark_as_finished",
    "subscribe",
})

_DONE = object()

class InvoiceProxy(Invoice):
    job_id: PrintJobId
    client: PrintManagementClient

    def __init__(self, job_id: PrintJobId, client: PrintManagementClient):
        self.job_id = job_id
        self.client = client

    def commit(self):
        return self.client.commit_invoice(self.job_id)
    def revert(self):
        return self.client.revert_invoice(self.job_id)
    def record_transaction(self, transaction: Transaction):
        return self.client.record_transaction(self.job_id, transaction)


class PrintManagementClient:
    def __init__(self, config: Optional[str] = None):
        self._rpc = RpcClient(lambda: connect(config), _IDEMPOTENT)

    def _call(self, method, *args, **kwargs):
        return self._rpc.call(method, *args, **kwargs)

    def ping(self) -> int:
        return self._call("ping")
    
    def create_invoice(
        self,
        id: PrintJobId, 
        accounting_position_id: AccountingPositionId, 
        payment_method_id: PaymentMethodId
    ):
        return self._call("create_invoice", id, accounting_position_id, payment_method_id)
    def has_invoice(self, job_id: PrintJobId) -> bool:
        return self._call("has_invoice", job_id)
    def get_invoice(self, job_id: PrintJobId) -> Optional[InvoiceProxy]:
        if not self._call("has_invoice", job_id):
            return None
        return InvoiceProxy(job_id, self)
    def commit_invoice(self, job_id: PrintJobId):
        return self._call("commit_invoice", job_id)
    def revert_invoice(self, job_id: PrintJobId):
        return self._call("revert_invoice", job_id)
    def invalidate_invoice(self, job_id: PrintJobId):
        return self._call("invalidate_invoice", job_id)
    def record_transaction(self, job_id: PrintJobId, transaction: Transaction):
        return self._call("record_transaction", job_id, transaction)
    
    def check_can_print(self, username: str):
        return self._call("check_can_print", username)
    def create_print_job(self, job: PrintJobDefinition, username: str) -> PrintJobId:
        return self._call("create_print_job", job, username)
    def print_sync(self, job: PrintJobDefinition, username: str) -> None | TransactionAbortedError:
        return self._call("print_sync", job, username)
    def get_print_job_state(self, job_id: PrintJobId) -> PrintJobStateDescription | InvalidIdError:
        return self._call("get_print_job_state", job_id)
    def get_result(self, job_id: PrintJobId, timeout: float = 0.) -> List[Transaction] | InvalidIdError | TransactionAbortedError | GeneralError:
        return self._call("get_result", job_id)
    def cancel_print_job(self, job_id: PrintJobId) -> bool | InvalidIdError:
        return self._call("cancel_print_job", job_id)
    def mark_as_finished(self, job_id: PrintJobId) -> None | InvalidIdError:
        return self._call("mark_as_finished", job_id)   
    def _subscribe(self, job_id: PrintJobId) -> Subscription:
        sock = self._call("subscribe", job_id)
        return Subscription(sock)

    @asynccontextmanager
    async def job(
        self,
        accounting_position_id: AccountingPositionId, 
        payment_method_id: PaymentMethodId,
        actor: Actor
    ) -> AsyncGenerator[
            Tuple[
                PrintJobDefinition, 
                InvoiceProxy,
                Callable[[],TransactionAbortedError | None],
                Callable[[],None],
            ], None, None]:        
        if actor.user and actor.user.identifier is not None:
            await asyncio.to_thread(self.check_can_print, actor.user.identifier)
        tempdir = tempfile.mkdtemp(prefix="squeak_print")

        printed = False
        submit = False

        def execute_job_sync(job: PrintJobDefinition) -> TransactionAbortedError | None:
            nonlocal printed
            printed = True
            return self.print_sync(job, actor.user.identifier)

        def _submit(job: PrintJobDefinition) -> None:
            nonlocal submit
            submit = True
            logging.info(f"print job {job.id} submitted")

        job = PrintJobDefinition(
            PrintJobId(uuid4()),
            Path(tempdir),
        )
        await asyncio.to_thread(self.create_invoice, job.id, accounting_position_id, payment_method_id)
        yield job, InvoiceProxy(job.id, self), lambda j: execute_job_sync(j), lambda j: _submit(j)
        try:
            if submit and not printed:
                await asyncio.to_thread(self.create_print_job, job, actor.user.identifier)
                # We move the tempdir to the job
                # and set it here None such that the job execution will cleanup
                # but still handle exceptions during yielding above
                tempdir = None
        except Exception as e:
            logging.error(
                "Some error during print job creation or execution. "
                f"Keeping the tempdir: {job.output_path}. "
                f"error: {e}"
            )
            tempdir = None
            raise e
        finally:
            if tempdir is not None:
                shutil.rmtree(tempdir, ignore_errors=True)
    
    async def subscribe(self, job_id) -> AsyncGenerator[PrintJobStateDescription, None]:
        loop = asyncio.get_running_loop()
        sub = await asyncio.to_thread(self._subscribe, job_id)
        queue: asyncio.Queue = asyncio.Queue()
        finished = False

        def _on_readable():
            nonlocal finished
            try:
                item = sub.recv()
            except (ManagementUnavailable, EOFError, OSError):
                finished = True
                item = _DONE
            finally:
                queue.put_nowait(item)
                if finished:
                    loop.remove_reader(sub.fileno())

        loop.add_reader(sub.fileno(), _on_readable)
        try:
            while (item := await queue.get()) is not _DONE:
                yield item
        finally:
            if not finished:
                loop.remove_reader(sub.fileno())
            sub.close()
