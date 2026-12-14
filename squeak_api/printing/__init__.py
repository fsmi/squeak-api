"""
Providers for printing functionality.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import IO, Dict, List, Optional, Any, TYPE_CHECKING
import asyncio
import datetime
from enum import Enum
from uuid import UUID
from sqlalchemy import Connection, select

from strawberry.types import Info

from squeak_api import models
from squeak_api.auth import UserData
from squeak_api.accounting import Transaction, PreparedUndoTransaction
from squeak_api.database import printers
from squeak_api.document import Document
from squeak_api.error import DataKind
from squeak_api.files import FileHandler
from squeak_api.permission import Permission
from squeak_api.scalars import PrintJobId, DocumentId, PrinterId
from squeak_api.utils.gql_annotations import (gql_enum, gql_field, gql_type)
from squeak_api.utils.query import uuid_to_data


# necessary to break cyclic dependency
if TYPE_CHECKING:
    from .job import PrintJobStateDescription
    from squeak_api.context import GQLContext
else:
    PrintJobStateDescription = Any
    GQLContext = Any

class PrinterConnection(ABC):
    """
    Abstract base class for connecting to a printer.
    """

    @abstractmethod
    def __init__(self, config: Dict[str, str]):
        """
        The __init__ function is passed the [printing] section of the config.
        """
        pass

    @abstractmethod
    def printer_available(self, id: PrinterId) -> bool:
        """
        Determines on a best-effort basis whether the printer is available.
        """
        pass

    @abstractmethod
    def print_exams(
        self,
        file_handler: FileHandler,
        id: PrinterId,
        tag: str,
        frontpage_file: Optional[IO[bytes]],
        documents: List[DocumentId],
        num_pages: int,
    ) -> Optional[int]:
        """
        Print documents and optionally a frontpage. The frontpage, if present,
        must be a valid PDF with at most two pages.
        May return an identifier usable to subsequently get information of the printing status.
        """
        pass

    def cancel_print(
        self, id: PrinterId, job_id: int
    ) -> bool:
        """
        Cancel the specified print job at the given printer if possible.
        Will return True iff the job was cancelled successfully.
        """
        pass

    def get_print_state(
        self, id: PrinterId, job_id: int
    ) -> PrintJobStateDescription:
        """
        Get the current state of the specified print job at the given printer if possible.
        The progress is given by the number of pages printed.
        """
        pass

    def document_updated(
        self, file_handler: FileHandler, document_id: DocumentId
    ) -> None:
        """
        Notifies the printer connection that the document was updated.
        Specifically, any cached files are thus invalid.
        """
        pass

    def prepare_document(
        self, file_handler: FileHandler, document_id: DocumentId
    ) -> None:
        """
        Prepare the provided document for printing.
        """
        pass


def _printer_id_to_data(id: PrinterId) -> Dict[str, str]:
    return uuid_to_data(printers, id, "printer_id", DataKind.PRINTER)

@gql_type
class PrintJobStateDescription:
    state: PrintJobState
    reason: Optional[str]
    message: Optional[str]
    pages_printed: Optional[int]

    def __init__(
        self,
        state: PrintJobState,
        reason: Optional[str] = None,
        message: Optional[str] = None,
        pages_printed: Optional[str] = None,
    ):
        self.state = state
        self.reason = reason
        self.message = message
        self.pages_printed= pages_printed

@gql_type
class PrintJob:
    """
    A print job consists of an id, its state, a starting timestamp and the associated user which created the job.
    Such a print job can be created or cancelled but also fail.
    Creating a print job requires that the user retrieves its result, otherwise any new jobs will be declined

    The job is used to asynchronously create and manage print jobs,
    mitigating any timeout or lost connection issues.
    If for some reason the printing fails (e.g. lost connection thus killed request or some printing error),
    the transactions made will be undone. But if the used payment method is not suited to be used for undoing the transactions,
    one may need to use another payment method, possibly requiring user-interaction with the customer.
    Thus it is required to inform the user of any such changes which is not possible in a synchronously way as once the connection is lost,
    the user will never be informed.
    """

    id: PrintJobId
    state: PrintJobState
    created: datetime.datetime = gql_field(
        """Timestamp of creation"""
    )
    username: Optional[str] = gql_field(
        """
        Username of user who performed the transaction (null if user was not
        logged in).
        """
    )

    @gql_field(perm=Permission.ACCESS_USER_DATA)
    async def user(self, info: Info[GQLContext, Any]) -> Optional[UserData]:
        """
        User who performed the transaction (null if user was not logged in).
        """
        if self.username is not None:
            return await info.context.user_data.load(self.username)
        return None


    @gql_field
    async def num_pages(self, info: Info[GQLContext, Any]) -> int:
        loader = info.context.num_pages_of_print_job
        result = await loader.load(self.id)
        return result

    @gql_field
    async def documents(self, info: Info[GQLContext, Any]) -> List[Document]:
        result = await info.context.documents_of_print_job.load(self.id)
        return result

    @gql_field
    async def transactions(self, info: Info[GQLContext, Any]) -> List[Transaction]:
        result = await info.context.transactions_of_print_job.load(self.id)
        return result

    
    def __init__(
        self,
        id: PrintJobId,
        state: PrintJobState,
        created: datetime.datetime,
        username: Optional[str]
    ):
        assert (
            isinstance(id, UUID)
            and (not username or isinstance(username, str))
            and isinstance(state, PrintJobState)
            and isinstance(created, datetime.datetime)
        )
        self.id = id
        self.state = state
        self.created = created
        self.username = username

    async def load_eagerly(self, context: GQLContext) -> None:
        """
        Loads all data that is otherwise lazily resolved. This allows to return
        the order even if it was deleted from the database.
        """
        documents, _, _ = await asyncio.gather(
            context.documents_of_order.load(self.id),
            context.lectures_of_order.load(self.id),
            context.examiners_of_order.load(self.id),
        )
        # With asyncio.gather the loads can be batched by the data loaders.
        # Note that the documents already contain the lectures and examiners.
        await asyncio.gather(*[d.load_eagerly(context) for d in documents])

    @staticmethod
    def from_db(row: Any) -> PrintJob:
        return PrintJob(
            PrintJobId(row.print_job_id),
            PrintJobState.from_db_str(row.job_state),
            row.created,
            row.username,
        )

    @staticmethod
    def from_model(model: models.PrintJobs) -> PrintJob:
        return PrintJob(
            model.print_job_id,
            PrintJobState.from_db_str(model.job_state.value),
            model.created,
            model.username
        )

@gql_enum
class PrintJobState(Enum):
    WAITING = "WAITING"
    PENDING = "PENDING"
    HELD = "HELD"
    PROCESSING = "PROCESSING"
    STOPPED = "STOPPED"
    CANCELLED = "CANCELLED"
    ABORTED = 'ABORTED'
    FINISHED = "FINISHED"
    UNKNOWN = "UNKNOWN"

    @staticmethod
    def from_db_str(val: str) -> PrintJobState:
        if val == "waiting":
            return PrintJobState.WAITING
        elif val == "pending":
            return PrintJobState.PENDING
        elif val == "held":
            return PrintJobState.HELD
        elif val == "processing":
            return PrintJobState.PROCESSING
        elif val == "stopped":
            return PrintJobState.STOPPED
        elif val == "cancelled":
            return PrintJobState.CANCELLED
        elif val == "aborted":
            return PrintJobState.ABORTED
        elif val == "finished":
            return PrintJobState.FINISHED
        elif val == "unknown":
            return PrintJobState.UNKNOWN
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == PrintJobState.WAITING:
            return "waiting"
        elif self == PrintJobState.PENDING:
            return "pending"
        elif self == PrintJobState.HELD:
                return "held"
        elif self == PrintJobState.PROCESSING:
            return "processing"
        elif self == PrintJobState.STOPPED:
            return "stopped"
        elif self == PrintJobState.CANCELLED:
            return "cancelled"
        elif self == PrintJobState.ABORTED:
            return "aborted"
        elif self == PrintJobState.UNKNOWN:
            return "unknown"
        else:
            return "finished"

def query_users_open_print_jobs(connection: Connection, username: str) -> List[PrintJob]:
    stmt = (
        select(models.PrintJobs)
        .where(models.PrintJobs.job_state.not_in([models.PrintJobState.ABORTED, models.PrintJobState.CANCELLED, models.PrintJobState.FINISHED]))
        .where(models.PrintJobs.username.like(username))
    )
    rows = connection.execute(stmt).all()
    return [PrintJob.from_db(row) for row in rows]

def query_print_job_by_id(connection: Connection, id: PrintJobId) -> Optional[PrintJob]:
    stmt = (
        select(models.PrintJobs)
        .where(models.PrintJobs.job_state.not_in([models.PrintJobState.ABORTED, models.PrintJobState.CANCELLED, models.PrintJobState.FINISHED]))
        .where(models.PrintJobs.print_job_id==str(id))
    )
    row = connection.execute(stmt).one_or_none()
    return PrintJob.from_db(row) if row is not None else None

def query_prepared_undo_transaction_by_print_job_id(connection: Connection, id: PrintJobId) -> List[PreparedUndoTransaction]:
    stmt = (
        select(models.PreparedUndoTransactions)
        .select_from(models.t_unhandled_failed_print_jobs)
        .join(models.t_print_jobs_undo_transactions, models.t_print_jobs_undo_transactions.c.print_job_id == models.t_unhandled_failed_print_jobs.c.print_job_id)
        .join(models.PreparedUndoTransactions, models.PreparedUndoTransactions.prepared_undo_transaction_id == models.t_print_jobs_undo_transactions.c.prepared_undo_transaction_id)
        .where(models.t_unhandled_failed_print_jobs.c.print_job_id==str(id))
    )
    rows = connection.execute(stmt).all()
    return [PreparedUndoTransaction.from_db(row) for row in rows]