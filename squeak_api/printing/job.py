from concurrent.futures import Executor, ThreadPoolExecutor
from contextlib import asynccontextmanager
import tempfile
import logging
from pathlib import Path
from typing import List, Tuple, Optional, AsyncGenerator, Callable, Dict, Set
from dataclasses import dataclass
from uuid import uuid4
from datetime import datetime
from sqlalchemy import update, insert, select, delete, Connection
import time
import asyncio
from asyncio.queues import Queue
import threading

from squeak_api import cfg, database, models
from squeak_api.auth import Actor
from squeak_api.frontpage import BillingEntry, BillingInformation, EntryType
from squeak_api.scalars import DocumentId, PrinterId, PaymentMethodId, AccountingPositionId, PrintJobId
from squeak_api.accounting import Money, Transaction, Lecture, TransactionType, operations, PreparedUndoTransaction
from squeak_api.accounting.cash_register import Invoice
from squeak_api.error import (map_error, InvalidIdError, StringTooLargeError, PriceError, DataKind,
                              PaymentMethodNegativePriceError, TransactionAbortedError, GeneralError, UserError)
from squeak_api.files import FileHandler
from squeak_api.files.pdf import reverse_pages
from squeak_api.query_impl.id_queries import transactions_by_id
from squeak_api.printing import PrinterConnection, PrintJobStateDescription


from . import PrintJobState, PrintJob

print_errors = (InvalidIdError, StringTooLargeError, PriceError, PaymentMethodNegativePriceError, TransactionAbortedError, GeneralError)

def _get_undo_payment_method(connection: Connection, payment_method_id: PaymentMethodId) -> PaymentMethodId:
    undo_payment_method_id = payment_method_id
    # use another payment method if this one isn't capable of a payout
    if (not operations.payment_method_can_payout(connection, payment_method_id) 
        and (default_payout := operations.default_payout_payment_method(connection)) is not None):
        undo_payment_method_id = default_payout
    return undo_payment_method_id

def _generate_prepare_undo_statements(
    connection: Connection,
    job: PrintJobDefinition,
    undo_payment_method_id: PaymentMethodId
) -> List[models.PreparedUndoTransactions]:
    undo_transactions = []

    for transaction in job.rollback_info.done_transactions:
        undo_transactions.append(
            operations.prepare_undo_transaction(
                connection, transaction.id, job.rollback_info.actor, undo_payment_method_id
            )
        )
    return undo_transactions

def recover_from_printing_error_after_submission(
    job: PrintJobDefinition,
    e: Exception,
    undo_transactions: Optional[List[PreparedUndoTransaction]] = None
) -> Tuple[TransactionAbortedError, models.PreparedUndoTransactions]:
    payment_method_id = job.rollback_info.payment_method_id
    done_transactions = job.rollback_info.done_transactions

    # This is best effort only!!
    # There is really not much we can do if the connection
    # or invoice commits fail
    logging.error(
        "Printing failed after database commit - undoing "
        f"""transactions: {[
            (t.id, str(t.value), t.transaction_type.value)
            for t in done_transactions
        ]}"""
    )
    logging.error(f"Encountered exception: {e}")

    with database.connect() as connection:
        undo_payment_method_id = payment_method_id

        undo_payment_method_id = _get_undo_payment_method(connection, job.rollback_info.payment_method_id)
        if undo_transactions is None:
            stmt = (
                select(models.PreparedUndoTransactions)
                .select_from(models.PreparedUndoTransactions)
                .join(models.PreparedUndoTransactions.print_job)
                .where(models.PrintJobs.print_job_id==job.id)
            )
            undo_transactions = connection.execute(stmt).mappings().all()
            if len(undo_transactions) == 0:
                undo_transactions = _generate_prepare_undo_statements(connection, job, undo_payment_method_id)
        stmt = (
            select(models.PreparedUndoTransactions)
        )
        connection.commit()

    aborted_transactions = transactions_by_id([transaction.id for transaction in done_transactions])

    error = None
    error_message = None
    try:
        error = map_error(e, print_errors)
    except:
        # as this will most likely be a critical issue requiring manual and timely intervention
        # and as the users capable of printing are trustworthy, we just return the exception message to the client.
        # For those reasons it is okay to potentially reveal critical, secret information.
        # Just to clarify: In the current implementation, there won't be any confidential information in part of any exception catchable here.
        error_message = str(e)

    transaction_aborted_error = TransactionAbortedError(
        reason=error,
        error_message=error_message,
        aborted_transactions=aborted_transactions,
        undo_transactions=[PreparedUndoTransaction.from_model(transaction) for transaction in undo_transactions],
        payment_method_id=payment_method_id,
        undo_payment_method_id=undo_payment_method_id
    )
    return transaction_aborted_error, aborted_transactions

def update_print_job_state(id: PrintJobId, state: PrintJobState, data: Optional[str]=None) -> PrintJob:
    with database.connect() as connection:
        stmt = (
            update(models.PrintJobs)
            .where(models.PrintJobs.print_job_id == id)
            .values(job_state=state.to_db_str(),print_job_data=data)
            .returning(models.PrintJobs)
        )
        row = connection.execute(stmt).one()
        connection.commit()
        return PrintJob.from_db(row)

def create_print_job(
    job: PrintJobDefinition,
    actor: Actor,
) -> PrintJob:
    with database.connect() as connection:
        stmt = (
            insert(models.PrintJobs)
            .values(
                print_job_id=job.id,
                printer_id=job.printer_id,
                username=actor.user.username
            )
            .returning(models.PrintJobs)
        )
        print_job = connection.execute(stmt).mappings().one()
        stmt = (
            insert(models.t_print_job_transactions)
            .values([{ 'print_job_id': job.id, 'transaction_id': transaction.serial_id } for transaction in job.rollback_info.done_transactions])
        )
        assert connection.execute(stmt).rowcount == len(job.rollback_info.done_transactions)
        stmt = (
            insert(models.t_print_job_documents)
            .values([{ 'print_job_id': job.id, 'document_id': document_id } for document_id in job.document_ids])
        )
        assert connection.execute(stmt).rowcount == len(job.document_ids)
        connection.commit()
        return PrintJob.from_model(print_job)

def any_unresolved_failed_print_jobs(actor: Actor) -> bool:
    with database.connect() as connection:
        stmt = (
            select(models.t_unhandled_failed_print_jobs)
            .where(models.t_unhandled_failed_print_jobs.c.username==actor.user.username)
        )
        return connection.execute(stmt).rowcount > 0

@dataclass
class PrintJobLoggingInfo:
    printer_name: Optional[str]
    total_price: Optional[Money]
    lectures: List[str]
    num_pages: Optional[int]

@dataclass
class FailedPrintRollbackInfo:
    actor: Actor
    done_transactions: List[Transaction]
    payment_method_id: PaymentMethodId
    accounting_position_id: AccountingPositionId

class PrintJobDefinition:
    id: PrintJobId
    output_path: Path
    frontpage_path: Path
    printer_id: PrinterId
    document_ids: List[DocumentId]
    tag: str
    frontpage: bool = False
    _do_sync: Callable[[],TransactionAbortedError | None]
    _submit: Callable[[],None]
    logging_info: PrintJobLoggingInfo
    rollback_info: FailedPrintRollbackInfo

    # use two signals to update (and thus cancel or finish) print jobs manually
    # the barrier is required for the intervener to ensure that the changed state will be picked up
    # and the signal is used to pause the intervented job until the intervener updated the job.
    _cancel_end: threading.Event
    _cancel_start: threading.Event

    def __init__(
        self, 
        id: PrintJobId,
        output_path: Path,
        _do_sync: Callable[[PrintJobDefinition],TransactionAbortedError | None],
        _submit: Callable[[PrintJobDefinition],None]
    ):
        self.id = id
        self.output_path = output_path
        if output_path.is_file():
            self.frontpage_path = output_path
        else:
            self.frontpage_path = output_path / "frontpage"
        self._do_sync = lambda: _do_sync(self)
        self._submit = lambda : _submit(self)
        self.logging_info = PrintJobLoggingInfo(None, None, [], None)
        self._cancel_end = threading.Event()
        self._cancel_start = threading.Event()

    def do_sync(self) -> TransactionAbortedError | None:
        return self._do_sync()

    def submit(self) -> None:
        return self._submit()

    def set_frontpage(
        self,
        exam_price: Money,
        exam_transaction: Transaction,
        num_documents: int,
        num_pages: int,
        further_transactions: List[Tuple[Transaction, Lecture]],
        donation: Money,
    ):
        logging.debug(
            "Creating frontpage: print_billing="
            f"{cfg.printing.print_billing}, reverse_orientation="
            f"{cfg.printing.reverse_frontpage_orientation}"
        )

        billing = None
        if cfg.printing.print_billing:
            exam_entry = BillingEntry.print(
                exam_price,
                exam_transaction.net_value,
                exam_transaction.transaction_type.tax_rate(),
                num_documents,
                num_pages,
            )
            entries = [exam_entry]

            for t, lecture in further_transactions:
                if t.transaction_type == TransactionType.DEPOSIT_TAKEN:
                    entry_type = EntryType.DEPOSIT
                elif t.transaction_type == TransactionType.DEPOSIT_RETURNED:
                    entry_type = EntryType.RETURN_DEPOSIT
                else:
                    assert t.transaction_type == TransactionType.REWARD
                    entry_type = EntryType.REWARD
                entry = BillingEntry.general(
                    entry_type,
                    t.value,
                    t.net_value,
                    t.transaction_type.tax_rate(),
                    lecture.display_name,
                )
                entries.append(entry)

            if donation.value > 0:
                donation_entry = BillingEntry.donation(donation)
                entries.append(donation_entry)
            billing = BillingInformation(datetime.now(), entries)

        cfg.printing.frontpage_generator.create_frontpage(
            self.tag, self.frontpage_path, billing
        )
        if cfg.printing.reverse_frontpage_orientation:
            reverse_pages(self.frontpage_path)
        self.frontpage = True

class PrintJobWorker:
    TIMEOUT=5
    executor: Executor
    is_shutdown: bool
    handler: FileHandler
    jobs: Dict[PrintJobId, PrintJobDefinition]
    job_mapping: Dict[PrintJobId, int]
    job_progress: Dict[PrintJobId, PrintJobStateDescription]
    job_polling_time: float
    job_subscribers: Dict[PrintJobId, Set[Queue]]
    job_results: Dict[PrintJobId, List[Transaction] | TransactionAbortedError]
    job_mutex: Dict[PrintJobId, threading.Event]
    # it is not nice that the print job worker needs to keep track
    # of financial data. Should emit events for a finance listener to work with,
    # handle 
    job_invoices: Dict[PrintJobId, Invoice]

    def __init__(self, max_workers=4, job_polling_time=2.):
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        self.is_shutdown = False

        self.job_polling_time = job_polling_time
        self.jobs = {}
        self.job_mapping = {}
        self.job_progress = {}
        self.job_subscribers = {}
        self.job_results = {}
        self.job_invoices = {}
        self.job_mutex = {}

        # check whether there are unfinished jobs noted in the db, e.g. after a power loss or server crash.
        # If so, then try to retrieve their current status and handle them until they finish.
        # As the undo statements are already created, there won't be much different to the normal handling of the jobs.
        # If there status cannot be retrieved anymore, handle them as cancelled and thus offload the verification of the job to the client/user.
        with database.connect() as connection:
            stmt = (
                select(models.PrintJobs)
                .where(models.PrintJobs.job_state.not_in([models.PrintJobState.ABORTED, models.PrintJobState.CANCELLED, models.PrintJobState.FINISHED]))
            )
            open_jobs = connection.execute(stmt).mappings().all()
            stmt = (
                update(models.PrintJobs)
                .values(job_state=models.PrintJobState.UNKNOWN)
                .where(models.PrintJobs.print_job_id.in_([job.id for job in open_jobs]))
            )
            connection.execute(stmt)

            print_handler: PrinterConnection = cfg.printing.printer_connection
            def recover_unknown_job(job: models.PrintJobs):
                if job.print_job_data is None or (
                    self._update_job_state(job.print_job_id, job.printer_id, int(job.print_job_data))
                ) == PrintJobState.UNKNOWN:
                    update_print_job_state(job.print_job_id, PrintJobState.ABORTED, job.print_job_data)
                else:
                    self.job_mapping[job.print_job_id] = int(job.print_job_data)
                    self.job_subscribers[job.print_job_id] = set()
                    self._poll_job_state(job.print_job_id, job.printer_id, print_handler)
                    del self.job_subscribers[job.print_job_id]
                    del self.job_progress[job.print_job_id]
                    del self.job_mapping[job.print_job_id]
                    del self.jobs[job.print_job_id]
            for job in open_jobs:
                self.executor.submit(
                    recover_unknown_job,
                    job,
                )

    def cancel_job(self, id: PrintJobId) -> bool | InvalidIdError:
        if id not in self.jobs:
            return InvalidIdError(DataKind.PRINT_JOB, id)
        self.jobs[id]._cancel_start.wait()
        cancelled = cfg.printing.printer_connection.cancel_print(self.jobs[id].printer_id, self.job_mapping[id])
        if not cancelled:
            return False
        self.job_progress[id].state = PrintJobState.CANCELLED
        self.jobs[id]._cancel_end.set()
        msg = Exception(f"Print job was manually cancelled or aborted.")
        error, _ = recover_from_printing_error_after_submission(self.jobs[id], msg)
        self.job_results[id] = error
        return cancelled
    
    def mark_job_as_finished(self, id: PrintJobId) -> None | InvalidIdError:
        if id not in self.jobs and id not in self.job_progress:
            return InvalidIdError(DataKind.PRINT_JOB, id)
        if self.job_progress[id].state in [PrintJobState.CANCELLED, PrintJobState.ABORTED, PrintJobState.FINISHED]:
            return GeneralError("PRINT_JOB_ALREADY_FINISHED")
        self.jobs[id]._cancel_start.wait()
        self.job_results[id] = self.jobs[id].rollback_info.done_transactions
        self.job_progress[id].state = PrintJobState.FINISHED
        self.jobs[id]._cancel_end.set()
        return

    def retrieve_job_result(self, id: PrintJobId) -> List[Transaction] | InvalidIdError | TransactionAbortedError | GeneralError:
        if id not in self.job_results and id not in self.jobs:
            return InvalidIdError(DataKind.PRINT_JOB, id)
        if id in self.job_progress and self.job_progress[id].state not in [PrintJobState.FINISHED, PrintJobState.CANCELLED, PrintJobState.ABORTED]:
            return GeneralError("PRINT_JOB_NOT_FINISHED")
        result = self.job_results[id]
        self.jobs.pop(id, None)
        self.job_progress.pop(id, None)
        self.job_mapping.pop(id, None)
        self.job_subscribers.pop(id, None)
        if not isinstance(result, TransactionAbortedError):
            # print was successfull, we don't need the data anymore
            self.job_invoices.pop(id, None)
            self.job_results.pop(id, None)

            with database.connect() as connection:
                stmt = (
                    delete(models.t_print_jobs_undo_transactions)
                    .where(models.t_print_jobs_undo_transactions.c.print_job_id==id)
                    .returning(models.t_print_jobs_undo_transactions.c.prepared_undo_transaction_id)
                )
                ids = connection.execute(stmt).scalars().all()
                stmt = (
                    delete(models.PreparedUndoTransactions)
                    .where(models.PreparedUndoTransactions.prepared_undo_transaction_id.in_(ids))
                )
                if (count := connection.execute(stmt).rowcount) != len(ids):
                    logging.error(
                        f"Print job {id} attempted to delete {count} many prepared undo statements, "
                        f"however, only {len(ids)} many are associated to it."
                    )
                    connection.rollback()
                else:
                    connection.commit()
        return result
        

    @asynccontextmanager
    async def job(
        self,
        invoice: Invoice,
        actor: Actor
    ) -> AsyncGenerator[PrintJobDefinition, None, None]:

        if actor.user and any_unresolved_failed_print_jobs(actor):
            raise UserError(GeneralError("PRINT_JOB_FORBIDDEN"))

        tempdir = tempfile.TemporaryDirectory(prefix="squeak_print", delete=False)

        printed = False
        submit = False
        submitted = False

        def execute_job_sync(job: PrintJobDefinition) -> TransactionAbortedError | None:
            nonlocal printed
            printed = True
            result = self._execute_print(job, invoice)
            if isinstance(result, Tuple) and isinstance(result[0], TransactionAbortedError):
                return result[0]
            return None

        def _submit(job: PrintJobDefinition) -> None:
            nonlocal submit
            submit = True
            logging.info(f"print job {job.id} submitted")

        job = PrintJobDefinition(
            PrinterId(uuid4()),
            Path(tempdir.name),
            _do_sync=execute_job_sync,
            _submit=_submit
        )
        self.job_mutex[job.id] = threading.Event()
        yield job
        try:
            if not printed and submit:
                self.executor.submit(
                    self._handle_print_job,
                    job,
                    tempdir,
                    invoice,
                    actor
                )
                submitted = True
                if not await asyncio.to_thread(
                    self.job_mutex[job.id].wait,
                    self.TIMEOUT
                ):
                    raise TimeoutError()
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
            if submit and not submitted:
                logging.error(
                    "The error was during job submission. Attempting to recover correctly.."
                )
                error, _ = recover_from_printing_error_after_submission(job, e)
                self.job_results[job.id] = error
        finally:
            if tempdir is not None:
                tempdir.cleanup()

    def _execute_print(
        self, 
        job: PrintJobDefinition, 
        invoice: Invoice,
        sync: bool = True
    ) -> Tuple[TransactionAbortedError | Optional[int], models.PreparedUndoTransactions] :
        # generate the puts to be able to recover from ongoing prints in case of a server crash
        with database.connect() as connection:
            payment_method_id = _get_undo_payment_method(connection, job.rollback_info.payment_method_id)
            prepared_undo_transactions = _generate_prepare_undo_statements(connection, job, payment_method_id)
            if not sync:
                # we have a separate job, connect the undo statements to the print job
                stmt = (
                    insert(models.t_print_jobs_undo_transactions)
                    .values([
                        { 
                            "print_job_id": job.id, 
                            "prepared_undo_transaction_id": transaction.prepared_undo_transaction_id 
                        } for transaction in prepared_undo_transactions
                    ])
                )
                connection.execute(stmt)
            connection.commit()
        self.job_mutex[job.id].set()

        try:
            self.job_invoices[job.id] = invoice
            handler = cfg.files.file_handler
            
            logging.info(
                f"Starting print job on {job.logging_info.printer_name} (lectures="
                f"{[lecture for lecture in job.logging_info.lectures]}, "
                f"num_pages={job.logging_info.num_pages}, total_price={job.logging_info.total_price}, "
                f"documents={[str(id) for id in job.document_ids]}"
                ")"
            )
            id = None
            if job.frontpage:
                with open(job.frontpage_path, "rb") as frontpage:
                    id = cfg.printing.printer_connection.print_exams(
                        handler, job.printer_id, job.tag, frontpage, job.document_ids
                    )
            else:
                id = cfg.printing.printer_connection.print_exams(
                    handler, job.printer_id, job.tag, None, job.document_ids
                )
            
            logging.info("Print job sent")
            return id, prepared_undo_transactions
        except Exception as e:
            return recover_from_printing_error_after_submission(job, e, prepared_undo_transactions)
            
    def _handle_print_job(
        self, 
        job: PrintJobDefinition, 
        tempdir: tempfile.TemporaryDirectory, 
        invoice: Invoice, 
        actor: Actor,
    ):
        self.jobs[job.id] = job
        self.job_subscribers[job.id] = set()
        print_job = create_print_job(job, actor)
        
        self.job_progress[job.id] = PrintJobStateDescription(state=print_job.state)
        result = self._execute_print(job, invoice, sync=False)

        if isinstance(result, Tuple) and isinstance(result[0], TransactionAbortedError):
            error, undo_transactions = result
            logging.error(
                "Some error during print job execution."
                f"Keeping the tempdir: {job.output_path}"
            )
            update_print_job_state(job.id, PrintJobState.ABORTED)
            self.job_results[job.id] = error
            # TODO: Handle remaining stuff
            return

        mapped_id, undo_transactions = result
        self.job_mapping[job.id] = mapped_id

        print_handler: PrinterConnection = cfg.printing.printer_connection
        self._poll_job_state(job.id, job.printer_id, print_handler)
        if (state := self.job_progress[job.id]).state in [PrintJobState.CANCELLED, PrintJobState.ABORTED]:
            msg = Exception(f"Print job was cancelled or aborted. Last reason: {state.reason}; {state.message}")
            error, _ = recover_from_printing_error_after_submission(job, msg, undo_transactions)
            self.job_results[job.id] = error
        else:
            self.job_results[job.id] = job.rollback_info.done_transactions

        self._end_subscribers(job.id)
        del self.job_mapping[job.id]
        del self.jobs[job.id]
        tempdir.cleanup()

    def _poll_job_state(self, job_id: PrintJobId, printer_id: PrinterId, print_handler: PrinterConnection):
        job = self.jobs[job_id]
        state = self._update_job_state(job_id, printer_id, print_handler)
        while not job._cancel_end.is_set() and (
            state.state not in [PrintJobState.ABORTED, PrintJobState.CANCELLED, PrintJobState.FINISHED]
        ):
            start_time = time.time_ns()
            state = self._update_job_state(job_id, printer_id, print_handler)
            # quickly end instead of waiting an additional cycle
            if state.state in [PrintJobState.ABORTED, PrintJobState.CANCELLED, PrintJobState.FINISHED]:
                break
            duration = (time.time_ns() - start_time) / 10 ** 9

            # wait for the cancel signal to be set
            # this ensures that any intervened state will not be overridden by an unlucky timing with _update_job_state
            job._cancel_start.set()
            if job._cancel_end.wait(max(0, self.job_polling_time - duration)):
                break
            else:
                job._cancel_start.clear()
        self._update_subscribers(job_id)
        update_print_job_state(job_id, self.job_progress[job_id].state)

    def _update_job_state(self, job_id: PrintJobId, printer_id: PrinterId, print_handler: PrinterConnection) -> PrintJobStateDescription:
        state = print_handler.get_print_state(printer_id, self.job_mapping[job_id])
        self.job_progress[job_id] = state
        self._update_subscribers(job_id)
        data = self.job_mapping.get(job_id, None)
        update_print_job_state(job_id, state.state, str(data) if data is not None else None)
        return state

    def _update_subscribers(self, id: PrintJobId):
        for subscriber in self.job_subscribers.get(id, []):
            subscriber.put_nowait(self.job_progress[id])

    def _end_subscribers(self, id: PrintJobId):
        for subscriber in self.job_subscribers.get(id, []):
            subscriber.put_nowait(None)
        del self.job_subscribers[id]
        

    def subscribe_to_job(self, id: PrintJobId, queue: Queue[PrintJobStateDescription]) -> bool:
        if id in self.jobs:
            self.job_subscribers[id].add(queue)
            if (progress := self.job_progress[id]) is not None:
                queue.put_nowait(progress)
            return True
        return False

    def unsubscribe_to_job(self, id: PrintJobId, queue: Queue[PrintJobStateDescription]) -> bool:
        if id in self.jobs:
            self.job_subscribers[id].remove(queue)
            return True
        return False
    
    def shutdown(self, wait: bool = True):
        self.executor.shutdown(wait=wait)
        self.is_shutdown = True
