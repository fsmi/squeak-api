import logging
from typing import Any, Dict, Optional

from squeak_api.accounting import Transaction
from squeak_api.scalars import AccountingPositionId, PaymentMethodId

from . import AbstractCashRegisterProvider, Invoice

logger = logging.getLogger(__name__)


class DummyInvoice(Invoice):
    def record_transaction(self, transaction: Transaction) -> None:
        pass

    def commit(self) -> None:
        pass

    def revert(self) -> None:
        pass


class DummyProvider(AbstractCashRegisterProvider):
    def __init__(self, _: Dict[str, str]):
        logger.info("Using a dummy cash register")
        pass

    def create_invoice(
            self,
            accounting_position_id: AccountingPositionId,
            payment_method_id: PaymentMethodId,
            comment: Optional[str] = None
    ) -> Invoice:
        return DummyInvoice()

    def record_transaction(self, transactions: Any) -> None:
        pass

    def undo_transaction(self, invoice: Any) -> None:
        pass
