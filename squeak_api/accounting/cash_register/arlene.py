import logging
from typing import Any
from uuid import UUID

import httpx2
from arlene_client.api.invoices.cancel_invoice import \
    sync as arlene_cancel_invoice
from arlene_client.api.invoices.create_invoice import \
    sync as arlene_create_invoice
from arlene_client.client import AuthenticatedClient
from arlene_client.models import ErrorMessage as ArleneErrorMessage
from arlene_client.models import InvoicePositionCreate as ArleneInvoicePosition
from arlene_client.models import \
    InvoicePositionCreateWithId as ArleneInvoicePositionId
from arlene_client.models import InvoicePostRequest as ArleneInvoiceRequest
from arlene_client.models import InvoiceResponse as ArleneInvoice
from arlene_client.models import PaymentMethod as ArlenePaymentMethod
from arlene_client.models import SaleLocation as ArleneSaleLocation
from arlene_client.models import TaxRate as ArleneTax

from squeak_api.accounting import TaxRate as SqueakTax
from squeak_api.accounting import (Transaction,
                                   _accounting_position_id_to_data,
                                   _payment_method_id_to_data)
from squeak_api.error import (CashRegisterError, DataKind, ExplicitError,
                              GeneralError, UserError)
from squeak_api.scalars import AccountingPositionId, PaymentMethodId
from squeak_api.utils.general import check_value_non_empty

from . import AbstractCashRegisterProvider, Invoice

logger = logging.getLogger(__name__)


class SqueakInvoice(Invoice):
    items: list[ArleneInvoicePosition | ArleneInvoicePositionId]
    accounting_position: AccountingPositionId
    payment_method: PaymentMethodId
    comment: str | None
    client: AuthenticatedClient
    arlene_invoice: ArleneInvoice | None
    _reverted: bool

    def __init__(
        self,
        client: AuthenticatedClient,
        accounting_position: AccountingPositionId,
        payment_method: PaymentMethodId,
        comment: str | None,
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
            raise ExplicitError(f"Tried to commit invoice \
                {self.arlene_invoice.invoice_id} twice.")
        assert self.items is not None and len(self.items) != 0

        try:
            response = arlene_create_invoice(
                client=self.client, body=_squeak_invoice2arlene_invoice(self)
            )
        except httpx2.HTTPError as e:
            raise UserError(GeneralError("CASH_REGISTER_UNAVAILABLE")) from e

        if isinstance(response, ArleneErrorMessage):
            logger.error(f"Creating invoice failed. text: {response.message}")
            message = response.message_enduser or response.message
            raise UserError(CashRegisterError(message))

        elif isinstance(
            response, ArleneInvoice
        ):  # None case not happening because of raise_on_unexpected_status
            self.arlene_invoice = response
            logger.debug(
                f"Committed invoice with id '{self.arlene_invoice.invoice_id}'"
                f"Comment: {self.arlene_invoice.text}"
                if self.arlene_invoice.text
                else ""
            )

    def revert(self) -> None:
        if self.arlene_invoice is None:
            # This is an expected state so no warning
            return

        if self._reverted:
            logger.warning("Tried to revert an invoice twice", stack_info=True)
            return

        try:
            response = arlene_cancel_invoice(
                self.arlene_invoice.invoice_id, client=self.client
            )
        except httpx2.HTTPError as e:
            raise UserError(GeneralError("CASH_REGISTER_UNAVAILABLE")) from e

        if isinstance(response, ArleneErrorMessage):
            logger.error(
                "Reverting invoice with id '%s' failed. text: %s",
                self.arlene_invoice.invoice_id,
                response.message,
            )
            message = response.message_enduser or response.message
            raise UserError(CashRegisterError(message))

        self._reverted = True
        logger.info(
            f"Reverted invoice with id '{self.arlene_invoice.invoice_id}'"
        )


class ArleneProvider(AbstractCashRegisterProvider):
    """
    Plugin for arlene
    """

    client: AuthenticatedClient

    def __init__(self, config: dict[str, Any], socket: bool = False) -> None:
        logger.info("Using Arlene as cash register")
        config = config["arlene"]
        check_value_non_empty(
            config["api-token"], "arlene::api-token", "api-token"
        )

        check_value_non_empty(config["host"], "arlene::host", "host")

        httpx2_args = {}
        if socket:
            httpx2_args["transport"] = httpx2.HTTPTransport(uds=config["host"])
        self.client = AuthenticatedClient(
            base_url=config["host"] if not socket else "http://localhost",
            token=config["api-token"],
            raise_on_unexpected_status=True,
            timeout=httpx2.Timeout(None),
            httpx2_args=httpx2_args,
        )

    def create_invoice(
        self,
        accounting_position_id: AccountingPositionId,
        payment_method_id: PaymentMethodId,
        comment: str | None = None,
    ) -> SqueakInvoice:
        return SqueakInvoice(
            accounting_position=accounting_position_id,
            payment_method=payment_method_id,
            client=self.client,
            comment=comment,
        )


def _squeak_transaction2arlene_invoice_item(
    transaction: Transaction,
) -> ArleneInvoicePosition:
    return ArleneInvoicePosition(
        name=f"Squeak {transaction.transaction_type!s}",
        unit_price=str(transaction.value.value),
        tax_rate=_squeak_tax2arlene_tax(
            transaction.transaction_type.tax_rate()
        ),
    )


def _squeak_invoice2arlene_invoice(
    invoice: SqueakInvoice,
) -> ArleneInvoiceRequest:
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

    return ArleneInvoiceRequest(
        positions=invoice.items,
        payment_method=ArlenePaymentMethod(payment_method["arlene_name"]),
        location=ArleneSaleLocation(accounting_position["arlene_name"]),
        text=invoice.comment,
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
    key: str, data: dict[str, str], id: UUID, datakind: DataKind
) -> None:
    if key not in data:
        raise ValueError(
            f"Invalid configuration for {datakind.value} {id}: {key} missing"
        )
