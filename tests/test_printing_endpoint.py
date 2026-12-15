import os
import shutil
import uuid
from contextlib import contextmanager
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import pytest
from sqlalchemy import select, update
from sqlalchemy.engine.base import Connection  # type: ignore[import]

from squeak_api import cfg, database
from squeak_api.auth import User, UserRoles
from squeak_api.database import (accounting_position_payment_method,
                                 accounting_positions, deposit_lecture,
                                 deposits, document_examiner, document_lecture,
                                 documents, examiners, faculties, lectures,
                                 payment_methods, printer_accounting_position,
                                 printers, transactions, uploads, users)
from squeak_api.error import DataKind
from squeak_api.frontpage import FrontpageGenerator
from squeak_api.permission import Permission
from squeak_api.printing.simple import DoNothingPrinter
from squeak_api.rewards.no_rewards import NoRewards
from squeak_api.scalars import (AccountingPositionId, DepositId, DocumentId,
                                LectureId, Money, PaymentMethodId, PrinterId,
                                UploadId, PreparedUndoTransactionId, PrintJobId)
from tests.utils.config import override_config
from tests.utils.general import tempdir
from tests.utils.print_management import MockPrintManagementClient

from .schematest import schema
from .test_db import (create_deposit, create_document, create_examiner,
                      create_lecture, create_upload, setup_db)
from .utils.auth import context_with_permissions

MINIMAL_PDF = os.path.abspath(f"{__package__}/resources/minimal.pdf")

PRINTER_0 = uuid.uuid4()
PRINTER_1 = uuid.uuid4()
ACCOUNTING_POSITION = uuid.uuid4()
PAYMENT_METHOD = uuid.uuid4()
PAYMENT_METHOD_2 = uuid.uuid4()
PAYMENT_METHOD_3 = uuid.uuid4()
DOCUMENT_0 = uuid.uuid4()
DOCUMENT_1 = uuid.uuid4()
DOCUMENT_2 = uuid.uuid4()
DOCUMENT_3 = uuid.uuid4()
FACULTY_0 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
FACULTY = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()
DEPOSIT_1 = uuid.uuid4()
UPLOAD_0 = uuid.uuid4()

_all_permissions = [p for p in Permission.__members__.values()]

long_string = "".join(["x" for x in range(0, 1000)])

@pytest.fixture
async def print_management():
    async with MockPrintManagementClient() as print_management:
        yield print_management

def _context(print_management):
    return context_with_permissions(_all_permissions, User(uuid.uuid4(), "user", UserRoles.CLERK, "Name"), print_management)


def _restrict(
    input: List[Optional[Dict[str, Any]]], keys: List[str]
) -> List[Optional[Dict[str, Any]]]:
    """
    Returns new dicts containing only entries with one of the specified keys.
    """

    def mapping(dict):
        if dict is not None:
            return {k: dict[k] for k in keys}
        return None

    return list(map(mapping, input))


def _lecture_set(lecture_list):
    return {dict["id"] for dict in lecture_list["lectures"]}


def _check_transactions(
    con: Connection, sum: Money, *, n_prints=0, n_deposits=0, n_donations=0
):
    stmt = select(
        transactions.c.value,
        transactions.c.transaction_type,
    ).select_from(transactions)

    for (val, t_type) in con.execute(stmt):
        sum -= Money.from_db(val)
        if t_type == "exam_printed":
            n_prints -= 1
        elif t_type == "deposit_taken":
            n_deposits -= 1
        elif t_type == "donation":
            n_donations -= 1
        else:
            pass
    assert (
        sum.value == 0 and n_prints == 0
        and n_deposits == 0 and n_donations == 0
    )


# use function scope to avoid interference of database values
@pytest.fixture(scope="function", autouse=True)
@setup_db(dbname="test_printing_endpoint")
def setup_data():
    with database.connect() as con:
        con.execute(
            printers.insert(),
            [
                {"printer_id": PRINTER_0, "display_name": "main", "data": {}},
                {"printer_id": PRINTER_1, "display_name": "none", "data": {}},
            ],
        )
        con.execute(
            accounting_positions.insert(),
            [{
                "accounting_position_id": ACCOUNTING_POSITION,
                "name": "POS",
                "data": {},
            }],
        )
        con.execute(
            payment_methods.insert(),
            [{
                "payment_method_id": PAYMENT_METHOD,
                "name": "PAY",
                "is_default": True,
                "can_payout": False,
                "data": {},
            }, {
                "payment_method_id": PAYMENT_METHOD_2,
                "name": "CARD",
                "is_default": False,
                "can_payout": False,
                "data": {},
            }, {
                "payment_method_id": PAYMENT_METHOD_3,
                "name": "FALLBACK PAYOUT",
                "is_default": False,
                "can_payout": True,
                "data": {},
            }],
        )
        con.execute(
            accounting_position_payment_method.insert(),
            [{
                "accounting_position_id": ACCOUNTING_POSITION,
                "payment_method_id": PAYMENT_METHOD,
            }, {
                "accounting_position_id": ACCOUNTING_POSITION,
                "payment_method_id": PAYMENT_METHOD_2,
            }, {
                "accounting_position_id": ACCOUNTING_POSITION,
                "payment_method_id": PAYMENT_METHOD_3,
            }],
        )
        con.execute(
            printer_accounting_position.insert(),
            [{
                "printer_id": PRINTER_0,
                "accounting_position_id": ACCOUNTING_POSITION,
            }],
        )
        con.execute(
            faculties.insert(),
            [
                {"faculty_id": FACULTY_0, "name": "Faculty"},
            ],
        )
        con.execute(
            lectures.insert(),
            [
                create_lecture(LECTURE_0, "GBI", FACULTY_0),
                create_lecture(LECTURE_1, "LA", FACULTY_0),
            ],
        )
        con.execute(
            examiners.insert(),
            [
                create_examiner(EXAMINER_0, "Prof. X"),
                create_examiner(EXAMINER_1, "Dr. Y"),
            ],
        )
        con.execute(
            documents.insert(),
            [
                create_document(DOCUMENT_0, num_pages=1),
                create_document(DOCUMENT_1, num_pages=2),
                create_document(DOCUMENT_2, num_pages=3),
                create_document(
                    DOCUMENT_3, file_exists=False, published_on=None
                ),
            ],
        )
        con.execute(
            users.insert(),
            [{"identifier": "user", "role": "clerk", "display_name": "Name"}]
        )
        con.execute(
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_2, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_3, "lecture_id": LECTURE_1},
            ],
        )
        con.execute(
            document_examiner.insert(),
            [
                {"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_1, "examiner_id": EXAMINER_1},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_3, "examiner_id": EXAMINER_1},
            ],
        )
        con.execute(
            deposits.insert(),
            [
                create_deposit(
                    DEPOSIT_0, None, "a", value=Money(Decimal(1)).to_db()
                ),
                create_deposit(
                    DEPOSIT_1, None, "b", value=Money(Decimal(2)).to_db()
                ),
            ],
        )
        con.execute(
            deposit_lecture.insert(),
            [
                {"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_0},
                {"deposit_id": DEPOSIT_1, "lecture_id": LECTURE_0},
            ],
        )
        con.execute(
            uploads.insert(),
            [create_upload(UPLOAD_0, DOCUMENT_0, DEPOSIT_0)],
        )
        con.commit()


@contextmanager
def setup_tmpdir(ids = [DOCUMENT_0, DOCUMENT_1, DOCUMENT_2]):
    with tempdir() as tmpdir:
        with open(MINIMAL_PDF, "rb") as file:
            content = file.read()
            for id in ids:
                cfg.files.file_handler.set_file(id, content)
        yield tmpdir


class RewardTestPolicy(NoRewards):
    def reward_available(self, connection, upload_ids):
        return True

    def reward_value(self, upload_id):
        return Money(Decimal(2))


async def undo_query(transaction_id, print_management: Optional[MockPrintManagementClient] = None, payment_method_id: Optional[PaymentMethodId] = None):
    payment_method_str = "" if payment_method_id is None else f"""paymentMethodId: "{payment_method_id}" """
    query = f"""
        mutation {{
            undoTransaction(transactionId: "{transaction_id}", force: true, {payment_method_str}) {{
                ... on Transaction {{
                    id
                    value
                    transactionType
                    timestamp
                    associatedTag
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    print(query)
    print_management = print_management or MockPrintManagementClient()
    result = await schema.execute(query, context_value=_context(print_management))
    if print_management is None:
        print_management._shutdown()
    return result

async def print_query(
    documents: List[DocumentId],
    deposits: List[List[LectureId]],
    total_price: Money,
    tag="abc",
    printer_id: PrinterId = PRINTER_0,
    accounting_position_id: AccountingPositionId = ACCOUNTING_POSITION,
    paymend_method_id: PaymentMethodId = PAYMENT_METHOD,
    donation: Money = Money(Decimal(0)),
    returned_deposits: List[Tuple[DepositId, UploadId]] = [],
    rewards: List[UploadId] = [],
    print_frontpage: bool = True,
    print_management: Optional[MockPrintManagementClient] = None
):
    document_str = ", ".join(f'"{doc}"' for doc in documents)
    deposit_str = ", ".join(
        f"""[{
            ", ".join(f'"{lec}"' for lec in lectures)
        }]""" for lectures in deposits
    )
    returned_deposit_str = ",".join(
        f'{{depositId: "{deposit_id}", uploadId: "{upload_id}"}}'
        for deposit_id, upload_id in returned_deposits
    )
    rewards_str = ",".join(f'"{upload_id}"' for upload_id in rewards)
    query = f"""
        mutation {{
            printDocuments(
                documentIds: [{document_str}],
                deposits: [{deposit_str}],
                tag: "{tag}",
                totalPrice: "{total_price.serialize()}",
                printerId: "{printer_id}",
                accountingPositionId: "{accounting_position_id}",
                paymentMethodId: "{paymend_method_id}",
                donation: "{donation.serialize()}",
                returnedDeposits: [{returned_deposit_str}],
                rewards: [{rewards_str}],
                printFrontpage: {str(print_frontpage).lower()},
            ) {{
                ... on TransactionList {{
                    transactions {{
                        id
                        value
                        transactionType
                        associatedTag
                        lectures {{
                            id
                        }}
                    }}
                }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
                ... on PriceError {{
                    errorCode
                    correctPrice
                }}
                ...on TransactionAbortedError {{
                    errorCode
                    msg
                    printJobId
                    paymentMethodId
                    reason {{
                        errorCode
                        msg
                    }}
                    errorMessage
                    undoPaymentMethodId
                    undoTransactions {{
                        id
                    }}
                    abortedTransactions {{
                        id
                        isUndone
                    }}
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    print_management = print_management or MockPrintManagementClient()
    result = await schema.execute(query, context_value=_context(print_management))
    if print_management is None:
        print_management._shutdown()
    return result

async def finalize_prepared_undo_transactions(
    transaction_ids: List[PreparedUndoTransactionId],
    payment_method_id: Optional[PaymentMethodId] = None,
    print_job_id: Optional[PrintJobId] = None,
    print_management: Optional[MockPrintManagementClient] = None
):
    transaction_str = ", ".join(f'"{id}"' for id in transaction_ids)
    payment_method_str = f"""paymentMethodId: "{payment_method_id}",""" if payment_method_id is not None else ""
    print_job_str = f"""printJobId: "{print_job_id}",""" if print_job_id is not None else ""
    query = f"""
        mutation {{
            finalizePreparedUndoTransactions(
                transactionIds: [{transaction_str}],
                {payment_method_str}
                {print_job_str}
            ) {{
                ... on FinalizePrintJobTransactions {{
                    invoiceReverted
                    transactions {{
                        id
                        value
                        netValue
                        taxes
                        associatedTag
                        comment
                        transactionType
                        timestamp
                        isUndone
                        username
                        lectures {{
                            id
                            displayName
                            validated
                            comment
                            aliases
                            faculty {{
                                id
                                displayName
                            }}
                            availableRewards {{
                                documentType
                                language
                            }}
                        }}
                        isStorno
                        serialId
                        user {{
                            identifier
                            displayName
                        }}
                        accountingPosition {{
                            id
                            name
                            billingPoints {{
                                id
                                timestamp
                            }}
                        }}
                    }}
                }}
                ... on InvalidIdError {{
                    errorCode
                    msg
                    dataKind
                    invalidId
                }}
                ... on GeneralError {{
                    errorCode
                    msg
                }}
                ... on PaymentMethodNegativePriceError {{
                    errorCode
                    msg
                }}
            }}
        }}
    """
    print(query)
    print_management = print_management or MockPrintManagementClient()
    result = await schema.execute(query, context_value=_context(print_management))
    print(result)
    if print_management is None:
        print_management._shutdown()
    return result

class FrontpageGeneratorMock(FrontpageGenerator):
    def __init__(self):
        self.was_used = False
        self.used_billing = False

    def create_frontpage(self, tag, output_path, billing=None) -> None:
        shutil.copyfile(MINIMAL_PDF, output_path)
        self.was_used = True
        self.used_billing = billing is not None


@pytest.mark.asyncio
async def test_printing_basic():
    printer = DoNothingPrinter({})
    fp_test = FrontpageGeneratorMock()

    with override_config({
        "pricing.price.per_page": Money(Decimal("0.1")),
        "pricing.price.per_oral_exam_deposit": Money(Decimal(5)),
        "printing.print_frontpage": True,
        "printing.reverse_frontpage_orientation": True,
        "printing.print_billing": True,
        "printing.frontpage_generator": fp_test,
        "printing.printer_connection": printer,
        "rewards.reward_policy": RewardTestPolicy(None),
    }), setup_tmpdir(), database.connect() as con:
        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False
        )
        result = response.data["printDocuments"]["transactions"]
        assert _restrict(result, ["value", "transactionType"]) == [{
            "value": Money(Decimal("0.1")).serialize(),
            "transactionType": "EXAM_PRINTED",
        }]
        assert _lecture_set(result[0]) == {str(LECTURE_0)}
        assert not fp_test.was_used
        _check_transactions(con, Money(Decimal("0.1")), n_prints=1)

        response = await print_query(
            [DOCUMENT_1, DOCUMENT_2],
            [[LECTURE_0]],
            Money(Decimal("6")),
            donation=Money(Decimal("0.5")),
            print_frontpage=True,
        )
        result = response.data["printDocuments"]["transactions"]
        assert _restrict(result, ["value", "transactionType"]) == [{
            "value": Money(Decimal("0.5")).serialize(),
            "transactionType": "EXAM_PRINTED",
        }, {
            "value": Money(Decimal("5")).serialize(),
            "transactionType": "DEPOSIT_TAKEN",
        }, {
            "value": Money(Decimal("0.5")).serialize(),
            "transactionType": "DONATION",
        }]
        assert _lecture_set(result[0]) == {str(LECTURE_0), str(LECTURE_1)}
        assert fp_test.was_used
        fp_test.was_used = False
        assert fp_test.used_billing
        _check_transactions(
            con, Money(Decimal("6.1")), n_prints=2, n_deposits=1, n_donations=1
        )

        response = await print_query(
            [DOCUMENT_0],
            [[LECTURE_1]],
            Money(Decimal("2.5")),
            donation=Money(Decimal("0.4")),
            returned_deposits=[(DEPOSIT_0, UPLOAD_0)],
            rewards=[UPLOAD_0],
        )
        result = response.data["printDocuments"]["transactions"]
        assert _restrict(result, ["value", "transactionType"]) == [{
            "value": Money(Decimal("0.1")).serialize(),
            "transactionType": "EXAM_PRINTED",
        }, {
            "value": Money(Decimal("5")).serialize(),
            "transactionType": "DEPOSIT_TAKEN",
        }, {
            "value": Money(Decimal("-1")).serialize(),
            "transactionType": "DEPOSIT_RETURNED",
        }, {
            "value": Money(Decimal("-2")).serialize(),
            "transactionType": "REWARD",
        }, {
            "value": Money(Decimal("0.4")).serialize(),
            "transactionType": "DONATION",
        }]
        fp_test.was_used = False
        fp_test.used_billing = False
        _check_transactions(
            con, Money(Decimal("8.6")), n_prints=3, n_deposits=2, n_donations=2
        )

        with override_config({
            "printing.print_billing": False,
            "printing.reverse_frontpage_orientation": False,
        }):
            response = await print_query(
                [DOCUMENT_2],
                [[LECTURE_0], [LECTURE_0, LECTURE_1]],
                Money(Decimal("10.4")),
                donation=Money(Decimal("0.1")),
                print_frontpage=True,
            )
            result = response.data["printDocuments"]["transactions"]
            assert _restrict(result, ["value", "transactionType"]) == [{
                "value": Money(Decimal("0.3")).serialize(),
                "transactionType": "EXAM_PRINTED",
            }, {
                "value": Money(Decimal("5")).serialize(),
                "transactionType": "DEPOSIT_TAKEN",
            }, {
                "value": Money(Decimal("5")).serialize(),
                "transactionType": "DEPOSIT_TAKEN",
            }, {
                "value": Money(Decimal("0.1")).serialize(),
                "transactionType": "DONATION",
            }]
            assert fp_test.was_used
            fp_test.was_used = False
            assert not fp_test.used_billing
            _check_transactions(
                con,
                Money(Decimal("19")),
                n_prints=4,
                n_deposits=4,
                n_donations=3,
            )

        with override_config({
            "printing.print_frontpage": False,
        }):
            response = await print_query(
                [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=True
            )
            result = response.data["printDocuments"]["transactions"]
            assert _restrict(result, ["value", "transactionType"]) == [{
                "value": Money(Decimal("0.1")).serialize(),
                "transactionType": "EXAM_PRINTED",
            }]
            assert not fp_test.was_used
            _check_transactions(
                con,
                Money(Decimal("19.1")),
                n_prints=5,
                n_deposits=4,
                n_donations=3,
            )


@pytest.mark.asyncio
async def test_printing_errors():
    printer = DoNothingPrinter({})
    fp_test = FrontpageGeneratorMock()

    with override_config({
        "pricing.price.per_page": Money(Decimal("0.1")),
        "pricing.price.per_oral_exam_deposit": Money(Decimal(5)),
        "printing.print_frontpage": True,
        "printing.print_billing": True,
        "printing.frontpage_generator": fp_test,
        "printing.printer_connection": printer,
    }), setup_tmpdir(), database.connect() as con:
        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), tag=""
        )
        error = response.data["printDocuments"]
        assert error["errorCode"] == "EMPTY_TAG"
        _check_transactions(con, Money(Decimal(0)))

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), tag=long_string
        )
        error = response.data["printDocuments"]
        assert error["errorCode"] == "STRING_TOO_LARGE"
        _check_transactions(con, Money(Decimal(0)))

        response = await print_query(
            [DOCUMENT_0],
            [],
            Money(Decimal("0")),
            donation=Money(Decimal("-0.1")),
        )
        error = response.data["printDocuments"]
        assert error["errorCode"] == "INCORRECT_PRICE"
        _check_transactions(con, Money(Decimal(0)))

        response = await print_query([DOCUMENT_0], [], Money(Decimal("0")))
        error = response.data["printDocuments"]
        assert error["errorCode"] == "INCORRECT_PRICE"
        _check_transactions(con, Money(Decimal(0)))

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), printer_id=PRINTER_1
        )
        error = response.data["printDocuments"]
        assert error["errorCode"] == "ACCOUNTING_POSITION_NOT_AVAILABLE"
        _check_transactions(con, Money(Decimal(0)))

        response = await print_query([DOCUMENT_0], [[]], Money(Decimal("5.1")))
        error = response.data["printDocuments"]
        assert error["errorCode"] == "NO_LECTURE_PROVIDED"
        _check_transactions(con, Money(Decimal(0)))

        response = await print_query([DOCUMENT_3], [], Money(Decimal("0")))
        error = response.data["printDocuments"]
        assert error["errorCode"] == "FILE_DOES_NOT_EXIST"
        _check_transactions(con, Money(Decimal(0)))

        response = await print_query(
            [DOCUMENT_0, DOCUMENT_0], [], Money(Decimal("0.2"))
        )
        error = response.data["printDocuments"]
        assert error["errorCode"] == "DUPLICATE_ID"
        _check_transactions(con, Money(Decimal(0)))

        response = await print_query(
            [DOCUMENT_0], [[LECTURE_0, LECTURE_0]], Money(Decimal("5.1"))
        )
        error = response.data["printDocuments"]
        assert error["errorCode"] == "DUPLICATE_ID"
        _check_transactions(con, Money(Decimal(0)))

        new_id = uuid.uuid4()
        response = await print_query([new_id], [], Money(Decimal("0")))
        error = response.data["printDocuments"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.DOCUMENT.name
        _check_transactions(con, Money(Decimal(0)))

        response = await print_query(
            [DOCUMENT_0], [[new_id]], Money(Decimal("5.1"))
        )
        error = response.data["printDocuments"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.LECTURE.name
        _check_transactions(con, Money(Decimal(0)))

        class UnavailablePrinter(DoNothingPrinter):
            def printer_available(self, id: PrinterId) -> bool:
                return False

        with override_config({
            "printing.printer_connection": UnavailablePrinter({}),
        }):
            response = await print_query(
                [DOCUMENT_0], [], Money(Decimal("0.1"))
            )
            error = response.data["printDocuments"]
            assert error["errorCode"] == "PRINTER_UNAVAILABLE"
            _check_transactions(con, Money(Decimal(0)))

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")),
            accounting_position_id=new_id
        )
        error = response.data["printDocuments"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.ACCOUNTING_POSITION.name
        _check_transactions(con, Money(Decimal(0)))

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), printer_id=new_id
        )
        error = response.data["printDocuments"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.PRINTER.name
        _check_transactions(con, Money(Decimal(0)))

        class InvalidFrontpageGenerator(FrontpageGeneratorMock):
            def create_frontpage(self, tag, output_path, billing=None) -> None:
                raise RuntimeError()

        with override_config({
            "printing.frontpage_generator": InvalidFrontpageGenerator(),
        }):
            # it is an internal error if frontpage generation fails
            response = await print_query(
                [DOCUMENT_0], [], Money(Decimal("0.1"))
            )
            assert response.data is None
            assert str(response.errors[0]).startswith("Internal error")
            _check_transactions(con, Money(Decimal(0)))

        class InvalidPrinter(DoNothingPrinter):
            def print_exams(
                self, file_handler, id, tag, frontpage_file, exam_files, num_pages
            ) -> None:
                raise RuntimeError("Some critical error happened")

        with override_config({
            "printing.printer_connection": InvalidPrinter({}),
        }):
            response = (await print_query(
                [DOCUMENT_0], [], Money(Decimal("0.1"))
            ))
            response = response.data['printDocuments']
            assert response["printJobId"] is not None
            assert response['errorCode'] == 'CRITICAL_PRINTING_ERROR'
            assert response['paymentMethodId'] == str(PAYMENT_METHOD)
            assert response['undoPaymentMethodId'] == str(PAYMENT_METHOD)
            assert len(response['abortedTransactions']) == 1
            assert len(response['undoTransactions']) == 1
            assert not response['abortedTransactions'][0]['isUndone']
            assert response['errorMessage'] == "Some critical error happened"
            # _check_transactions(con, Money(Decimal("0.1")), n_prints=2)

            ids = [transaction['id'] for transaction in response['undoTransactions']]
            undo_response = (await finalize_prepared_undo_transactions(ids, payment_method_id=PAYMENT_METHOD_3, print_job_id=response["printJobId"])).data['finalizePreparedUndoTransactions']
            assert len(undo_response['transactions']) == 1
            assert undo_response['transactions'][0]['isStorno']

            # the transactions are already created but then undone
            _check_transactions(con, Money(Decimal(0)), n_prints=2)

            response = (await print_query(
                [DOCUMENT_0],
                [[LECTURE_0]],
                Money(Decimal("6")),
                donation=Money(Decimal("0.9")),
            )).data['printDocuments']
            assert response['errorCode'] == 'CRITICAL_PRINTING_ERROR'
            assert response['paymentMethodId'] == str(PAYMENT_METHOD)
            assert response['undoPaymentMethodId'] == str(PAYMENT_METHOD)
            assert response['errorMessage'] == "Some critical error happened"

            ids = [transaction['id'] for transaction in response['undoTransactions']]
            undo_response = (await finalize_prepared_undo_transactions(ids)).data['finalizePreparedUndoTransactions']
            assert undo_response['errorCode'] == "PAYMENT_METHOD_NEGATIVE_PRICE"
            undo_response = (await finalize_prepared_undo_transactions(ids, payment_method_id=PAYMENT_METHOD_3, print_job_id=response["printJobId"])).data['finalizePreparedUndoTransactions']
            assert undo_response['transactions'][0]['isStorno']

            # the transactions are already created but then undone
            _check_transactions(
                con, Money(Decimal(0)), n_prints=4, n_deposits=2, n_donations=2
            )
            stmt = (
                update(payment_methods)
                .where(payment_methods.c.payment_method_id == PAYMENT_METHOD_3)
                .values({
                    "is_default_payout": True,
                })
            )
            con.execute(stmt)
            con.commit()

            # it is an internal error if printing fails
            response = (await print_query(
                [DOCUMENT_0], [], Money(Decimal("0.1")), paymend_method_id=PAYMENT_METHOD_2
            )).data['printDocuments']

            assert response['errorCode'] == 'CRITICAL_PRINTING_ERROR'
            assert response['paymentMethodId'] == str(PAYMENT_METHOD_2)
            assert response['undoPaymentMethodId'] == str(PAYMENT_METHOD_3)
            assert len(response['abortedTransactions']) == 1
            assert len(response['undoTransactions']) == 1
            # assert response['undoTransactions'][0]['isStorno']
            assert not response['abortedTransactions'][0]['isUndone']
            assert response['errorMessage'] == "Some critical error happened"

            ids = [transaction['id'] for transaction in response['undoTransactions']]
            undo_response = (await finalize_prepared_undo_transactions(ids)).data['finalizePreparedUndoTransactions']
            assert undo_response['transactions'][0]['isStorno']
            _check_transactions(con, Money(Decimal(0)), n_prints=6, n_deposits=2, n_donations=2)




@pytest.mark.asyncio
async def test_undo_printing():
    printer = DoNothingPrinter({})
    fp_test = FrontpageGeneratorMock()

    with override_config({
        "pricing.price.per_page": Money(Decimal("0.1")),
        "pricing.price.per_oral_exam_deposit": Money(Decimal(5)),
        "printing.print_frontpage": True,
        "printing.print_billing": True,
        "printing.frontpage_generator": fp_test,
        "printing.printer_connection": printer,
    }), setup_tmpdir(), database.connect() as con:
        response = await print_query(
            [DOCUMENT_0],
            [[LECTURE_0]],
            Money(Decimal("6")),
            donation=Money(Decimal("0.9")),
        )
        transactions1 = response.data["printDocuments"]["transactions"]
        _check_transactions(
            con, Money(Decimal(6)), n_prints=1, n_deposits=1, n_donations=1
        )

        transactions2 = []
        for transaction in transactions1:
            response = await undo_query(transaction["id"])
            assert response.data["undoTransaction"]['errorCode'] == "PAYMENT_METHOD_NEGATIVE_PRICE"
            response = await undo_query(transaction["id"], payment_method_id=PAYMENT_METHOD_3)
            transactions2.append(response.data["undoTransaction"])
        _check_transactions(
            con, Money(Decimal(0)), n_prints=2, n_deposits=2, n_donations=2
        )

        for transaction in transactions2:
            response = await undo_query(transaction["id"])
            assert response.data["undoTransaction"]["id"] is not None
        _check_transactions(
            con, Money(Decimal(6)), n_prints=3, n_deposits=3, n_donations=3
        )

async def prepare_documents_query(
    documents: List[DocumentId],
    print_management: Optional[MockPrintManagementClient] = None
):
    document_str = ", ".join(f'"{doc}"' for doc in documents)
    query = f"""
        mutation {{
            prepareDocumentsForPrinting(
                documentIds: [{document_str}],
            ) {{
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
                ... on Error {{
                    errorCode
                }}
                ... on DocumentIdList {{
                    documentIds
                }}
            }}
        }}
    """
    print_management = print_management or MockPrintManagementClient()
    result = await schema.execute(query, context_value=_context(print_management))
    if print_management is None:
        print_management._shutdown()
    return result


@pytest.mark.asyncio
async def test_prepare_documents():
    printer = DoNothingPrinter({})
    fp_test = FrontpageGeneratorMock()

    with override_config({
        "pricing.price.per_page": Money(Decimal("0.1")),
        "pricing.price.per_oral_exam_deposit": Money(Decimal(5)),
        "printing.print_frontpage": True,
        "printing.print_billing": True,
        "printing.frontpage_generator": fp_test,
        "printing.printer_connection": printer,
    }), setup_tmpdir(), database.connect() as con:
        response = await prepare_documents_query(
            [DOCUMENT_0],
        )
        assert response.data["prepareDocumentsForPrinting"]["documentIds"] == [str(DOCUMENT_0)]
        assert response.errors == None

        response = await prepare_documents_query(
            [DOCUMENT_0, DOCUMENT_1],
        )
        assert response.data["prepareDocumentsForPrinting"]["documentIds"] == [str(DOCUMENT_0), str(DOCUMENT_1)]
        assert response.errors == None

        response = await prepare_documents_query(
            [],
        )
        assert response.data["prepareDocumentsForPrinting"]["documentIds"] == []
        assert response.errors == None