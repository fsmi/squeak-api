import uuid
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional

import pytest
from sqlalchemy import select

from squeak_api import database
from squeak_api.accounting import TransactionType, UndoOperation
from squeak_api.accounting.cash_register.dummy import DummyProvider
from squeak_api.accounting.operations import record_transaction
from squeak_api.auth import Actor, User, UserRoles
from squeak_api.database import (accounting_position_payment_method,
                                 accounting_positions, all_deposits,
                                 deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, examiners,
                                 faculties, lectures, payment_methods,
                                 printer_accounting_position, printers,
                                 uploads, users)
from squeak_api.error import DataKind
from squeak_api.printing.simple import DoNothingPrinter
from squeak_api.order import UploadState
from squeak_api.permission import Permission
from squeak_api.rewards.no_rewards import NoRewards
from squeak_api.scalars import (AccountingPositionId, DepositId, LectureId,
                                Money, PaymentMethodId)

from .schematest import schema
from .test_db import (create_deposit, create_document, create_examiner,
                      create_lecture, create_upload, setup_db)
from .utils.auth import context_with_permissions
from .utils.config import override_config
from .test_printing_endpoint import FrontpageGeneratorMock, print_query, setup_tmpdir
from tests.utils.print_management import MockPrintManagementClient

ACCOUNTING_POSITION = uuid.uuid4()
PAYMENT_METHOD = uuid.uuid4()
PAYMENT_METHOD_CANNOT_PAYOUT = uuid.uuid4()
PRINTER = uuid.uuid4()
DOCUMENT_0 = uuid.uuid4()
DOCUMENT_1 = uuid.uuid4()
DOCUMENT_2 = uuid.uuid4()
FACULTY_0 = uuid.uuid4()
FACULTY_1 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()
DEPOSIT_1 = uuid.uuid4()
DEPOSIT_2 = uuid.uuid4()
DEPOSIT_3 = uuid.uuid4()
UPLOAD_0 = uuid.uuid4()
UPLOAD_1 = uuid.uuid4()
UPLOAD_2 = uuid.uuid4()
FACULTY = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()

GET_TRANSACTION_RESULT = """
    ... on Transaction {
        id
        value
        transactionType
        associatedTag
        lectures {
            id
        }
        user { identifier }
    }
    ... on InvalidIdError {
        errorCode
        invalidId
        dataKind
    }
    ... on Error {
        errorCode
    }
"""

GET_PRINT_RESULT = """
    ... on TransactionList {
        transactions {
            id
            value
            transactionType
            timestamp
            associatedTag
            lectures {
                id
            }
            user { identifier }
        }
    }
    ... on InvalidIdError {
        errorCode
        dataKind
        invalidId
    }
    ... on Error {
        errorCode
    }
"""

_all_permissions = [p for p in Permission.__members__.values()]

long_string = "".join(["x" for x in range(0, 1000)])

user = Actor(User(uuid.uuid4(), "user", UserRoles.CLERK, "name"))
cash_register = DummyProvider(None)


def _context(user=user, print_management: Optional[MockPrintManagementClient] = None):
    return context_with_permissions(_all_permissions, user and user.user, print_management=print_management)


# use function scope to avoid interference of database values
@pytest.fixture(scope="function", autouse=True)
@setup_db(dbname="test_transactions")
def setup_data():
    with database.connect() as con:
        con.execute(
            printers.insert(),
            [
                {"printer_id": PRINTER, "display_name": "main", "data": {}},
            ],
        )
        con.execute(
            accounting_positions.insert(),
            [{
                "accounting_position_id": ACCOUNTING_POSITION,
                "name": "POS",
                "data": {}
            }],
        )
        con.execute(
            payment_methods.insert(),
            [{
                "payment_method_id": PAYMENT_METHOD,
                "name": "PAY",
                "is_default": True,
                "can_payout": True,
                "data": {}
            }, {
                "payment_method_id": PAYMENT_METHOD_CANNOT_PAYOUT,
                "name": "NO_PAYOUT",
                "is_default": False,
                "can_payout": False,
                "data": {}
            }],
        )
        con.execute(
            accounting_position_payment_method.insert(),
            [{
                "accounting_position_id": ACCOUNTING_POSITION,
                "payment_method_id": PAYMENT_METHOD,
            }, {
                "accounting_position_id": ACCOUNTING_POSITION,
                "payment_method_id": PAYMENT_METHOD_CANNOT_PAYOUT,
            }],
        )
        con.execute(
            printer_accounting_position.insert(),
            [{
                "printer_id": PRINTER,
                "accounting_position_id": ACCOUNTING_POSITION,
            }],
        )
        con.execute(
            faculties.insert(),
            [
                {"faculty_id": FACULTY_0, "name": "Info"},
                {"faculty_id": FACULTY_1, "name": "Mathe"},
            ],
        )
        con.execute(
            lectures.insert(),
            [
                create_lecture(LECTURE_0, "GBI", FACULTY_0),
                create_lecture(LECTURE_1, "LA", FACULTY_1),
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
                create_document(DOCUMENT_0),
                create_document(DOCUMENT_1),
                create_document(DOCUMENT_2),
            ],
        )
        con.execute(
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_2, "lecture_id": LECTURE_0},
            ],
        )
        con.execute(
            document_examiner.insert(),
            [
                {"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_1, "examiner_id": EXAMINER_1},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_0},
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
                create_deposit(
                    DEPOSIT_2, None, "c", value=Money(Decimal(3)).to_db()
                ),
                create_deposit(DEPOSIT_3, None, deleted=datetime.now()),
            ],
        )
        con.execute(
            users.insert(), [{"identifier": "user", "role": "clerk", "display_name": "name"}]
        )
        con.execute(
            deposit_lecture.insert(),
            [
                {"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_0},
                {"deposit_id": DEPOSIT_1, "lecture_id": LECTURE_0},
                {"deposit_id": DEPOSIT_2, "lecture_id": LECTURE_0},
                {"deposit_id": DEPOSIT_3, "lecture_id": LECTURE_0},
            ],
        )
        con.commit()


async def undo_query(transaction_id, print_management: Optional[MockPrintManagementClient] = None):
    query = f"""
        mutation {{
            undoTransaction(transactionId: "{transaction_id}") {{
                ... on Transaction {{
                    id
                    value
                    transactionType
                    timestamp
                    associatedTag
                    isStorno
                    user {{ identifier }}
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    print_management = print_management or MockPrintManagementClient()
    result = await schema.execute(query, context_value=_context(print_management=print_management))
    if print_management is None:
        print_management._shutdown()
    return result


@pytest.mark.asyncio
async def test_undo_transaction():
    # Note: Whether undoing transactions generated by specific endpoints
    # actually works is checked by tests specific to that endpoint

    invoice = cash_register.create_invoice(None, None)
    with database.connect() as con:
        transaction = record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.EXAM_PRINTED,
            ACCOUNTING_POSITION,
            PAYMENT_METHOD,
            user,
            "xyz",
        )
        con.commit()

        response = await undo_query(transaction.id)
        result = response.data["undoTransaction"]
        assert result["value"] == Money(Decimal(-1)).serialize()
        assert result["transactionType"] == "EXAM_PRINTED"
        assert result["isStorno"] is True
        print(result)
        assert result["user"]["identifier"] == "user"
        t2 = result["id"]

        response = await undo_query(t2)
        result = response.data["undoTransaction"]
        assert result["value"] == Money(Decimal(1)).serialize()
        assert result["transactionType"] == "EXAM_PRINTED"
        assert result["isStorno"] is True

        response = await undo_query(uuid.uuid4())
        error = response.data["undoTransaction"]
        assert error["errorCode"] == "UNDO_TRANSACTION_FAILED"

        response = await undo_query(transaction.id)
        error = response.data["undoTransaction"]
        assert error["errorCode"] == "DOUBLE_UNDO"

        def _record_with_op(con, op: UndoOperation):
            result = record_transaction(
                con,
                invoice,
                Money(Decimal(1)),
                TransactionType.EXAM_PRINTED,
                ACCOUNTING_POSITION,
                PAYMENT_METHOD,
                user,
                # the random uuid will make the undoing fail
                undo_data={op: str(uuid.uuid4())},
            )
            con.commit()
            return result

        transaction = _record_with_op(con, UndoOperation.DEPOSIT_AVAILABLE)
        response = await undo_query(transaction.id)
        error = response.data["undoTransaction"]
        assert error["errorCode"] == "UNDO_TRANSACTION_FAILED"

        transaction = _record_with_op(con, UndoOperation.DEPOSIT_UNAVAILABLE)
        response = await undo_query(transaction.id)
        error = response.data["undoTransaction"]
        assert error["errorCode"] == "UNDO_TRANSACTION_FAILED"

        transaction = _record_with_op(con, UndoOperation.DEPOSIT_DELETED)
        response = await undo_query(transaction.id)
        error = response.data["undoTransaction"]
        assert error["errorCode"] == "UNDO_TRANSACTION_FAILED"

        transaction = _record_with_op(con, UndoOperation.DEPOSIT_RESTORED)
        response = await undo_query(transaction.id)
        error = response.data["undoTransaction"]
        assert error["errorCode"] == "UNDO_TRANSACTION_FAILED"

        # invalid data in the "undo_data" column is an internal error
        transaction = record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.EXAM_PRINTED,
            ACCOUNTING_POSITION,
            PAYMENT_METHOD,
            user,
            undo_data={UndoOperation.DEPOSIT_DELETED: "invalid"},
        )
        con.commit()
        response = await undo_query(transaction.id)
        assert response.data is None
        assert str(response.errors[0]).startswith("Internal error")


def _postprocess(response):
    data = response.data["printDocuments"]
    if "transactions" in data:
        response.data["printDocuments"] = data["transactions"][0]


async def donation_query(amount: Money, use_print_endpoint=False, print_management: Optional[MockPrintManagementClient] = None):
    if not use_print_endpoint:
        query = f"""
            mutation {{
                recordDonation(amount: "{amount.serialize()}",
                paymentMethodId: "{PAYMENT_METHOD}",
                accountingPositionId: "{ACCOUNTING_POSITION}") {{
                    ... on Transaction {{
                        value
                        transactionType
                    }}
                    ... on Error {{
                        errorCode
                    }}
                }}
            }}
        """
    else:
        query = f"""
            mutation {{
                printDocuments(documentIds: [],
                               deposits: [],
                               tag: "abc",
                               totalPrice: "{amount.serialize()}",
                               printerId: "{PRINTER}",
                               accountingPositionId: "{ACCOUNTING_POSITION}",
                               paymentMethodId: "{PAYMENT_METHOD}",
                               donation: "{amount.serialize()}") {{
                    {GET_PRINT_RESULT}
                }}
            }}
        """
    print_management = print_management or MockPrintManagementClient()
    response = await schema.execute(query, context_value=_context(print_management=print_management))
    if print_management is None:
        print_management._shutdown()
    if use_print_endpoint:
        _postprocess(response)
    return response


async def acc_correction_query(amount: Money, print_management: Optional[MockPrintManagementClient] = None):
    query = f"""
        mutation {{
            recordAccountingCorrection(amount: "{amount.serialize()}",
              paymentMethodId: "{str(PAYMENT_METHOD)}",
              accountingPositionId: "{str(ACCOUNTING_POSITION)}") {{
                ... on Transaction {{
                    value
                    transactionType
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    print_management = print_management or MockPrintManagementClient()
    result = await schema.execute(query, context_value=_context(print_management=print_management))
    if print_management is None:
        print_management._shutdown()
    return result


@pytest.mark.asyncio
@pytest.mark.parametrize("print_endpoint", [False, True])
async def test_donation_accounting_correction(print_endpoint):
    result_key = "printDocuments" if print_endpoint else "recordDonation"

    response = await donation_query(Money(Decimal(1)), print_endpoint)
    result = response.data[result_key]
    assert result["value"] == Money(Decimal(1)).serialize()
    assert result["transactionType"] == TransactionType.DONATION.name

    # print endpoint does not support negative donation
    response = await donation_query(Money(Decimal("-10.1")), False)
    result = response.data["recordDonation"]
    assert result["value"] == Money(Decimal("-10.1")).serialize()
    assert result["transactionType"] == TransactionType.DONATION.name

    response = await donation_query(Money(Decimal("3.1415")), print_endpoint)
    error = response.data[result_key]
    assert error["errorCode"] == "INVALID_MONETARY_VALUE"

    response = await acc_correction_query(Money(Decimal(1)))
    result = response.data["recordAccountingCorrection"]
    assert result["value"] == Money(Decimal(1)).serialize()
    assert (
        result["transactionType"] == TransactionType.ACCOUNTING_CORRECTION.name
    )

    response = await acc_correction_query(Money(Decimal("-10.1")))
    result = response.data["recordAccountingCorrection"]
    assert result["value"] == Money(Decimal("-10.1")).serialize()
    assert (
        result["transactionType"] == TransactionType.ACCOUNTING_CORRECTION.name
    )

    response = await acc_correction_query(Money(Decimal("3.1415")))
    error = response.data["recordAccountingCorrection"]
    assert error["errorCode"] == "INVALID_MONETARY_VALUE"


@pytest.mark.asyncio
@pytest.mark.parametrize("print_endpoint", [False, True])
async def test_sales_stats_correct(print_endpoint):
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
    }), setup_tmpdir(ids = [DOCUMENT_0]), database.connect() as con:
        result_key = "printDocuments" if print_endpoint else "recordDonation"
        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, 
            accounting_position_id=ACCOUNTING_POSITION, paymend_method_id=PAYMENT_METHOD,
            printer_id=PRINTER
        )
        assert response.data["printDocuments"]["transactions"][0]["value"] == 10000
        assert response.data["printDocuments"]["transactions"][0]["transactionType"] == TransactionType.EXAM_PRINTED.name

        response = await donation_query(Money(Decimal(1)), print_endpoint)
        result = response.data[result_key]
        assert result["value"] == Money(Decimal(1)).serialize()
        assert result["transactionType"] == TransactionType.DONATION.name

        query = f"""
            query SalesStats {{
                salesStats(input: {{ timePeriod: DAILY }}) {{
                    totalSales
                    username
                }}
            }}
        """
        response = await schema.execute(query, context_value=_context())
        assert response.data["salesStats"]["username"] == "user"
        assert response.data["salesStats"]["totalSales"] == 110000

        query = f"""
            query SalesStats {{
                salesStats(input: {{ timePeriod: WEEKLY }}) {{
                    totalSales
                    username
                }}
            }}
        """
        response = await schema.execute(query, context_value=_context())
        assert response.data["salesStats"]["username"] == "user"
        assert response.data["salesStats"]["totalSales"] == 110000

        query = f"""
            query SalesStats {{
                salesStats(input: {{ timePeriod: MONTHLY }}) {{
                    totalSales
                    username
                }}
            }}
        """
        response = await schema.execute(query, context_value=_context())
        assert response.data["salesStats"]["username"] == "user"
        assert response.data["salesStats"]["totalSales"] == 110000

        query = f"""
            query SalesStats {{
                salesStats(input: {{ timePeriod: YEARLY }}) {{
                    totalSales
                    username
                }}
            }}
        """
        response = await schema.execute(query, context_value=_context())
        assert response.data["salesStats"]["username"] == "user"
        assert response.data["salesStats"]["totalSales"] == 110000
        # TODO:
        # more advanced and more complicated sales stats testing.

def _deposit_deleted(con, deposit_id):
    stmt = (
        select(all_deposits.c.deleted != None)  # noqa: E711
        .select_from(all_deposits)
        .where(all_deposits.c.deposit_id == deposit_id)
    )
    return con.execute(stmt).scalar_one()


async def create_deposit_query(
    tag: str,
    lecture_ids: List[LectureId],
    use_print_endpoint=False,
    price=Money(Decimal(0)),
    comment: Optional[str] = None,
    pos: AccountingPositionId = ACCOUNTING_POSITION,
    pay: PaymentMethodId = PAYMENT_METHOD,
    print_management: Optional[MockPrintManagementClient] = None
):
    lecture_str = ", ".join([f'"{lec}"' for lec in lecture_ids])
    if not use_print_endpoint:
        query = f"""
            mutation {{
                createDeposit(data: {{
                    tag: "{tag}",
                    lectureIds: [{lecture_str}],
                    {f'comment: "{comment}",' if comment else ""}
                }},
                paymentMethodId: "{pay}",
                accountingPositionId: "{pos}"
                ) {{
                    {GET_TRANSACTION_RESULT}
                }}
            }}
        """
    else:
        assert not comment
        query = f"""
            mutation {{
                printDocuments(documentIds: [],
                               deposits: [[{lecture_str}]],
                               tag: "{tag}",
                               totalPrice: "{price.serialize()}",
                               printerId: "{PRINTER}",
                               accountingPositionId: "{ACCOUNTING_POSITION}",
                               paymentMethodId: "{PAYMENT_METHOD}") {{
                    {GET_PRINT_RESULT}
                }}
            }}
        """
    print_management = print_management or MockPrintManagementClient()
    response = await schema.execute(query, context_value=_context(print_management=print_management))
    if print_management is None:
        print_management._shutdown()
    if use_print_endpoint:
        _postprocess(response)
    return response


@pytest.mark.asyncio
@pytest.mark.parametrize("print_endpoint", [False, True])
async def test_create_deposit(print_endpoint):
    result_key = "printDocuments" if print_endpoint else "createDeposit"

    with override_config({
        "pricing.price.per_oral_exam_deposit": Money(Decimal(9))
    }), database.connect() as con:
        value = Money(Decimal(9))
        response = await create_deposit_query(
            "abc", [LECTURE_0], print_endpoint, price=value
        )
        result = response.data[result_key]
        assert result["value"] == value.serialize()
        assert result["transactionType"] == TransactionType.DEPOSIT_TAKEN.name
        assert result["associatedTag"] == "abc"
        assert result["lectures"] == [{"id": str(LECTURE_0)}]

        response = await create_deposit_query("", [LECTURE_0], print_endpoint)
        error = response.data[result_key]
        assert error["errorCode"] == "EMPTY_TAG"

        response = await create_deposit_query("abc", [], print_endpoint)
        error = response.data[result_key]
        assert error["errorCode"] == "NO_LECTURE_PROVIDED"

        response = await create_deposit_query(
            "abc", [uuid.uuid4()], print_endpoint
        )
        error = response.data[result_key]
        assert error["errorCode"] == "INVALID_ID"
        assert error["dataKind"] == "LECTURE"

        response = await create_deposit_query(
            "abc", [LECTURE_0, LECTURE_0], print_endpoint
        )
        error = response.data[result_key]
        assert error["errorCode"] == "DUPLICATE_ID"

        response = await create_deposit_query(
            long_string, [LECTURE_0], print_endpoint
        )
        error = response.data[result_key]
        assert error["errorCode"] == "STRING_TOO_LARGE"

        # test whether undoing works
        response = await create_deposit_query(
            "123", [LECTURE_0], comment="test"
        )
        result = response.data["createDeposit"]
        id = result["id"]
        stmt = (
            select(deposits.c.deposit_id)
            .select_from(deposits)
            .where(deposits.c.user_identifier == "123")
        )
        deposit_id = con.execute(stmt).scalar_one()
        assert not _deposit_deleted(con, deposit_id)

        response = await undo_query(id)
        undo_id = response.data["undoTransaction"]["id"]
        assert _deposit_deleted(con, deposit_id)

        response = await undo_query(undo_id)
        assert not _deposit_deleted(con, deposit_id)


def _update_input_to_str(input):
    result = "null"
    if input:
        result = "{value: null}"
        if input["value"]:
            result = f"""{{value: "{input['value']}" }}"""
    return result


async def update_deposit_query(
    id: DepositId,
    tag: Optional[str] = None,
    lecture_ids: Optional[List[LectureId]] = None,
    comment: Optional[Dict[str, str]] = None,
    print_management: Optional[MockPrintManagementClient] = None
):
    tag_str = "null"
    if tag is not None:
        tag_str = f'"{tag}"'
    lecture_str = "null"
    if lecture_ids is not None:
        lecture_str = f"""[{", ".join([f'"{lec}"' for lec in lecture_ids])}]"""
    comment_str = _update_input_to_str(comment)
    query = f"""
        mutation {{
            updateDeposit(
                depositId: "{str(id)}",
                data: {{
                    tag: {tag_str},
                    lectureIds: {lecture_str},
                    comment: {comment_str},
                }}) {{
                ... on Deposit {{
                    id
                    tag
                    value
                    lectures {{
                        id
                    }}
                    comment
                }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    print_management = print_management or MockPrintManagementClient()
    response = await schema.execute(query, context_value=_context(print_management=print_management))
    if print_management is None:
        print_management._shutdown()
    return response


@pytest.mark.asyncio
async def test_update_deposit():
    response = await update_deposit_query(
        DEPOSIT_0, "_|_", [LECTURE_0, LECTURE_1]
    )
    result = response.data["updateDeposit"]
    assert result["id"] == str(DEPOSIT_0)
    assert result["value"] == Money(Decimal(1)).serialize()
    assert result["tag"] == "_|_"
    assert result["comment"] is None
    assert result["lectures"] == [
        {"id": str(LECTURE_0)}, {"id": str(LECTURE_1)}
    ]

    response = await update_deposit_query(
        DEPOSIT_0, None, [LECTURE_1], {"value": "a comment"}
    )
    result = response.data["updateDeposit"]
    assert result["tag"] == "_|_"
    assert result["comment"] == "a comment"
    assert result["lectures"] == [{"id": str(LECTURE_1)}]

    response = await update_deposit_query(DEPOSIT_0, comment={"value": None})
    result = response.data["updateDeposit"]
    assert result["comment"] is None
    assert result["lectures"] == [{"id": str(LECTURE_1)}]

    response = await update_deposit_query(DEPOSIT_0)
    result = response.data["updateDeposit"]
    assert result["tag"] == "_|_"
    assert result["lectures"] == [{"id": str(LECTURE_1)}]

    response = await update_deposit_query(DEPOSIT_0, "", [LECTURE_0])
    error = response.data["updateDeposit"]
    assert error["errorCode"] == "EMPTY_TAG"

    response = await update_deposit_query(DEPOSIT_0, "x", [])
    error = response.data["updateDeposit"]
    assert error["errorCode"] == "NO_LECTURE_PROVIDED"

    response = await update_deposit_query(DEPOSIT_0, "x", [uuid.uuid4()])
    error = response.data["updateDeposit"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "LECTURE"

    response = await update_deposit_query(uuid.uuid4(), "x", [LECTURE_0])
    error = response.data["updateDeposit"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "DEPOSIT"

    response = await update_deposit_query(
        DEPOSIT_0, "x", [LECTURE_0, LECTURE_0]
    )
    error = response.data["updateDeposit"]
    assert error["errorCode"] == "DUPLICATE_ID"

    response = await update_deposit_query(DEPOSIT_0, long_string, [LECTURE_0])
    error = response.data["updateDeposit"]
    assert error["errorCode"] == "STRING_TOO_LARGE"

    # deleted deposit
    response = await update_deposit_query(DEPOSIT_3, "x", [LECTURE_0])
    error = response.data["updateDeposit"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "DEPOSIT"


async def return_deposit_query(
    deposit_id,
    upload_id,
    use_print_endpoint=False,
    post_process=True,
    price=Money(Decimal(0)),
    force=False,
    pos=ACCOUNTING_POSITION,
    pay=PAYMENT_METHOD,
    user=user,
    print_management: Optional[MockPrintManagementClient] = None
):
    upload_id_str = "null"
    if upload_id:
        upload_id_str = f'"{str(upload_id)}"'
    force_str = str(force).lower()
    if not use_print_endpoint:
        query = f"""
            mutation {{
                returnDeposit(depositId: "{deposit_id}",
                            uploadId: {upload_id_str},
                            accountingPositionId: "{pos}",
                            paymentMethodId: "{pay}",
                            force: {force_str}) {{
                    {GET_TRANSACTION_RESULT}
                }}
            }}
        """
    else:
        query = f"""
            mutation {{
                printDocuments(documentIds: [],
                               deposits: [],
                               tag: "abc",
                               totalPrice: "{price.serialize()}",
                               printerId: "{PRINTER}",
                               accountingPositionId: "{pos}",
                               paymentMethodId: "{pay}",
                               returnedDeposits: [{{
                                   depositId: "{deposit_id}",
                                   uploadId: {upload_id_str}
                               }}],
                               forceDepositsAndRewards: {force_str}) {{
                    {GET_PRINT_RESULT}
                }}
            }}
        """
    print_management = print_management or MockPrintManagementClient()
    response = await schema.execute(query, context_value=_context(user=user, print_management=print_management))
    if print_management is None:
        print_management._shutdown()
    if use_print_endpoint and post_process:
        _postprocess(response)
    return response


async def get_deposit_of_upload(upload_id):
    query = f"""
        {{
            uploadsById(ids: ["{str(upload_id)}"]) {{
                deposit {{
                    id
                }}
            }}
        }}
    """
    result = await schema.execute(query, context_value=_context())
    [upload] = result.data["uploadsById"]
    if upload["deposit"]:
        return upload["deposit"]["id"]
    return None


@pytest.mark.asyncio
@pytest.mark.parametrize("print_endpoint", [False, True])
async def test_return_deposit_basic(print_endpoint):
    result_key = "printDocuments" if print_endpoint else "returnDeposit"

    with database.connect() as con:
        con.execute(
            uploads.insert(),
            [
                create_upload(UPLOAD_0, DOCUMENT_0, DEPOSIT_0),
                create_upload(
                    UPLOAD_1, DOCUMENT_1, state=UploadState.REJECTED
                ),
            ],
        )
        con.commit()

        value = Money(Decimal(-1))
        response = await return_deposit_query(
            DEPOSIT_0, UPLOAD_0, print_endpoint, price=value
        )
        result = response.data[result_key]
        assert result["value"] == value.serialize()
        assert (
            result["transactionType"] == TransactionType.DEPOSIT_RETURNED.name
        )
        assert result["associatedTag"] == "a"
        assert result["lectures"] == [{"id": str(LECTURE_0)}]
        assert result["user"]["identifier"] == "user"
        assert (await get_deposit_of_upload(UPLOAD_0)) is None

        value = Money(Decimal(-2))
        response = await return_deposit_query(
            DEPOSIT_1, None, print_endpoint, price=value, force=True, user=None
        )
        result = response.data[result_key]
        assert result["value"] == value.serialize()
        assert (
            result["transactionType"] == TransactionType.DEPOSIT_RETURNED.name
        )
        assert result["associatedTag"] == "b"
        assert result["lectures"] == [{"id": str(LECTURE_0)}]
        assert result["user"] is None

        value = Money(Decimal(-3))
        response = await return_deposit_query(
            DEPOSIT_2, UPLOAD_1, print_endpoint, price=value, force=True
        )
        result = response.data[result_key]
        assert result["value"] == value.serialize()
        assert (
            result["transactionType"] == TransactionType.DEPOSIT_RETURNED.name
        )
        assert result["associatedTag"] == "c"
        assert result["lectures"] == [{"id": str(LECTURE_0)}]

        query = f"""
            {{ depositsById(ids: ["{str(DEPOSIT_0)}", "{str(DEPOSIT_1)}",
                                     "{str(DEPOSIT_2)}"]) {{ id }} }}
            """
        result = await schema.execute(query, context_value=_context())
        assert result.data["depositsById"] == [None, None, None]

@pytest.mark.asyncio
@pytest.mark.parametrize("print_endpoint", [False, True])
async def test_return_deposit_payout_not_supported(print_endpoint):
    result_key = "printDocuments" if print_endpoint else "returnDeposit"

    with database.connect() as con:
        con.execute(
            uploads.insert(),
            [
                create_upload(UPLOAD_0, DOCUMENT_0, DEPOSIT_0),
                create_upload(
                    UPLOAD_1, DOCUMENT_1, state=UploadState.REJECTED
                ),
            ],
        )
        con.commit()

        value = Money(Decimal(-1))
        response = await return_deposit_query(
            DEPOSIT_0, UPLOAD_0, print_endpoint, post_process=False, price=value, pay=PAYMENT_METHOD_CANNOT_PAYOUT
        )
        assert response.data[result_key]['errorCode'] == "PAYMENT_METHOD_NEGATIVE_PRICE"
        

@pytest.mark.asyncio
@pytest.mark.parametrize("print_endpoint", [False, True])
async def test_return_deposit_invalid_input(print_endpoint):
    result_key = "printDocuments" if print_endpoint else "returnDeposit"

    with database.connect() as con:
        con.execute(uploads.insert(), [create_upload(UPLOAD_0, DOCUMENT_0)])
        con.commit()

    random_id = uuid.uuid4()

    response = await return_deposit_query(random_id, UPLOAD_0, print_endpoint)
    error = response.data[result_key]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(random_id)
    assert error["dataKind"] == DataKind.DEPOSIT.name

    response = await return_deposit_query(DEPOSIT_0, random_id, print_endpoint)
    error = response.data[result_key]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(random_id)
    assert error["dataKind"] == DataKind.UPLOAD.name

    response = await return_deposit_query(
        DEPOSIT_0, UPLOAD_0, print_endpoint, pos=random_id
    )
    error = response.data[result_key]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(random_id)
    assert error["dataKind"] == DataKind.ACCOUNTING_POSITION.name

    response = await return_deposit_query(
        DEPOSIT_0, UPLOAD_0, print_endpoint, pay=random_id
    )
    error = response.data[result_key]
    assert error["errorCode"] in ["PAYMENT_METHOD_NOT_AVAILABLE", "INVALID_ID"]

    response = await return_deposit_query(
        DEPOSIT_3, None, print_endpoint, force=True
    )
    error = response.data[result_key]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(DEPOSIT_3)
    assert error["dataKind"] == DataKind.DEPOSIT.name


@pytest.mark.asyncio
@pytest.mark.parametrize("print_endpoint", [False, True])
async def test_deposit_not_returnable(print_endpoint):
    result_key = "printDocuments" if print_endpoint else "returnDeposit"

    with database.connect() as con:
        con.execute(
            uploads.insert(),
            [
                create_upload(UPLOAD_0, DOCUMENT_0),
                create_upload(UPLOAD_1, DOCUMENT_1, DEPOSIT_2),
                create_upload(
                    UPLOAD_2, DOCUMENT_2, state=UploadState.REJECTED
                ),
            ],
        )
        con.commit()

    value = Money(Decimal(-1))
    response = await return_deposit_query(
        DEPOSIT_0, UPLOAD_0, print_endpoint, price=value
    )
    result = response.data[result_key]
    assert result["value"] == value.serialize()

    response = await return_deposit_query(
        DEPOSIT_1, UPLOAD_0, print_endpoint, price=value
    )
    error = response.data[result_key]
    assert error["errorCode"] == "DEPOSIT_RETURN_INVALID"

    value = Money(Decimal(-2))
    response = await return_deposit_query(
        DEPOSIT_1, UPLOAD_1, print_endpoint, price=value
    )
    error = response.data[result_key]
    assert error["errorCode"] == "UPLOAD_DEPOSIT_MISMATCH"

    response = await return_deposit_query(
        DEPOSIT_1, None, print_endpoint, price=value
    )
    error = response.data[result_key]
    assert error["errorCode"] == "DEPOSIT_RETURN_INVALID"

    response = await return_deposit_query(
        DEPOSIT_1, UPLOAD_2, print_endpoint, price=value
    )
    error = response.data[result_key]
    assert error["errorCode"] == "DEPOSIT_RETURN_INVALID"

    value = Money(Decimal(-3))
    response = await return_deposit_query(
        DEPOSIT_2, None, print_endpoint, force=True, price=value
    )
    error = response.data[result_key]
    assert error["errorCode"] == "UPLOAD_DEPOSIT_MISMATCH"


def _deposit_available(con, upload_id):
    stmt = (
        select(uploads.c.deposit_available)
        .select_from(uploads)
        .where(uploads.c.upload_id == upload_id)
    )
    return con.execute(stmt).scalar_one()


@pytest.mark.asyncio
async def test_undo_return_deposit():
    with database.connect() as con:
        con.execute(
            uploads.insert(),
            [create_upload(UPLOAD_0, DOCUMENT_0, DEPOSIT_0)],
        )
        con.commit()

        # return with upload
        response = await return_deposit_query(DEPOSIT_0, UPLOAD_0)
        return1 = response.data["returnDeposit"]["id"]
        assert (await get_deposit_of_upload(UPLOAD_0)) is None

        response = await undo_query(return1)
        undo1 = response.data["undoTransaction"]["id"]
        assert _deposit_available(con, UPLOAD_0)
        assert not _deposit_deleted(con, DEPOSIT_0)
        assert (await get_deposit_of_upload(UPLOAD_0)) == str(DEPOSIT_0)

        response = await undo_query(undo1)
        undo2 = response.data["undoTransaction"]["id"]
        assert not _deposit_available(con, UPLOAD_0)
        assert _deposit_deleted(con, DEPOSIT_0)
        assert (await get_deposit_of_upload(UPLOAD_0)) is None

        response = await undo_query(undo2)
        assert _deposit_available(con, UPLOAD_0)
        assert not _deposit_deleted(con, DEPOSIT_0)
        assert (await get_deposit_of_upload(UPLOAD_0)) == str(DEPOSIT_0)

        # return without upload
        response = await return_deposit_query(DEPOSIT_1, None, force=True)
        return2 = response.data["returnDeposit"]["id"]

        response = await undo_query(return2)
        undo3 = response.data["undoTransaction"]["id"]
        assert not _deposit_deleted(con, DEPOSIT_1)

        response = await undo_query(undo3)
        assert _deposit_deleted(con, DEPOSIT_1)


async def reward_query(
    upload_id,
    use_print_endpoint=False,
    price=Money(Decimal(0)),
    force=False,
    pos=ACCOUNTING_POSITION,
    pay=PAYMENT_METHOD,
    print_management: Optional[MockPrintManagementClient] = None
):
    upload_id_str = "null"
    if upload_id:
        upload_id_str = f'"{str(upload_id)}"'
    force_str = str(force).lower()
    if not use_print_endpoint:
        query = f"""
            mutation {{
                payoutReward(uploadId: {upload_id_str},
                             accountingPositionId: "{pos}",
                             paymentMethodId: "{pay}",
                             force: {force_str}) {{
                    {GET_TRANSACTION_RESULT}
                }}
            }}
        """
    else:
        query = f"""
            mutation {{
                printDocuments(documentIds: [],
                               deposits: [],
                               tag: "abc",
                               totalPrice: "{price.serialize()}",
                               printerId: "{PRINTER}",
                               accountingPositionId: "{pos}",
                               paymentMethodId: "{pay}",
                               rewards: [{upload_id_str}],
                               forceDepositsAndRewards: {force_str}) {{
                    {GET_PRINT_RESULT}
                }}
            }}
        """
    print_management = print_management or MockPrintManagementClient()
    response = await schema.execute(query, context_value=_context(print_management=print_management))
    if print_management is None:
        print_management._shutdown()
    if use_print_endpoint:
        _postprocess(response)
    return response


class RewardTestPolicy(NoRewards):
    def reward_available(self, connection, upload_ids):
        return [u_id != UPLOAD_2 for u_id in upload_ids]

    def reward_value(self, upload_id):
        if upload_id == UPLOAD_0:
            return Money(Decimal(1))
        return Money(Decimal(2))


@pytest.mark.asyncio
@pytest.mark.parametrize("print_endpoint", [False, True])
async def test_payout_reward(print_endpoint):
    with override_config({
        "rewards.reward_policy": RewardTestPolicy(None)
    }), database.connect() as con:
        con.execute(
            uploads.insert(),
            [
                create_upload(UPLOAD_0, DOCUMENT_0, user_identifier="0"),
                create_upload(
                    UPLOAD_1, DOCUMENT_1, state=UploadState.REJECTED
                ),
                create_upload(UPLOAD_2, DOCUMENT_2),
            ],
        )
        con.commit()

        random_id = uuid.uuid4()
        result_key = "printDocuments" if print_endpoint else "payoutReward"

        # invalid ids
        response = await reward_query(random_id, print_endpoint)
        error = response.data[result_key]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(random_id)
        assert error["dataKind"] == DataKind.UPLOAD.name

        response = await reward_query(UPLOAD_0, print_endpoint, pos=random_id)
        error = response.data[result_key]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(random_id)
        assert error["dataKind"] == DataKind.ACCOUNTING_POSITION.name

        response = await reward_query(UPLOAD_0, print_endpoint, pay=random_id)
        error = response.data[result_key]
        assert error["errorCode"] in [
            "PAYMENT_METHOD_NOT_AVAILABLE", "INVALID_ID"
        ]

        # usual cases
        value = Money(Decimal(-1))
        response = await reward_query(UPLOAD_0, print_endpoint, value)
        result = response.data[result_key]
        assert result["value"] == value.serialize()
        assert result["transactionType"] == TransactionType.REWARD.name
        assert result["associatedTag"] == "0"
        assert result["lectures"] == [{"id": str(LECTURE_0)}]

        response = await reward_query(UPLOAD_1, print_endpoint)
        error = response.data[result_key]
        assert error["errorCode"] == "REWARD_INVALID"

        value = Money(Decimal(-2))
        response = await reward_query(
            UPLOAD_1, print_endpoint, value, force=True
        )
        result = response.data[result_key]
        assert result["value"] == value.serialize()
        assert result["transactionType"] == TransactionType.REWARD.name
        assert result["associatedTag"] is None
        assert result["lectures"] == [{"id": str(LECTURE_1)}]

        response = await reward_query(UPLOAD_0, print_endpoint)
        error = response.data[result_key]
        assert error["errorCode"] == "REWARD_INVALID"


@pytest.mark.asyncio
async def test_undo_reward():
    with override_config({
        "rewards.reward_policy": RewardTestPolicy(None)
    }), database.connect() as con:
        con.execute(
            uploads.insert(),
            [create_upload(UPLOAD_0, DOCUMENT_0)],
        )
        con.commit()

        response = await reward_query(UPLOAD_0)
        return1 = response.data["payoutReward"]["id"]

        response = await undo_query(return1)
        undo1 = response.data["undoTransaction"]["id"]

        response = await undo_query(undo1)
        undo2 = response.data["undoTransaction"]["id"]

        # reward not available
        response = await reward_query(UPLOAD_0)
        error = response.data["payoutReward"]
        assert error["errorCode"] == "REWARD_INVALID"

        response = await undo_query(undo2)

        # reward available again
        response = await reward_query(UPLOAD_0)
        result = response.data["payoutReward"]
        assert result["value"] == Money(Decimal(-1)).serialize()
