import os
import uuid
from decimal import Decimal
from io import StringIO
from multiprocessing import Process
from pathlib import Path
from time import sleep
from typing import Optional, cast

import pytest
from httpx import HTTPTransport, Response

from squeak_api import database
from squeak_api.accounting import Money, TransactionType
from squeak_api.accounting.cash_register.arlene import (ArleneProvider,
                                                        SqueakInvoice)
from squeak_api.database import (accounting_position_payment_method,
                                 accounting_positions, payment_methods)
from squeak_api.error import CashRegisterError, ExplicitError, UserError
from squeak_api.scalars import AccountingPositionId, PaymentMethodId

from .test_db import setup_db

ACC_POS_0 = cast(AccountingPositionId, uuid.uuid4())
PAY_MET_0 = cast(PaymentMethodId, uuid.uuid4())

TOKEN = str(uuid.uuid4()).replace("-", "")[:]


class MockTransaction:
    def __init__(
        self,
        transaction_type: TransactionType = TransactionType.EXAM_PRINTED,
        value: int = 0,
    ):
        self.transaction_type = transaction_type
        self.value = Money(Decimal(value))


def get_arlene_provider(
    host: Optional[str] = None, token: str = TOKEN, socket=True
) -> ArleneProvider:
    arlene_core_server = pytest.importorskip("arlene_core.server")
    _ = pytest.importorskip("arlene_client")
    host = host or arlene_core_server.ARLENE_TEST_SOCKET

    return ArleneProvider(
        {
            "arlene": {
                "host": host,
                "api-token": token,
            }
        },
        socket=socket,
    )


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_arlene")
def setup_data() -> None:
    with database.connect() as con:
        con.execute(
            accounting_positions.insert(),
            [
                {
                    "accounting_position_id": ACC_POS_0,
                    "name": "cashbox",
                    "data": {"arlene_name": "FSI"},
                }
            ],
        )
        con.execute(
            payment_methods.insert(),
            [
                {
                    "payment_method_id": PAY_MET_0,
                    "name": "cash",
                    "is_default": False,
                    "data": {"arlene_name": "cash"},
                }
            ],
        )
        con.execute(
            accounting_position_payment_method.insert(),
            [
                {
                    "accounting_position_id": ACC_POS_0,
                    "payment_method_id": PAY_MET_0,
                },
            ],
        )
        con.commit()


def run_arlene():
    from arlene_core.server import ARLENE_TEST_SOCKET, run_server
    from arlene_core.settings import settings
    from psycopg2.extensions import parse_dsn

    from dbconfig import settings as set

    connection_string = set.DATABASE_URL
    params = parse_dsn(connection_string)

    settings.database = params["dbname"]
    settings.database_host = params["host"]
    settings.database_password = params["password"]
    settings.database_port = params["port"]
    settings.database_user = params["user"]
    settings.database_use_unix_socket = False

    with pytest.MonkeyPatch().context() as m:
        m.setattr("sys.stdin", StringIO())
        run_server(ARLENE_TEST_SOCKET, True)


@pytest.fixture(scope="module", autouse=True)
def start_arlene_server():
    _ = pytest.importorskip("arlene_core")
    _ = pytest.importorskip("arlene_client")

    from arlene_core.settings import settings
    from arlene_core.utils import config_callback

    config_callback(
        Path(__file__)
        .parent.joinpath("./resources/arlene_configs/config.yaml")
        .absolute()
        .as_posix()
    )

    from psycopg2.extensions import parse_dsn

    from dbconfig import settings as set

    connection_string = set.DATABASE_URL
    params = parse_dsn(connection_string)

    settings.database = params["dbname"]
    settings.database_host = params["host"]
    settings.database_password = params["password"]
    settings.database_port = params["port"]
    settings.database_user = params["user"]
    settings.database_use_unix_socket = False

    # Import has to come after config_callback
    from arlene_client.api.default.get_app_info import \
        sync_detailed as get_app_info
    from arlene_client.client import Client as ArleneClient
    from arlene_core.database import create_tables, write_token_to_db
    from arlene_core.server import ARLENE_TEST_SOCKET, run_server

    create_tables()
    write_token_to_db(
        token=TOKEN,
        permissions=[
            "invoice.read",
            "invoice.create",
            "invoice.cancel",
            "articles.read",
            "customers.read",
        ],
    )

    process = Process(target=run_arlene)
    process.start()

    client = ArleneClient(
        base_url="http://noarlene.example.com",
        httpx_args={"transport": HTTPTransport(uds=ARLENE_TEST_SOCKET)},
    )
    with client:
        while True:
            sleep(0.1)
            try:
                response = get_app_info(client=client)
                if response.status_code == 200:
                    break
            except Exception:
                pass

    yield
    process.kill()
    while process.is_alive():
        sleep(0.1)
    process.close()
    try:
        os.remove("/tmp/arlene_file_cash_register.json")
    except OSError:
        pass


def test_failed_to_connect():
    arlene = get_arlene_provider(
        host="http://noarlene.example.com", token="Dummy", socket=False
    )
    invoice = arlene.create_invoice(ACC_POS_0, PAY_MET_0)
    invoice.record_transaction(MockTransaction())
    with pytest.raises(UserError):
        invoice.commit()

    arlene = get_arlene_provider(
        host="/tmp/noarlene.socket", token="Dummy", socket=True
    )
    invoice = arlene.create_invoice(ACC_POS_0, PAY_MET_0)
    invoice.record_transaction(MockTransaction())
    with pytest.raises(UserError):
        invoice.commit()


def test_simple_invoice():
    arlene = get_arlene_provider()
    invoice = arlene.create_invoice(ACC_POS_0, PAY_MET_0)
    assert isinstance(invoice, SqueakInvoice)
    assert invoice.items is not None and len(invoice.items) == 0

    _transaction1 = MockTransaction(
        transaction_type=TransactionType.EXAM_PRINTED, value=10
    )
    invoice.record_transaction(_transaction1)
    assert invoice.items is not None and len(invoice.items) == 1

    invoice.commit()
    assert invoice.arlene_invoice is not None


def test_commit_and_revert():
    arlene = get_arlene_provider()
    invoice = arlene.create_invoice(ACC_POS_0, PAY_MET_0)
    invoice.record_transaction(MockTransaction())

    # Revert before commit should not fail
    invoice.revert()
    invoice.commit()

    with pytest.raises(ExplicitError):
        invoice.commit()

    # Double revert works
    invoice.revert()
    invoice.revert()

    with pytest.raises(ExplicitError):
        invoice.commit()
    invoice.revert()


def test_payment_failure(monkeypatch):

    class MockHttpxClient:
        def request(self, *args, **kwargs):
            return Response(
                500,
                json={"message": "FAIL", "message_enduser": "FAIL_ENDUSER"},
            )

    arlene = get_arlene_provider()
    monkeypatch.setattr(
        arlene.client,
        "_client",
        MockHttpxClient(),
    )

    invoice = arlene.create_invoice(ACC_POS_0, PAY_MET_0)
    assert isinstance(invoice, SqueakInvoice)
    assert invoice.items is not None and len(invoice.items) == 0

    _transaction1 = MockTransaction(
        transaction_type=TransactionType.EXAM_PRINTED, value=10
    )
    invoice.record_transaction(_transaction1)
    assert invoice.items is not None and len(invoice.items) == 1

    with pytest.raises(UserError) as e:
        invoice.commit()

    assert isinstance(e.value.error, CashRegisterError)
