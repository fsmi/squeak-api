import logging
from typing import Any, Dict, List, Optional
from uuid import UUID

from arlene_client.arlene_client import ArleneClient  # type: ignore[import]
from arlene_client.arlene_client import ArleneException  # type: ignore[import]
from arlene_common.model import InvoiceItem  # type: ignore[import]
from arlene_common.model import TaxRate as ArleneTax  # type: ignore[import]

from squeak_api.accounting import TaxRate as SqueakTax
from squeak_api.accounting import (Transaction,
                                   _accounting_position_id_to_data,
                                   _payment_method_id_to_data)
from squeak_api.error import DataKind, ExplicitError, GeneralError, UserError
from squeak_api.scalars import AccountingPositionId, PaymentMethodId
from squeak_api.utils.general import check_value_non_empty

from . import AbstractCashRegisterProvider, Invoice

from arlene_common.model import InvoiceCreate as ArleneInvoice  # isort: skip


logger = logging.getLogger(__name__)


class SqueakInvoice(Invoice):
    items: List[InvoiceItem]
    accounting_position: AccountingPositionId
    payment_method: PaymentMethodId
    comment: Optional[str]
    client: ArleneClient
    arlene_invoice: ArleneInvoice
    _reverted: bool

    def __init__(
        self,
        client: ArleneClient,
        accounting_position: AccountingPositionId,
        payment_method: PaymentMethodId,
        comment: Optional[str],
    ):
        logger.debug("Initializing a new invoice\n")
        self.accounting_position = accounting_position
        self.payment_method = payment_method
        self.client = client
        self.items = []
        self.arlene_invoice = None
        self._reverted = False
        self.comment = comment

    def record_transaction(self, transaction: Transaction) -> None:
        item = _squeak_transaction2arlene_invoice_item(transaction)
        if item is not None:
            self.items.append(item)
            logger.debug(
                "Add transaction to invoice:\n"
                f"Type: {transaction.transaction_type}\n"
                f"Amount: {transaction.value.value}\n"
            )

    def commit(self) -> None:
        if self.arlene_invoice is not None:
            raise ExplicitError(
                f"Tried to commit invoice \
                {self.arlene_invoice.invoice_id} twice."
            )
        assert self.items is not None and len(self.items) != 0

        try:
            self.arlene_invoice = self.client.create_invoice(
                _squeak_invoice2arlene_invoice(self)
            )
            logger.debug(
                f"Committed invoice with id '{self.arlene_invoice.invoice_id}'"
                f"Comment: {self.arlene_invoice.text}" if self.arlene_invoice.text else ""
            )

        except ArleneException as e:
            raise UserError(GeneralError("CASH_REGISTER_UNAVAILABLE")) from e

    def revert(self) -> None:
        if self.arlene_invoice is None:
            # This is an expected state so no warning
            return

        if self._reverted:
            logger.warning("Tried to revert an invoice twice", stack_info=True)
            return
        try:
            self.client.cancel_invoice(self.arlene_invoice)
            self._reverted = True
            logger.info(
                f"Reverted invoice with id '{self.arlene_invoice.invoice_id}'"
            )
        except ArleneException:
            # revert can be called from an except block for
            # clean up, so we should log as much information as
            # we have and continue with clean up
            logger.error(
                "Reverting invoice with id '%s' failed. "
                "To fix this manual intervention is necessary!\n"
                "location: %s\n"
                "timestamp: %s\n"
                "text: %s",
                self.arlene_invoice.invoice_id,
                self.arlene_invoice.location,
                self.arlene_invoice.time_bought,
                self.arlene_invoice.text,
            )


class ArleneProvider(AbstractCashRegisterProvider):
    """
    Plugin for arlene
    """

    client: ArleneClient

    def __init__(self, config: Dict[str, Any], socket: bool = False) -> None:
        logger.info("Using Arlene as cash register")
        config = config["arlene"]
        check_value_non_empty(
            config["api-token"], "arlene::api-token", "api-token"
        )

        check_value_non_empty(config["host"], "arlene::host", "host")

        self.client = ArleneClient(
            config["host"], config["api-token"], socket=socket
        )

    def create_invoice(
        self,
        accounting_position_id: AccountingPositionId,
        payment_method_id: PaymentMethodId,
        comment: Optional[str] = None
    ) -> SqueakInvoice:
        return SqueakInvoice(
            accounting_position=accounting_position_id,
            payment_method=payment_method_id,
            client=self.client,
            comment=comment
        )


def _squeak_transaction2arlene_invoice_item(
    transaction: Transaction,
) -> InvoiceItem:
    return InvoiceItem(
        name=f"Squeak {str(transaction.transaction_type)}",
        unit_price=transaction.value.value,
        tax_rate=_squeak_tax2arlene_tax(
            transaction.transaction_type.tax_rate()
        ),
    )


def _squeak_invoice2arlene_invoice(invoice: SqueakInvoice) -> ArleneInvoice:
    assert isinstance(invoice, SqueakInvoice) and invoice.items is not None

    payment_method = _payment_method_id_to_data(invoice.payment_method)
    accounting_position = _accounting_position_id_to_data(
        invoice.accounting_position
    )

    _key_in_data(
        "arlene_name",
        payment_method,
        invoice.payment_method,
        DataKind.PAYMENT_METHOD,
    )
    _key_in_data(
        "arlene_name",
        accounting_position,
        invoice.accounting_position,
        DataKind.ACCOUNTING_POSITION,
    )

    return ArleneInvoice(
        items=invoice.items,
        payment_method=payment_method["arlene_name"],
        location=accounting_position["arlene_name"],
        text=invoice.comment
    )


def _squeak_tax2arlene_tax(tax: SqueakTax) -> ArleneTax:
    match tax:
        case SqueakTax.NONE:
            return ArleneTax.NONE
        case SqueakTax.REDUCED:
            return ArleneTax.REDUCED
        case SqueakTax.FULL:
            return ArleneTax.FULL
        case _:
            raise NotImplementedError()


def _key_in_data(
    key: str, data: Dict[str, str], id: UUID, datakind: DataKind
) -> None:
    if key not in data:
        raise ValueError(
            f"Invalid configuration for {datakind.value} {id}: {key} missing"
        )
