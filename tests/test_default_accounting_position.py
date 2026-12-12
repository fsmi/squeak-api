import uuid
from decimal import Decimal
from importlib.util import find_spec

import pytest
from unittest.mock import MagicMock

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

from squeak_api import models
from sqlalchemy import insert
from squeak_api.context import get_context_for_request

from types import SimpleNamespace


from .schematest import schema
from .test_db import setup_db
from .utils.config import override_config

ACC_POS_0 = AccountingPositionId(uuid.uuid4())
ACC_POS_1 = AccountingPositionId(uuid.uuid4())
ACC_POS_2 = AccountingPositionId(uuid.uuid4())

USER = uuid.uuid4()
ADMIN = uuid.uuid4()

user = Actor(User(USER, "user", UserRoles.CLERK, "Display User"))
admin = Actor(User(ADMIN, "admin", UserRoles.CLERK, "Display Admin"))
cash_registers: list[AbstractCashRegisterProvider] = [DummyProvider({})]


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
            accounting_positions.insert(),
            [{
                "accounting_position_id": ACC_POS_1,
                "name": "tresor",
                "data": {},
            }],
        )
        con.execute(
            accounting_positions.insert(),
            [{
                "accounting_position_id": ACC_POS_2,
                "name": "account",
                "data": {},
            }],
        )
        con.execute(
            insert(models.AccountingPositionsIpMapping),
            [{
                "accounting_position_id": ACC_POS_0,
                "ip_address": "127.0.0.1/32",
            }],
        )
        con.execute(
            insert(models.AccountingPositionsIpMapping),
            [{
                "accounting_position_id": ACC_POS_1,
                "ip_address": "127.0.0.0/24",
            }],
        )
        con.execute(
            insert(models.AccountingPositionsIpMapping),
            [{
                "accounting_position_id": ACC_POS_2,
                "ip_address": "127.0.0.0/16",
            }],
        )
        con.execute(
            insert(models.AccountingPositionsIpMapping),
            [{
                "accounting_position_id": ACC_POS_0,
                "ip_address": "::1/128",
            }],
        )
        con.execute(
            insert(models.AccountingPositionsIpMapping),
            [{
                "accounting_position_id": ACC_POS_1,
                "ip_address": "::1/96",
            }],
        )
        con.execute(
            insert(models.AccountingPositionsIpMapping),
            [{
                "accounting_position_id": ACC_POS_2,
                "ip_address": "::1/64",
            }],
        )
        con.execute(
            insert(models.AccountingPositionsIpMapping),
            [{
                "accounting_position_id": ACC_POS_1,
                "ip_address": "2a00:1398:5:fc0f::/64",
            }],
        )
        con.execute(
            insert(models.AccountingPositionsIpMapping),
            [{
                "accounting_position_id": ACC_POS_0,
                "ip_address": "2a00:1398:5:fc03::/64",
            }],
        )
        con.commit()


def test_ipv4():

    query = """
        query defaultAccountingPosition {
             defaultAccountingPosition {
                id
                name
            }
        }
    """

    mock_request = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={}
    )
    mock_print_management = MagicMock()
    result = schema.execute_sync(
        query,
        context_value=get_context_for_request(mock_request, mock_print_management)
    )
    assert result.data["defaultAccountingPosition"]["id"] == str(ACC_POS_0)
    assert result.errors == None

    mock_request = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.128"),
        headers={}
    )
    result = schema.execute_sync(
        query,
        context_value=get_context_for_request(mock_request, mock_print_management)
    )
    assert result.data["defaultAccountingPosition"]["id"] == str(ACC_POS_1)
    assert result.errors == None

    mock_request = SimpleNamespace(
        client=SimpleNamespace(host="127.0.128.0"),
        headers={}
    )
    result = schema.execute_sync(
        query,
        context_value=get_context_for_request(mock_request, mock_print_management)
    )
    assert result.data["defaultAccountingPosition"]["id"] == str(ACC_POS_2)
    assert result.errors == None

    mock_request = SimpleNamespace(
        client=SimpleNamespace(host="129.0.0.0"),
        headers={}
    )
    result = schema.execute_sync(
        query,
        context_value=get_context_for_request(mock_request, mock_print_management)
    )
    assert result.data["defaultAccountingPosition"] == None
    assert result.errors == None


def test_ipv6():

    query = """
        query defaultAccountingPosition {
             defaultAccountingPosition {
                id
                name
            }
        }
    """

    mock_request = SimpleNamespace(
        client=SimpleNamespace(host="::1"),
        headers={}
    )
    mock_print_management = MagicMock()
    result = schema.execute_sync(
        query,
        context_value=get_context_for_request(mock_request, mock_print_management)
    )
    assert result.data["defaultAccountingPosition"]["id"] == str(ACC_POS_0)
    assert result.errors == None

    mock_request = SimpleNamespace(
        client=SimpleNamespace(host="::1:ffff"),
        headers={}
    )
    result = schema.execute_sync(
        query,
        context_value=get_context_for_request(mock_request, mock_print_management)
    )
    assert result.data["defaultAccountingPosition"]["id"] == str(ACC_POS_1)
    assert result.errors == None

    mock_request = SimpleNamespace(
        client=SimpleNamespace(host="::1:ffff:ffff"),
        headers={}
    )
    result = schema.execute_sync(
        query,
        context_value=get_context_for_request(mock_request, mock_print_management)
    )
    assert result.data["defaultAccountingPosition"]["id"] == str(ACC_POS_2)
    assert result.errors == None

    mock_request = SimpleNamespace(
        client=SimpleNamespace(host="1::1"),
        headers={}
    )
    result = schema.execute_sync(
        query,
        context_value=get_context_for_request(mock_request, mock_print_management)
    )
    assert result.data["defaultAccountingPosition"] == None
    assert result.errors == None

def test_real_ips():
    query = """
        query defaultAccountingPosition {
             defaultAccountingPosition {
                id
                name
            }
        }
    """

    info = [
        "2a00:1398:5:fc03:921b:eff:fecd:753",
        "2a00:1398:5:fc03:921b:eff:fefe:826c",
        "2a00:1398:5:fc03:921b:eff:fecd:717",
    ]

    mathe = [
        "2a00:1398:5:fc0f:921b:eff:fefe:826e",
        "2a00:1398:5:fc0f:921b:eff:fefe:8276",
        "2a00:1398:5:fc0f:921b:eff:fefe:82c3",
    ]

    mock_print_management = MagicMock()
    for ip in info:
        mock_request = SimpleNamespace(
            client=SimpleNamespace(host=ip),
            headers={}
        )
        result = schema.execute_sync(
            query,
            context_value=get_context_for_request(mock_request, mock_print_management)
        )
        assert result.data["defaultAccountingPosition"]["id"] == str(ACC_POS_0)
        assert result.errors == None

    for ip in mathe:
        mock_request = SimpleNamespace(
            client=SimpleNamespace(host=ip),
            headers={}
        )
        result = schema.execute_sync(
            query,
            context_value=get_context_for_request(mock_request, mock_print_management)
        )
        assert result.data["defaultAccountingPosition"]["id"] == str(ACC_POS_1)
        assert result.errors == None
