from typing import Any, Optional, Dict
from dataclasses import dataclass
import time
import logging

from squeak_api import cfg
from squeak_api.accounting import Transaction
from squeak_api.accounting.cash_register import Invoice
from squeak_api.scalars import PrintJobId, AccountingPositionId, PaymentMethodId

@dataclass
class InvoiceManagerItem:
    invoice: Invoice
    timestamp: int

    def __init__(self, invoice: Invoice):
        self.invoice = invoice
        self.timestamp = time.monotonic_ns() / (10 ** 9)

class PrintInvoiceManager:

    invoices: Dict[PrintJobId, InvoiceManagerItem]
    TTL = 3600

    def __init__(self):
        self.invoices = {}
        self.TTL = cfg.accounting.invoice_ttl

    def _ensure_invoice_valid(self, id: PrintJobId):
        if (item := self.invoices.get(id, None)) is None:
            return
        if item.timestamp + self.TTL < time.monotonic_ns() / (10 ** 9):
            logging.warning(f"dropping timeouted invoice of print job {id}")
            self.invoices.pop(id)
        return

    def has_invoice(self, id: PrintJobId) -> Optional[Invoice]:
        self._ensure_invoice_valid(id)
        return self.invoices.get(id, None) is not None

    def remove_invoice(self, id: PrintJobId):
        self.invoices.pop(id, None)

    def create_invoice_for_job(
        self, 
        id: PrintJobId, 
        accounting_position_id: AccountingPositionId, 
        payment_method_id: PaymentMethodId
    ):
        if id in self.invoices:
            raise ValueError(f"job {id} already has an invoice!")
        self.invoices[id] = InvoiceManagerItem(
            invoice=cfg.accounting.cash_register.create_invoice(
                accounting_position_id, payment_method_id
            ),
        )

    # maybe revert_or_undo or something similar
    def revert(self, id: PrintJobId):
        self._ensure_invoice_valid(id)
        if id not in self.invoices:
            raise ValueError(f"job {id} has no invoice!")
        
        self.invoices[id].invoice.revert()

    def commit(self, id: PrintJobId):
        self._ensure_invoice_valid(id)
        if id not in self.invoices:
            raise ValueError(f"job {id} has no invoice!")
        
        self.invoices[id].invoice.commit()

    def record_transaction(self, id: PrintJobId, transaction: Transaction):
        self._ensure_invoice_valid(id)
        if id not in self.invoices:
            raise ValueError(f"job {id} has no invoice!")
        
        self.invoices[id].invoice.record_transaction(transaction)