import logging
from pathlib import Path
from typing import List, Tuple, Optional, Callable
from dataclasses import dataclass
from datetime import datetime
import socket
import pickle

from squeak_api import cfg
from squeak_api.frontpage import BillingEntry, BillingInformation, EntryType
from squeak_api.scalars import DocumentId, PrinterId, PaymentMethodId, AccountingPositionId, PrintJobId
from squeak_api.accounting import Money, Transaction, Lecture, TransactionType
from squeak_api.error import TransactionAbortedError
from squeak_api.files.pdf import reverse_pages

# sentinel for the subscription queue
class _End:
    pass
END = _End()

class FdQueue:
    """File-Descriptor based queue handled by the kernel usable to create cross-process queues."""
    def __init__(self):
        self._sock, self.peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self._sock.setblocking(False)
        self.closed = False

    def put(self, item, block=True, timeout=None):
        if self.closed:
            return
        try:
            self._sock.send(pickle.dumps(item))
        except OSError:
            self.close()

    def close(self):
        if not self.closed:
            self.closed = True
            try:
                self._sock.close()
            except OSError:
                pass
            
@dataclass
class PrintJobLoggingInfo:
    printer_name: Optional[str]
    total_price: Optional[Money]
    lectures: List[str]
    num_pages: Optional[int]

@dataclass
class FailedPrintRollbackInfo:
    username: Optional[str]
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