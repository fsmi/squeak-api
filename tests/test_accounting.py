import uuid
from decimal import Decimal

import pytest

from squeak_api import database
from squeak_api.accounting import (TransactionType, record_transaction,
                                   undo_transaction)
from squeak_api.database import accounting_positions, transactions
from squeak_api.error import UserError
from squeak_api.scalars import Money
from tests.utils.config import override_config

from .test_db import setup_db

ACC_POS_0 = uuid.uuid4()


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_query")
def setup_data():
    with database.connect() as con:
        con.execute(
            accounting_positions.insert(),
            [{"accounting_position_id": ACC_POS_0, "name": "cashbox"}],
        )
        con.commit()


def test_record_transaction():
    with override_config(
        {
            "accounting.reduced_tax": Decimal("0.1"),
            "accounting.full_tax": Decimal("0.2"),
        }
    ), database.connect() as con:
        result = record_transaction(
            con,
            Money(Decimal(1)),
            TransactionType.EXAM_PRINTED,
            ACC_POS_0,
            "user",
        )
        assert (
            result.value == Money(Decimal(1))
            and result.transaction_type == TransactionType.EXAM_PRINTED
        )
        row = con.execute(transactions.select()).one()
        assert (
            row.value == Money(Decimal(1)).to_db()
            and row.taxes == 100
            and row.accounting_position_id == ACC_POS_0
            and row.user_identifier is None
            and row.username == "user"
        )

        result = record_transaction(
            con,
            Money(Decimal(-1)),
            TransactionType.DONATION,
            ACC_POS_0,
            "user",
            "test",
            [],
        )
        assert (
            result.value == Money(Decimal(-1))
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
            and row.user_identifier == "test"
        )

        with pytest.raises(ValueError):
            record_transaction(
                con,
                Money(Decimal(1)),
                TransactionType.EXAM_PRINTED,
                ACC_POS_0,
                None,
            )


def test_transaction_signs():
    with database.connect() as con:
        record_transaction(
            con,
            Money(Decimal(1)),
            TransactionType.EXAM_PRINTED,
            ACC_POS_0,
            "user",
        )
        with pytest.raises(ValueError):
            record_transaction(
                con,
                Money(Decimal(-1)),
                TransactionType.EXAM_PRINTED,
                ACC_POS_0,
                "user",
            )
        record_transaction(
            con,
            Money(Decimal(1)),
            TransactionType.DEPOSIT_TAKEN,
            ACC_POS_0,
            "user",
        )
        with pytest.raises(ValueError):
            record_transaction(
                con,
                Money(Decimal(-1)),
                TransactionType.DEPOSIT_TAKEN,
                ACC_POS_0,
                "user",
            )
        with pytest.raises(ValueError):
            record_transaction(
                con,
                Money(Decimal(1)),
                TransactionType.DEPOSIT_RETURNED,
                ACC_POS_0,
                "user",
            )
        record_transaction(
            con,
            Money(Decimal(-1)),
            TransactionType.DEPOSIT_RETURNED,
            ACC_POS_0,
            "user",
        )
        with pytest.raises(ValueError):
            record_transaction(
                con,
                Money(Decimal(1)),
                TransactionType.REWARD,
                ACC_POS_0,
                "user",
            )
        record_transaction(
            con,
            Money(Decimal(-1)),
            TransactionType.REWARD,
            ACC_POS_0,
            "user",
        )
        record_transaction(
            con,
            Money(Decimal(1)),
            TransactionType.ACCOUNTING_CORRECTION,
            ACC_POS_0,
            "user",
        )
        record_transaction(
            con,
            Money(Decimal(-1)),
            TransactionType.ACCOUNTING_CORRECTION,
            ACC_POS_0,
            "user",
        )
        record_transaction(
            con,
            Money(Decimal(1)),
            TransactionType.DONATION,
            ACC_POS_0,
            "user",
        )
        record_transaction(
            con,
            Money(Decimal(-1)),
            TransactionType.DONATION,
            ACC_POS_0,
            "user",
        )


def test_undo_basic():
    with database.connect() as con:
        transaction = record_transaction(
            con,
            Money(Decimal(1)),
            TransactionType.EXAM_PRINTED,
            ACC_POS_0,
            "user",
            "xyz"
        )
        result = undo_transaction(con, transaction.id, "admin")
        assert (
            result.value == Money(Decimal(-1))
            and result.transaction_type
            == TransactionType.EXAM_PRINTED
            and result.associated_tag == "xyz"
        )
        transaction = record_transaction(
            con,
            Money(Decimal(-1)),
            TransactionType.ACCOUNTING_CORRECTION,
            ACC_POS_0,
            "user",
        )
        result = undo_transaction(con, transaction.id, "admin")
        assert (
            result.value == Money(Decimal(1))
            and result.transaction_type
            == TransactionType.ACCOUNTING_CORRECTION
        )
        transaction = record_transaction(
            con,
            Money(Decimal(1)),
            TransactionType.DEPOSIT_TAKEN,
            ACC_POS_0,
            "user",
        )
        result = undo_transaction(con, transaction.id, "admin")
        assert (
            result.value == Money(Decimal(-1))
            and result.transaction_type
            == TransactionType.DEPOSIT_TAKEN
        )
        transaction = record_transaction(
            con,
            Money(Decimal(-1)),
            TransactionType.DEPOSIT_RETURNED,
            ACC_POS_0,
            "user",
        )
        result = undo_transaction(con, transaction.id, "admin")
        assert (
            result.value == Money(Decimal(1))
            and result.transaction_type
            == TransactionType.DEPOSIT_RETURNED
        )
        transaction = record_transaction(
            con,
            Money(Decimal(1)),
            TransactionType.DONATION,
            ACC_POS_0,
            "user",
        )
        result = undo_transaction(con, transaction.id, "admin")
        assert (
            result.value == Money(Decimal(-1))
            and result.transaction_type
            == TransactionType.DONATION
        )
        with pytest.raises(ValueError) as e:
            undo_transaction(con, result.id, None)
        with pytest.raises(UserError) as e:
            undo_transaction(con, uuid.uuid4(), "admin")
        assert e.value.error.error_code == "UNDO_TRANSACTION_FAILED"
