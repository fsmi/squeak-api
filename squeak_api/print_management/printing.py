from concurrent.futures import Executor, ThreadPoolExecutor
from contextlib import asynccontextmanager
import tempfile
import logging
from pathlib import Path
from typing import List, Tuple, Optional, AsyncGenerator, Callable, Dict, Set, Any
from dataclasses import dataclass
from uuid import uuid4
from datetime import datetime
from sqlalchemy import update, insert, select, delete, Connection
import time
import asyncio
from queue import Queue
import threading
import shutil
import copy

from squeak_api import cfg, database, models
from squeak_api.printing import PrintJobState
from squeak_api.frontpage import BillingEntry, BillingInformation, EntryType
from squeak_api.scalars import DocumentId, PrinterId, PaymentMethodId, AccountingPositionId, PrintJobId
from squeak_api.accounting import Money, Transaction, Lecture, TransactionType, operations, PreparedUndoTransaction
from squeak_api.error import (map_error, InvalidIdError, StringTooLargeError, PriceError, DataKind,
                              PaymentMethodNegativePriceError, TransactionAbortedError, GeneralError, UserError)
from squeak_api.files import FileHandler
from squeak_api.files.pdf import reverse_pages
from squeak_api.query_impl.id_queries import transactions_by_id
from squeak_api.printing import PrinterConnection, PrintJobStateDescription
from squeak_api.mutation_impl.transactions import print_errors

from . import PrintJobDefinition, FdQueue, END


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
                connection, transaction.id, job.rollback_info.username, undo_payment_method_id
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
        print_job_id=job.id,
        reason=error,
        error_message=error_message,
        aborted_transactions=aborted_transactions,
        undo_transactions=[PreparedUndoTransaction.from_model(transaction) for transaction in undo_transactions],
        payment_method_id=payment_method_id,
        undo_payment_method_id=undo_payment_method_id
    )
    return transaction_aborted_error, aborted_transactions


def create_print_job(
    job: PrintJobDefinition,
    username: str,
) -> models.PrintJobs:
    with database.connect() as connection:
        stmt = (
            insert(models.PrintJobs)
            .values(
                print_job_id=job.id,
                printer_id=job.printer_id,
                username=username
            )
            .returning(models.PrintJobs)
        )
        print_job = connection.execute(stmt).mappings().one()
        stmt = (
            insert(models.t_print_job_transactions)
            .values([{ 'print_job_id': job.id, 'transaction_id': transaction.serial_id } for transaction in job.rollback_info.done_transactions])
            .returning(models.t_print_job_transactions.c.print_job_id)
        )
        rows = connection.execute(stmt).all()
        logging.error(f"rowcount: {len(rows)}, transactions: {len(job.rollback_info.done_transactions)}")
        assert len(rows) == len(job.rollback_info.done_transactions)
        stmt = (
            insert(models.t_print_job_documents)
            .values([{ 'print_job_id': job.id, 'document_id': document_id } for document_id in job.document_ids])
            .returning(models.t_print_job_documents.c.print_job_id)
        )
        rows = connection.execute(stmt).all()
        assert len(rows) == len(job.document_ids)
        connection.commit()
        return print_job

def update_print_job_state(id: PrintJobId, state: PrintJobState, data: Optional[str]=None) -> models.PrintJobs:
    with database.connect() as connection:
        stmt = (
            update(models.PrintJobs)
            .where(models.PrintJobs.print_job_id == id)
            .values(job_state=state.to_db_str(),print_job_data=data)
            .returning(models.PrintJobs)
        )
        row = connection.execute(stmt).mappings().one()
        connection.commit()
        return row

def any_unresolved_failed_print_jobs(username: str) -> bool:
    with database.connect() as connection:
        stmt = (
            select(models.t_unhandled_failed_print_jobs)
            .where(models.t_unhandled_failed_print_jobs.c.username==username)
        )
        return connection.execute(stmt).rowcount > 0

FINAL_STATES = [PrintJobState.ABORTED, PrintJobState.FINISHED, PrintJobState.CANCELLED]

class PrintWorker:
    TIMEOUT=5

    executor: Executor
    is_shutdown: bool
    invalidate_invoice: Callable[[PrintJobId],None]

    handler: FileHandler
    jobs: Dict[PrintJobId, PrintJobDefinition]
    job_mapping: Dict[PrintJobId, int]
    job_progress: Dict[PrintJobId, PrintJobStateDescription]
    job_polling_time: float
    job_subscribers: Dict[PrintJobId, Set[FdQueue]]
    job_results: Dict[PrintJobId, List[Transaction] | TransactionAbortedError]
    job_mutex: Dict[PrintJobId, threading.Event]

    job_state_start: Dict[PrintJobId, threading.Event]
    job_state_end: Dict[PrintJobId, threading.Event]

    _lock: threading.RLock

    def __init__(self, invalidate_invoice: Callable[[PrintJobId],None], max_workers=16, job_polling_time=2.):
        self.executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="squeak-print-job")
        self.is_shutdown = False
        self.invalidate_invoice = invalidate_invoice

        self.job_polling_time = job_polling_time
        self.jobs = {}
        self.job_mapping = {}
        self.job_progress = {}
        self.job_subscribers = {}
        self.job_results = {}
        self.job_mutex = {}
        self.job_state_start = {}
        self.job_state_end = {}

        self._lock = threading.RLock()

        # check whether there are unfinished jobs noted in the db, e.g. after a power loss or server crash.
        # If so, then try to retrieve their current status and handle them until they finish.
        # As the undo statements are already created, there won't be much different to the normal handling of the jobs.
        # If there status cannot be retrieved anymore, handle them as cancelled and thus offload the verification of the job to the client/user.
        with database.connect() as connection:
            stmt = (
                select(models.PrintJobs)
                .where(models.PrintJobs.job_state.not_in([PrintJobState.ABORTED.to_db_str(), PrintJobState.CANCELLED.to_db_str(), PrintJobState.FINISHED.to_db_str()]))
            )
            open_jobs = connection.execute(stmt).mappings().all()
            stmt = (
                update(models.PrintJobs)
                .values(job_state=PrintJobState.UNKNOWN.to_db_str())
                .where(models.PrintJobs.print_job_id.in_([job.print_job_id for job in open_jobs]))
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

    def _shutdown(self, wait: bool = False):
        self.is_shutdown = True
        self.executor.shutdown(wait=wait, cancel_futures=True)

    def _register(self, job: PrintJobDefinition):
        with self._lock:
            if (id := job.id) in self.jobs:
                raise ValueError(f"duplicate print job id {job.id}")
            self.jobs[id] = job
            self.job_mutex[id] = threading.Event()
            self.job_state_start[id] = threading.Event()
            self.job_state_end[id] = threading.Event()
            self.job_subscribers[id] = set()

    def _set_progress(self, job_id: PrintJobId, progress: PrintJobStateDescription):
        with self._lock:
            self.job_progress[job_id] = progress
        self._update_subscribers(job_id)

    def _finish(self, job_id: PrintJobId):
        self._end_subscribers(job_id)
        with self._lock:
            self.jobs.pop(job_id, None)
            self.job_mapping.pop(job_id, None)
            self.job_mutex.pop(job_id, None)
            self.job_state_start.pop(job_id, None)
            self.job_state_end.pop(job_id, None)

    def _recover_open_jobs(self):
        # check whether there are unfinished jobs noted in the db, e.g. after a power loss or server crash.
        # If so, then try to retrieve their current status and handle them until they finish.
        # As the undo statements are already created, there won't be much different to the normal handling of the jobs.
        # If there status cannot be retrieved anymore, handle them as cancelled and thus offload the verification of the job to the client/user.
        open_jobs = []
        with database.connect() as connection:
            stmt = (
                select(models.PrintJobs)
                .where(models.PrintJobs.job_state.not_in([PrintJobState.ABORTED, PrintJobState.CANCELLED, PrintJobState.FINISHED]))
            )
            open_jobs = connection.execute(stmt).mappings().all()
            stmt = (
                update(models.PrintJobs)
                .values(job_state=PrintJobState.UNKNOWN)
                .where(models.PrintJobs.print_job_id.in_([job.id for job in open_jobs]))
            )
            connection.execute(stmt)
            connection.commit()

        print_handler: PrinterConnection = cfg.printing.printer_connection
        for job in open_jobs:
            self.executor.submit(
                self._recover_unknown_job,
                job,
                print_handler
            )

    def _recover_unknown_job(self, job: models.PrintJobs, print_handler: PrinterConnection):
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

    def check_can_print(self, username: str):                          
        if username and any_unresolved_failed_print_jobs(username):
            raise UserError(GeneralError("PRINT_JOB_FORBIDDEN"))
        
    def submit(self, job: PrintJobDefinition, username: str) -> PrintJobId:
        self.check_can_print(username)
        self._register(job)
        started = self.job_mutex[job.id]
        future = self.executor.submit(self._handle_print_job, job, username)
        if not started.wait(self.TIMEOUT):
            if future.cancel():                     # never started, so treat it as failed (no zombie job)
                logging.error("print executor busy, job %s never started", job.id)
                error, _ = recover_from_printing_error_after_submission(
                    job, TimeoutError("print job could not be started"))
                with self._lock:
                    self.job_results[job.id] = error
                    self.job_progress[job.id] = PrintJobStateDescription(state=PrintJobState.ABORTED)
                self._finish(job.id)
                return job.id
            logging.error(f"debug: waiting at indefinite lock")
            started.wait()                          # it's running, just slow
            logging.error(f"debug: after indefinite")
        return job.id

    def print_sync(self, job: PrintJobDefinition, username: str) -> None | TransactionAbortedError:
        self.check_can_print(username)
        create_print_job(job, username)
        result, _ = self._execute_print(job, sync=True)
        update_print_job_state(job.id, PrintJobState.FINISHED)
        return result if isinstance(result, TransactionAbortedError) else self.retrieve_job_result(job.id)

    def _execute_print(self, job: PrintJobDefinition, sync: bool = True) -> Tuple[TransactionAbortedError | Optional[int], models.PreparedUndoTransactions]:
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
        logging.error(f"debug: before setting")
        if (started := self.job_mutex.get(job.id)) is not None:
            logging.error(f"debug: setting")
            started.set()
        try:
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
                        handler, job.printer_id, job.tag, frontpage, job.document_ids, job.logging_info.num_pages
                    )
            else:
                id = cfg.printing.printer_connection.print_exams(
                    handler, job.printer_id, job.tag, None, job.document_ids, job.logging_info.num_pages
                )
            
            logging.info("Print job sent")
            return id, prepared_undo_transactions
        except Exception as e:
            logging.error(f"received during printing: {e}")
            return recover_from_printing_error_after_submission(job, e, prepared_undo_transactions)
            
    def _handle_print_job(self, job: PrintJobDefinition, username: str):
        try:
            print_job = create_print_job(job, username)
            self._set_progress(job.id, PrintJobStateDescription(state=print_job.job_state))
            mapped_id, undo_transactions = self._execute_print(job, sync=False)

            if isinstance(mapped_id, TransactionAbortedError):
                logging.error(
                    f"Some error during print job execution of job {job.id}."
                    f"Keeping the tempdir: {job.output_path}"
                )
                with self._lock:
                    self.job_results[job.id] = mapped_id
                self._set_progress(job.id, PrintJobStateDescription(state=PrintJobState.ABORTED))
                # TODO: Handle remaining stuff
                return

            with self._lock:
                self.job_mapping[job.id] = mapped_id
            self._poll_job_state(job.id, job.printer_id, cfg.printing.printer_connection)
            if (state := self.job_progress[job.id]).state in [PrintJobState.CANCELLED, PrintJobState.ABORTED]:
                msg = Exception(f"Print job was cancelled or aborted. Last reason: {state.reason}; {state.message}")
                result, _ = recover_from_printing_error_after_submission(job, msg, undo_transactions)
            else:
                result = job.rollback_info.done_transactions
                shutil.rmtree(job.output_path, ignore_errors=True)
            with self._lock:
                self.job_results[job.id] = result
        except Exception as e:
            logging.exception("print job %s crashed, keeping %s", job.id, job.output_path)
            if job.id not in self.job_results:
                try:
                    error, _ = recover_from_printing_error_after_submission(job, e)
                    self.job_results[job.id] = error
                    update_print_job_state(job.id, PrintJobState.ABORTED)
                finally:
                    self._set_progress(job.id, PrintJobStateDescription(state=PrintJobState.ABORTED))
        finally:
            if (started := self.job_mutex.get(job.id)) is not None:
                started.set()
            self._finish(job.id)

    def _poll_job_state(self, job_id: PrintJobId, printer_id: PrinterId, print_handler: PrinterConnection):
        state = self._update_job_state(job_id, printer_id, print_handler)
        start, end = self.job_state_start[job_id], self.job_state_end[job_id]
        while not end.is_set() and state.state not in FINAL_STATES:
            start_time = time.monotonic()
            state = self._update_job_state(job_id, printer_id, print_handler)
            # quickly end instead of waiting an additional cycle
            if state.state in FINAL_STATES:
                break
            duration = time.monotonic() - start_time

            # wait for the cancel signal to be set
            # this ensures that any intervened state will not be overridden by an unlucky timing with _update_job_state
            start.set()
            if end.wait(max(0, self.job_polling_time - duration)) or self.is_shutdown:
                break
            else:
                start.clear()
        self._update_subscribers(job_id)
        update_print_job_state(job_id, self.job_progress[job_id].state)

    def _update_job_state(self, job_id: PrintJobId, printer_id: PrinterId, print_handler: PrinterConnection) -> PrintJobStateDescription:
        state = print_handler.get_print_state(printer_id, self.job_mapping[job_id])
        self.job_progress[job_id] = state
        self._update_subscribers(job_id)
        data = self.job_mapping.get(job_id, None)
        update_print_job_state(job_id, state.state, str(data) if data is not None else None)
        return state

    def cancel_job(self, id: PrintJobId) -> bool | InvalidIdError:
        job = self.jobs.get(id)
        if job is None:
            return InvalidIdError(DataKind.PRINT_JOB, id)
        if id not in self.job_mapping:              # not sent to the printer yet
            return False
        self.job_state_start[id].wait()
        if self.job_progress[id].state in FINAL_STATES:
            return False
        if not cfg.printing.printer_connection.cancel_print(job.printer_id, self.job_mapping[id]):
            return False
        self.job_progress[id].state = PrintJobState.CANCELLED
        self.job_state_end[id].set()
        return True

    def mark_job_as_finished(self, id: PrintJobId) -> None | InvalidIdError:
        if id not in self.jobs and id not in self.job_progress:
            with database.connect() as connection:
                stmt = (
                    select(models.PrintJobs.print_job_id)
                    .where(models.PrintJobs.print_job_id == id)
                )
                row = connection.execute(stmt).one_or_none()
                if row is None:
                    return InvalidIdError(DataKind.PRINT_JOB, id)
                # job is not running anymore -> it is finished
                # gracefully update the database to ensure the final state is finished
                stmt = (
                    update(models.PrintJobs)
                    .where(models.PrintJobs.print_job_id==id)
                    .values(job_state=PrintJobState.FINISHED)
                )
                
        if self.job_progress[id].state in FINAL_STATES:
            return GeneralError("PRINT_JOB_ALREADY_FINISHED")
        self.job_state_start[id].wait()
        self.job_results[id] = self.jobs[id].rollback_info.done_transactions
        self.job_progress[id].state = PrintJobState.FINISHED
        self.job_state_end[id].set()
        return

    def retrieve_job_result(self, id: PrintJobId) -> List[Transaction] | InvalidIdError | TransactionAbortedError | GeneralError:
        if id not in self.job_results and id not in self.jobs:
            return InvalidIdError(DataKind.PRINT_JOB, id)
        if id in self.job_progress and self.job_progress[id].state not in FINAL_STATES:
            return GeneralError("PRINT_JOB_NOT_FINISHED")
        result = self.job_results[id]
        self.jobs.pop(id, None)
        self.job_progress.pop(id, None)
        self.job_mapping.pop(id, None)
        self.job_subscribers.pop(id, None)
        if not isinstance(result, TransactionAbortedError):
            # print was successfull, we don't need the data anymore
            self.invalidate_invoice(id)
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

    def get_state(self, job_id) -> PrintJobStateDescription | InvalidIdError:
        if job_id not in self.job_progress:
            return InvalidIdError(DataKind.PRINT_JOB, job_id)
        return self.job_progress[job_id]

    def subscribe(self, job_id: PrintJobId) -> FdQueue | InvalidIdError:
        with self._lock:
            progress = self.job_progress.get(job_id)
            if progress is None and job_id not in self.job_subscribers:
                return InvalidIdError(DataKind.PRINT_JOB, job_id)
            q = FdQueue()
            self.job_subscribers.setdefault(job_id, set()).add(q)
        if progress is not None:
            q.put(copy.copy(progress))
        return q

    def _update_subscribers(self, job_id: PrintJobId):
        if (progress := self.job_progress.get(job_id)) is None:
            return
        desc = copy.copy(progress)
        queues = self.job_subscribers.get(job_id, ())
        for queue in queues:
            queue.put(desc)
        if any(queue.closed for queue in queues):
            with self._lock:
                self.job_subscribers[job_id] = {queue for queue in queues if not queue.closed}

    def _end_subscribers(self, job_id: PrintJobId):
        with self._lock:
            for queue in self.job_subscribers.pop(job_id, ()):
                queue.put(END)
                queue.close()