import uuid
from decimal import Decimal
from importlib.util import find_spec

import pytest

from squeak_api import database
from squeak_api.accounting import TransactionType
from squeak_api.accounting.cash_register import AbstractCashRegisterProvider
from squeak_api.accounting.cash_register.dummy import DummyProvider
from squeak_api.accounting.operations import (record_transaction,
                                              undo_transaction)
from squeak_api.auth import Actor, User, UserRoles
from squeak_api.database import (accounting_position_payment_method,
                                 accounting_positions, payment_methods,
                                 printer_accounting_position, printers,
                                 transactions, users)
from squeak_api.error import UserError
from squeak_api.scalars import (AccountingPositionId, Money, PaymentMethodId,
                                TransactionId)

from .schematest import schema
from .test_db import setup_db
from .utils.config import override_config

ACC_POS_0 = AccountingPositionId(uuid.uuid4())
PAY_MET_0 = PaymentMethodId(uuid.uuid4())
PRINTER_0 = uuid.uuid4()
PRINTER_1 = uuid.uuid4()

USER = uuid.uuid4()
ADMIN = uuid.uuid4()

user = Actor(User(USER, "user", UserRoles.CLERK, "Display User"))
admin = Actor(User(ADMIN, "admin", UserRoles.CLERK,"Display Admin"))
cash_registers: list[AbstractCashRegisterProvider] = [DummyProvider({})]

if find_spec("arlene_core"):
    pass
    from .test_arlene import start_arlene_server  # noqa: F401
    from .test_arlene import get_arlene_provider

    cash_registers.append(get_arlene_provider())


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_query")
def setup_data():
    with database.connect() as con:
        con.execute(
            accounting_positions.insert(),
            [{
                "accounting_position_id": ACC_POS_0,
                "name": "cashbox",
                "data": {},
            }],
        )
        con.execute(
            payment_methods.insert(),
            [{
                "payment_method_id": PAY_MET_0,
                "name": "cash",
                "is_default": False,
                "data": {}
            }],
        )
        con.execute(
            accounting_position_payment_method.insert(),
            [{
                "accounting_position_id": ACC_POS_0,
                "payment_method_id": PAY_MET_0,
            }],
        )
        con.execute(
            printers.insert(),
            [
                {"printer_id": PRINTER_0, "display_name": "p0", "data": {}},
                {"printer_id": PRINTER_1, "display_name": "p1", "data": {}},
            ],
        )
        con.execute(
            printer_accounting_position.insert(),
            [
                {"printer_id": PRINTER_0, "accounting_position_id": ACC_POS_0},
                {"printer_id": PRINTER_1, "accounting_position_id": ACC_POS_0},
            ],
        )
        con.execute(
            users.insert(),
            [
                {"id": USER, "identifier": "user", "role": "clerk", "display_name": "Display User"},
                {"id": ADMIN, "identifier": "admin", "role": "clerk", "display_name": "Display Admin"},
            ],
        )
        con.commit()


@pytest.mark.parametrize("cash_register", cash_registers)
def test_record_transaction(cash_register):
    invoice = cash_register.create_invoice(None, None)
    with override_config(
        {
            "accounting.reduced_tax": Decimal("0.1"),
            "accounting.full_tax": Decimal("0.2"),
        }
    ), database.connect() as con:
        result = record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.EXAM_PRINTED,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )
        assert (
            result.value == Money(Decimal(1))
            and result.taxes == 100
            and result.net_value == Money(Decimal("0.91"))
            and result.transaction_type == TransactionType.EXAM_PRINTED
            and result.is_undone is False
        )
        row = con.execute(transactions.select()).one()
        assert (
            row.value == Money(Decimal(1)).to_db()
            and row.taxes == 100
            and row.accounting_position_id == ACC_POS_0
            and row.payment_method_id == PAY_MET_0
            and row.user_identifier is None
            and row.username == "user"
        )

        result = record_transaction(
            con,
            invoice,
            Money(Decimal(-1)),
            TransactionType.DONATION,
            ACC_POS_0,
            PAY_MET_0,
            user,
            "test",
            [],
        )
        assert (
            result.value == Money(Decimal(-1))
            and result.net_value == Money(Decimal(-1))
            and result.transaction_type == TransactionType.DONATION
            and result.lectures == []
        )
        row = con.execute(
            transactions.select().where(
                transactions.c.transaction_type == "donation"
            )
        ).one()
        assert (
            row.value == Money(Decimal(-1)).to_db()
            and row.taxes == 0
            and row.accounting_position_id == ACC_POS_0
            and row.payment_method_id == PAY_MET_0
            and row.user_identifier == "test"
            and row.undone is False
        )

        result = record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.EXAM_PRINTED,
            ACC_POS_0,
            PAY_MET_0,
            Actor(None),
        )
        assert (
            result.value == Money(Decimal(1))
            and result.transaction_type == TransactionType.EXAM_PRINTED
        )


@pytest.mark.parametrize("cash_register", cash_registers)
def test_transaction_signs(cash_register):
    invoice = cash_register.create_invoice(None, None)
    with database.connect() as con:
        record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.EXAM_PRINTED,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )
        with pytest.raises(ValueError):
            record_transaction(
                con,
                invoice,
                Money(Decimal(-1)),
                TransactionType.EXAM_PRINTED,
                ACC_POS_0,
                PAY_MET_0,
                user,
            )
        record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.DEPOSIT_TAKEN,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )
        with pytest.raises(ValueError):
            record_transaction(
                con,
                invoice,
                Money(Decimal(-1)),
                TransactionType.DEPOSIT_TAKEN,
                ACC_POS_0,
                PAY_MET_0,
                user,
            )
        with pytest.raises(ValueError):
            record_transaction(
                con,
                invoice,
                Money(Decimal(1)),
                TransactionType.DEPOSIT_RETURNED,
                ACC_POS_0,
                PAY_MET_0,
                user,
            )
        record_transaction(
            con,
            invoice,
            Money(Decimal(-1)),
            TransactionType.DEPOSIT_RETURNED,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )
        with pytest.raises(ValueError):
            record_transaction(
                con,
                invoice,
                Money(Decimal(1)),
                TransactionType.REWARD,
                ACC_POS_0,
                PAY_MET_0,
                user,
            )
        record_transaction(
            con,
            invoice,
            Money(Decimal(-1)),
            TransactionType.REWARD,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )
        record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.ACCOUNTING_CORRECTION,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )
        record_transaction(
            con,
            invoice,
            Money(Decimal(-1)),
            TransactionType.ACCOUNTING_CORRECTION,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )
        record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.DONATION,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )
        record_transaction(
            con,
            invoice,
            Money(Decimal(-1)),
            TransactionType.DONATION,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )


@pytest.mark.parametrize("cash_register", cash_registers)
def test_undo_basic(cash_register):
    invoice = cash_register.create_invoice(None, None)
    with database.connect() as con:
        transaction = record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.EXAM_PRINTED,
            ACC_POS_0,
            PAY_MET_0,
            user,
            "xyz",
        )
        result = undo_transaction(con, invoice, transaction.id, admin)
        assert (
            result.value == Money(Decimal(-1))
            and result.transaction_type == TransactionType.EXAM_PRINTED
            and result.associated_tag == "xyz"
            and result.is_undone is False
        )
        row = con.execute(
            transactions.select().where(transactions.c.value > 0)
        ).one()
        assert (
            row.value == Money(Decimal(1)).to_db()
            and row.transaction_type == "exam_printed"
            and row.undone is True
        )
        transaction = record_transaction(
            con,
            invoice,
            Money(Decimal(-1)),
            TransactionType.ACCOUNTING_CORRECTION,
            ACC_POS_0,
            PAY_MET_0,
            user,
            comment="Correction",
        )
        result = undo_transaction(con, invoice, transaction.id, admin)
        assert (
            result.value == Money(Decimal(1))
            and result.transaction_type
            == TransactionType.ACCOUNTING_CORRECTION
            and result.comment == "Correction"
        )
        transaction = record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.DEPOSIT_TAKEN,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )
        result = undo_transaction(con, invoice, transaction.id, admin)
        assert (
            result.value == Money(Decimal(-1))
            and result.transaction_type
            == TransactionType.DEPOSIT_TAKEN
        )
        transaction = record_transaction(
            con,
            invoice,
            Money(Decimal(-1)),
            TransactionType.DEPOSIT_RETURNED,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )
        result = undo_transaction(con, invoice, transaction.id, admin)
        assert (
            result.value == Money(Decimal(1))
            and result.transaction_type
            == TransactionType.DEPOSIT_RETURNED
        )
        transaction = record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.DONATION,
            ACC_POS_0,
            PAY_MET_0,
            user,
        )
        result = undo_transaction(con, invoice, transaction.id, admin)
        assert (
            result.value == Money(Decimal(-1))
            and result.transaction_type == TransactionType.DONATION
        )
        result = undo_transaction(con, invoice, result.id, Actor(None))
        assert (
            result.value == Money(Decimal(1))
            and result.transaction_type == TransactionType.DONATION
        )
        with pytest.raises(UserError) as e:
            undo_transaction(con, invoice, TransactionId(uuid.uuid4()), admin)
        assert e.value.error.error_code == "UNDO_TRANSACTION_FAILED"


def test_printer_list():
    result = schema.execute_sync(
        """
        {
            config {
                printers {
                    id
                    name
                    accountingPositions {
                        id
                        name
                    }
                }
            }
        }
        """
    ).data["config"]["printers"]

    p0 = {
        "id": str(PRINTER_0),
        "name": "p0",
        "accountingPositions": [{
            "id": str(ACC_POS_0),
            "name": "cashbox",
        }],
    }
    p1 = {
        "id": str(PRINTER_1),
        "name": "p1",
        "accountingPositions": [{
            "id": str(ACC_POS_0),
            "name": "cashbox",
        }],
    }
    assert result == [p0, p1] or result == [p1, p0]
