import pickle, socket
import os

from typing import Optional, List


from squeak_api.accounting import Transaction
from squeak_api.accounting.cash_register import Invoice
from squeak_api.error import InvalidIdError, GeneralError, TransactionAbortedError
from squeak_api.scalars import PrintJobId, AccountingPositionId, PaymentMethodId

from .rpc import FdReply
from .printing import PrintWorker, PrintJobStateDescription, PrintJobDefinition
from .invoices import PrintInvoiceManager

class SqueakPrintManagementService:
    invoices: PrintInvoiceManager
    printing: PrintWorker

    def __init__(self, max_workers=16, job_polling_time=2.):
        self.invoices = PrintInvoiceManager()
        self.printing = PrintWorker(
            invalidate_invoice=lambda id: self.invoices.remove_invoice(id),
            max_workers=max_workers,
            job_polling_time=job_polling_time
        )

    def _shutdown(self, wait=False):
        self.printing._shutdown(wait)

    def ping(self) -> int:
        return os.getpid()
    # invoices
    def create_invoice(
        self,
        id: PrintJobId, 
        accounting_position_id: AccountingPositionId, 
        payment_method_id: PaymentMethodId
    ):
        return self.invoices.create_invoice_for_job(id, accounting_position_id, payment_method_id)
    def invalidate_invoice(self, id: PrintJobId):
        return self.invoices.remove_invoice(id)
    def has_invoice(self, job_id: PrintJobId) -> bool:
        return self.invoices.has_invoice(job_id)
    def commit_invoice(self, job_id: PrintJobId):
        return self.invoices.commit(job_id)
    def revert_invoice(self, job_id: PrintJobId):
        return self.invoices.revert(job_id)
    def record_transaction(self, job_id: PrintJobId, transaction: Transaction):
        return self.invoices.record_transaction(job_id, transaction)
    
    # print jobs
    def check_can_print(self, username: str):
        return self.printing.check_can_print(username)
    def create_print_job(self, job: PrintJobDefinition, username: str) -> PrintJobId:
        return self.printing.submit(job, username)
    def print_sync(self, job: PrintJobDefinition, username: str) -> None | TransactionAbortedError:
        return self.printing.print_sync(job, username)
    def get_print_job_state(self, job_id: PrintJobId) -> PrintJobStateDescription | InvalidIdError:
        return self.printing.get_state(job_id)
    def get_result(self, job_id: PrintJobId,) -> List[Transaction] | InvalidIdError | TransactionAbortedError | GeneralError:
        return self.printing.retrieve_job_result(job_id)
    def cancel_print_job(self, job_id: PrintJobId) -> bool | InvalidIdError:
        return self.printing.cancel_job(job_id)
    def mark_as_finished(self, job_id: PrintJobId) -> None | InvalidIdError:
        return self.printing.mark_job_as_finished(job_id)
    def subscribe(self, job_id: PrintJobId) -> FdReply:
        q = self.printing.subscribe(job_id)
        if isinstance(q, InvalidIdError):
            raise q
        return FdReply(None, q.peer)
