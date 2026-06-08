"""
Provides an abstract interface for a cash register
"""

from abc import ABC, abstractmethod
from typing import Dict, Optional

from squeak_api.accounting import Transaction
from squeak_api.scalars import AccountingPositionId, PaymentMethodId


class Invoice(ABC):
    """
    Abstract invoice
    """

    @abstractmethod
    def record_transaction(self, transaction: Transaction) -> None:
        """
        Add transaction as item to this invoice.
        Transactions will not be written to
        a cash register until commit() is called.
        """
        pass

    @abstractmethod
    def commit(self) -> None:
        """
        Write recorded transactions as one invoice
        to the cash register which created this invoice.
        At least one transaction has to be recorded to this invoice.
        This function may only be called once per object.
        """
        pass

    @abstractmethod
    def revert(self) -> None:
        """
        Reverts this invoice if previously committed.
        Has no effect if this invoice has not been committed
        or if it has already been reverted.
        This method is generally only supposed to be called
        shortly after (within the same API call) commit().
        """
        pass


class AbstractCashRegisterProvider(ABC):
    """
    Provides a generic interface for cash register providers.
    """

    @abstractmethod
    def __init__(self, config: Dict[str, str]):
        pass

    @abstractmethod
    def create_invoice(
        self,
        accounting_position_id: AccountingPositionId,
        payment_method_id: PaymentMethodId,
        comment: Optional[str] = None
    ) -> Invoice:
        """
        Create an invoice which can be processed by this cash register.
        """
        pass
