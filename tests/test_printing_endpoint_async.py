import os
import shutil
import uuid
from contextlib import contextmanager
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
import time
import asyncio

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.engine.base import Connection  # type: ignore[import]

from squeak_api import cfg, database, models
from squeak_api.auth import User, UserRoles
from squeak_api.accounting import Transaction
from squeak_api.database import (accounting_position_payment_method,
                                 accounting_positions, deposit_lecture,
                                 deposits, document_examiner, document_lecture,
                                 documents, examiners, faculties, lectures,
                                 payment_methods, printer_accounting_position,
                                 printers, transactions, uploads, users)
from squeak_api.error import DataKind, TransactionAbortedError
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

@pytest_asyncio.fixture
async def print_management():
    print_management = MockPrintManagementClient(job_polling_time=0.5)
    yield print_management

def _context(print_management, user: Optional[User] = None):
    return context_with_permissions(_all_permissions, user or User(uuid.uuid4(), "user", UserRoles.CLERK, "Name"), print_management)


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
                "can_payout": True,
                'is_default_payout': True,
                "data": {},
            }, {
                "payment_method_id": PAYMENT_METHOD_2,
                "name": "CARD",
                "is_default": False,
                "can_payout": False,
                'is_default_payout': False,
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
            [{"identifier": "user", "role": "clerk", "display_name": "Name"}, {"identifier": "other", "role": "clerk", "display_name": "other user"}]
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

async def undo_query(transaction_id, print_management: Optional[MockPrintManagementClient] = None, force: bool = False):
    query = f"""
        mutation {{
            undoTransaction(transactionId: "{transaction_id}", force: {str(force).lower()}) {{
                ... on Transaction {{
                    id
                    value
                    transactionType
                    timestamp
                    associatedTag
                }}
                ... on RevertInvoicePrintJobError {{
                    errorCode
                    msg
                    printJobId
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
    print_management: Optional[MockPrintManagementClient] = None,
    user: Optional[User] = None,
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
            submitPrintDocumentsJob(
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
                ... on PrintJobSuccess {{
                    id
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
                ... on GeneralError {{
                    msg
                    errorCode
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    print(query)
    print_management = print_management or MockPrintManagementClient()
    result = await schema.execute(query, context_value=_context(print_management, user=user))
    if print_management is None:
        print_management._shutdown()
    return result

async def finalize_print_job(
    print_job_id: Optional[PrintJobId] = None,
    print_management: Optional[MockPrintManagementClient] = None
):
    query = f"""
        mutation {{
            finalizePrintDocumentsJob(printJobId: "{print_job_id}") {{
                ... on TransactionList {{
                    transactions {{
                        id
                    }}
                }}
                ... on InvalidIdError {{
                    errorCode
                    msg
                    dataKind
                    invalidId
                }}
                ... on TransactionAbortedError {{
                    errorCode
                    msg
                    reason {{
                        errorCode
                        msg
                    }}
                    errorMessage
                    abortedTransactions {{
                        id
                        value
                    }}
                    undoTransactions {{
                        id
                    }}
                    paymentMethodId
                    undoPaymentMethodId
                }}
                ... on GeneralError {{
                    errorCode
                    msg
                }}
            }}
        }}
    """
    print_management = print_management or MockPrintManagementClient()
    result = await schema.execute(query, context_value=_context(print_management))
    if print_management is None:
        print_management._shutdown()
    return result

async def cancel_print_job(
    print_job_id: Optional[PrintJobId] = None,
    print_management: Optional[MockPrintManagementClient] = None
):
    query = f"""
        mutation {{
            cancelPrintDocumentsJob(printJobId: "{print_job_id}") {{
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
            }}
        }}
    """
    print_management = print_management or MockPrintManagementClient()
    result = await schema.execute(query, context_value=_context(print_management))
    if print_management is None:
        print_management._shutdown()
    return result

async def mark_print_job_as_finished(
    print_job_id: Optional[PrintJobId] = None,
    print_management: Optional[MockPrintManagementClient] = None
):
    query = f"""
        mutation {{
            markPrintDocumentsJobAsFinished(printJobId: "{print_job_id}") {{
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
            }}
        }}
    """
    print_management = print_management or MockPrintManagementClient()
    result = await schema.execute(query, context_value=_context(print_management))
    if print_management is None:
        print_management._shutdown()
    return result

async def query_own_print_jobs(
    print_management: Optional[MockPrintManagementClient] = None
):
    query = f"""
        query OwnOpenPrintJobs {{
            ownOpenPrintJobs {{
                id
                state
                created
                username
                user {{
                    identifier
                    displayName
                }}
                numPages
                documents {{
                    id
                    date
                    semester
                    languages
                    publicComment
                    numPages
                    publishedOn
                    downloadable
                    rating
                    lastUpdated
                    type
                    faculty {{
                        id
                        displayName
                    }}
                    lectures {{
                        id
                        displayName
                        validated
                        comment
                        aliases
                        availableRewards {{
                            documentType
                            language
                        }}
                    }}
                    examiners {{
                        id
                        name
                        validated
                        prename
                        institute
                        displayName
                    }}
                    internalComment
                    file
                    originalFile
                    public
                    metadata {{
                        key
                        value {{
                            json
                        }}
                        type
                    }}
                    validated
                }}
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
                    isStorno
                    serialId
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
    payment_method_str = f"""paymentMethodId: "{payment_method_id},""" if payment_method_id is not None else ""
    print_job_str = f"""paymentMethodId: "{print_job_id},""" if print_job_id is not None else ""
    query = f"""
        mutation {{
            finalizePreparedUndoTransactions(
                transactionIds: [{transaction_str}],
                {payment_method_str}
                {print_job_str}
            ) {{
                ... on FinalizePreparedUndoTransaction {{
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
            }}
        }}
    """
    print_management = print_management or MockPrintManagementClient()
    result = await schema.execute(query, context_value=_context(print_management))
    if print_management is None:
        print_management._shutdown()
    return result

async def print_job_subscription(print_job_id: PrintJobId, print_management: Optional[MockPrintManagementClient] = None):
    query = f"""
        subscription {{
            printJobState(printJobId: "{print_job_id}") {{
                state
                reason
                message
                pagesPrinted
            }}
        }}
    """
    print_management = print_management or MockPrintManagementClient()
    stream = await schema.stream(query, context_value=_context(print_management))
    async for state in stream:
        yield state
    if print_management is None:
        print_management._shutdown()

class FrontpageGeneratorMock(FrontpageGenerator):
    def __init__(self):
        self.was_used = False
        self.used_billing = False

    def create_frontpage(self, tag, output_path, billing=None) -> None:
        shutil.copyfile(MINIMAL_PDF, output_path)
        self.was_used = True
        self.used_billing = billing is not None

@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [0, 0.5])
async def test_basic_async_job(print_management: MockPrintManagementClient, timeout):
    printer = DoNothingPrinter({}, timeout=timeout)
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
    
        current_state = None
        async def job_state_listener(id):
            nonlocal current_state
            async for state in print_job_subscription(PrintJobId(id), print_management=print_management):
                current_state = state
        
        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        assert result is not None
        id = uuid.UUID(result)
        assert print_management.printing.jobs[id] is not None

        id = uuid.UUID(result)
        time.sleep(print_management.printing.job_polling_time/2)
        task = asyncio.create_task(job_state_listener(id))

        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] == "WAITING":
            await asyncio.sleep(0.1)

        assert id in print_management.printing.jobs
        assert print_management.printing.job_mapping[id] == 0
        assert print_management.printing.job_progress[id].state.to_db_str() == "processing"
        assert print_management.has_invoice(id)
        task = asyncio.create_task(job_state_listener(id))

        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] == "WAITING":
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "PROCESSING"
        current_state = None

        printer.advance_print(0, "finished")
        await asyncio.sleep(print_management.printing.job_polling_time)
        assert print_management.printing.job_progress[id].state.to_db_str() == "finished"

        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] in ["WAITING", "PROCESSING"]:
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "FINISHED"
        current_state = None

        await asyncio.sleep(print_management.printing.job_polling_time)
        assert id not in print_management.printing.job_mapping
        assert id not in print_management.printing.jobs
        assert print_management.printing.job_progress[id].state.to_db_str() == "finished"
        assert print_management.has_invoice(id)
        assert id in print_management.printing.job_results
        result = print_management.printing.job_results[id]
        assert isinstance(result, List) and len(result) == 1 and isinstance(result[0], Transaction)

        # verify that the subscription actually ended
        await asyncio.wait_for(task, timeout=print_management.printing.job_polling_time + 2)

        response = await finalize_print_job(id, print_management=print_management)
        assert response.data is not None

        assert len(unhandled_failed_print_jobs(con)) == 0
        assert len(get_prepared_undo_statements(con)) == 0

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        assert result is not None
        id = uuid.UUID(result)
        time.sleep(print_management.printing.job_polling_time/2)
        task = asyncio.create_task(job_state_listener(id))

        assert print_management.printing.jobs[id] is not None
        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] == "WAITING":
            await asyncio.sleep(0.1)

        assert print_management.printing.job_mapping[id] == 1
        assert print_management.printing.job_progress[id].state.to_db_str() == "processing"
        assert print_management.has_invoice(id)

        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] == "WAITING":
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "PROCESSING"

        printer.advance_print(1, "cancelled")
        while current_state.data['printJobState']['state'] == "PROCESSING":
            await asyncio.sleep(0.1)
        assert print_management.printing.job_progress[id].state.to_db_str() == "cancelled"
        assert current_state.data['printJobState']['state'] == "CANCELLED"
        current_state = None

        assert id not in print_management.printing.job_mapping
        assert id not in print_management.printing.jobs
        assert print_management.printing.job_progress[id].state.to_db_str() == "cancelled"
        assert print_management.has_invoice(id)
        assert id in print_management.printing.job_results
        result = print_management.printing.job_results[id]
        assert isinstance(result, TransactionAbortedError) and len(result.aborted_transactions) == 1 and len(result.undo_transactions) == 1
        assert result.aborted_transactions[0].serial_id == result.undo_transactions[0].transaction_id

        # verify that the subscription actually ended
        await asyncio.wait_for(task, timeout=print_management.printing.job_polling_time + 2)

        assert len(unhandled_failed_print_jobs(con)) == 1
        assert len(get_prepared_undo_statements(con)) == 1
        print_management._shutdown(True)

def get_prepared_undo_statements(connection: Connection) -> List[models.PreparedUndoTransactions]:
    return connection.execute(select(models.PreparedUndoTransactions)).mappings().all()

def unhandled_failed_print_jobs(connection: Connection) -> List[models.PrintJobs]:
    return connection.execute(select(models.t_unhandled_failed_print_jobs)).mappings().all()

@pytest.mark.asyncio
@pytest.mark.parametrize("fail_state", ["cancelled", "aborted"])
@pytest.mark.parametrize("timeout", [0, 0.5])
async def test_no_submit_after_failed(print_management: MockPrintManagementClient, fail_state, timeout):
    printer = DoNothingPrinter({}, timeout=timeout)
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
    }), setup_tmpdir(), database.connect() as connection:

        current_state = None
        async def job_state_listener(id):
            nonlocal current_state
            async for state in print_job_subscription(PrintJobId(id), print_management=print_management):
                current_state = state

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        assert result is not None

        assert len(get_prepared_undo_statements(connection)) == 1
        assert len(unhandled_failed_print_jobs(connection)) == 0

        id = uuid.UUID(result)
        time.sleep(print_management.printing.job_polling_time/2)
        task = asyncio.create_task(job_state_listener(id))

        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] == "WAITING":
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "PROCESSING"

        printer.advance_print(print_management.printing.job_mapping[id], fail_state)
        while current_state.data['printJobState']['state'] == "PROCESSING":
            await asyncio.sleep(0.1)
        assert print_management.printing.job_progress[id].state.to_db_str() == fail_state
        assert current_state.data['printJobState']['state'] == fail_state.upper()

        assert len(get_prepared_undo_statements(connection)) == 1
        assert len(unhandled_failed_print_jobs(connection)) == 1

        current_state = None
        await asyncio.wait_for(task, timeout=print_management.printing.job_polling_time + 2)
        assert len(connection.execute(select(models.t_unhandled_failed_print_jobs)).all()) == 1

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        assert response.data is not None
        assert response.data['submitPrintDocumentsJob']['errorCode'] == "PRINT_JOB_FORBIDDEN"
        assert "unresolved, failed print job" in response.data['submitPrintDocumentsJob']['msg']

        assert len(get_prepared_undo_statements(connection)) == 1
        assert len(unhandled_failed_print_jobs(connection)) == 1

        response = await finalize_print_job(id, print_management=print_management)
        assert response.data is not None
        assert response.errors is None
        error = response.data['finalizePrintDocumentsJob']
        assert len(error["undoTransactions"]) == 1 and len(error["abortedTransactions"]) == 1
        put = error["undoTransactions"][0]

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        assert response.data is not None
        assert response.data['submitPrintDocumentsJob']['errorCode'] == "PRINT_JOB_FORBIDDEN"
        assert "unresolved, failed print job" in response.data['submitPrintDocumentsJob']['msg']

        undo_response = (await finalize_prepared_undo_transactions([put['id']], print_management=print_management)).data['finalizePreparedUndoTransactions']
        assert len(undo_response['transactions']) == 1
        assert len(get_prepared_undo_statements(connection)) == 1
        assert len(unhandled_failed_print_jobs(connection)) == 0

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        id1 = uuid.UUID(result)
        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        id2 = uuid.UUID(result)
        
        task = asyncio.create_task(job_state_listener(id2))
        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state']  == "WAITING":
            await asyncio.sleep(0.1)
        printer.advance_print(print_management.printing.job_mapping[id1], "finished")
        printer.advance_print(print_management.printing.job_mapping[id2], fail_state)
        while current_state.data['printJobState']['state'] in ["PROCESSING"]:
            await asyncio.sleep(0.1)

        assert len(get_prepared_undo_statements(connection)) == 3
        assert len(unhandled_failed_print_jobs(connection)) == 1
        print_management._shutdown(True)

@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [0, 0.5])
async def test_cancel_print(print_management: MockPrintManagementClient, timeout):
    printer = DoNothingPrinter({}, timeout=timeout)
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
    }), setup_tmpdir(), database.connect() as connection:

        current_state = None
        async def job_state_listener(id):
            nonlocal current_state
            async for state in print_job_subscription(PrintJobId(id), print_management=print_management):
                current_state = state

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        assert result is not None

        id = uuid.UUID(result)
        time.sleep(print_management.printing.job_polling_time/2)
        task = asyncio.create_task(job_state_listener(id))

        # wait such that we can ensure the test state
        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] == "WAITING":
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "PROCESSING"

        response = await cancel_print_job(id, print_management=print_management)
        assert response.data['cancelPrintDocumentsJob'] is None
        assert response.errors is None

        while current_state.data['printJobState']['state'] == "PROCESSING":
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "CANCELLED"

        current_state = None
        await asyncio.wait_for(task, timeout=print_management.printing.job_polling_time + 2)

        assert len(get_prepared_undo_statements(connection)) == 1
        assert len(unhandled_failed_print_jobs(connection)) == 1

        response = await finalize_print_job(id, print_management=print_management)
        assert response.data is not None
        assert response.errors is None
        error = response.data['finalizePrintDocumentsJob']
        assert len(error["undoTransactions"]) == 1 and len(error["abortedTransactions"]) == 1
        put = error["undoTransactions"][0]

        undo_response = (await finalize_prepared_undo_transactions([put['id']], print_management=print_management)).data['finalizePreparedUndoTransactions']
        assert len(undo_response['transactions']) == 1
        assert len(get_prepared_undo_statements(connection)) == 1
        assert len(unhandled_failed_print_jobs(connection)) == 0

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        id1 = uuid.UUID(result)
        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        id2 = uuid.UUID(result)
        
        task = asyncio.create_task(job_state_listener(id2))
        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] != "PROCESSING":
            await asyncio.sleep(0.1)

        printer.advance_print(print_management.printing.job_mapping[id1], "finished")
        printer.advance_print(print_management.printing.job_mapping[id2], "cancelled")
        while current_state.data['printJobState']['state'] == "PROCESSING":
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "CANCELLED"

        assert len(get_prepared_undo_statements(connection)) == 3
        assert len(unhandled_failed_print_jobs(connection)) == 1
        await asyncio.wait_for(task, timeout=print_management.printing.job_polling_time + 2)
        print_management._shutdown(True)

@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [0, 0.5])
async def test_mark_finished(print_management: MockPrintManagementClient, timeout):
    printer = DoNothingPrinter({}, timeout=timeout)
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
    }), setup_tmpdir(), database.connect() as connection:

        current_state = None
        async def job_state_listener(id):
            nonlocal current_state
            async for state in print_job_subscription(PrintJobId(id), print_management=print_management):
                current_state = state

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        assert result is not None

        id0 = uuid.UUID(result)
        time.sleep(print_management.printing.job_polling_time/2)
        task = asyncio.create_task(job_state_listener(id0))

        # wait such that we can ensure the test state
        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] == "WAITING":
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "PROCESSING"

        response = await mark_print_job_as_finished(id0, print_management=print_management)
        assert response.data['markPrintDocumentsJobAsFinished'] is None
        assert response.errors is None

        while current_state.data['printJobState']['state'] == "PROCESSING":
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "FINISHED"
        response = await mark_print_job_as_finished(id0, print_management=print_management)
        assert response.data['markPrintDocumentsJobAsFinished']['errorCode'] == "PRINT_JOB_ALREADY_FINISHED"

        current_state = None
        await asyncio.wait_for(task, timeout=print_management.printing.job_polling_time + 2)

        assert len(get_prepared_undo_statements(connection)) == 1
        assert len(unhandled_failed_print_jobs(connection)) == 0

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        id1 = uuid.UUID(result)
        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        id2 = uuid.UUID(result)
        
        task = asyncio.create_task(job_state_listener(id2))
        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] != "PROCESSING":
            await asyncio.sleep(0.1)

        response = await finalize_print_job(id0, print_management=print_management)
        assert response.data is not None
        assert response.errors is None
        data = response.data['finalizePrintDocumentsJob']['transactions']
        assert len(data) == 1

        printer.advance_print(print_management.printing.job_mapping[id1], "finished")
        printer.advance_print(print_management.printing.job_mapping[id2], "cancelled")
        while current_state.data['printJobState']['state'] == "PROCESSING":
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "CANCELLED"

        assert len(get_prepared_undo_statements(connection)) == 2
        assert len(unhandled_failed_print_jobs(connection)) == 1
        await asyncio.wait_for(task, timeout=print_management.printing.job_polling_time + 2)

@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [0, 0.5])
async def test_own_print_jobs(print_management: MockPrintManagementClient, timeout):
    printer = DoNothingPrinter({}, timeout=timeout)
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
    }), setup_tmpdir(), database.connect() as connection:

        current_state = None
        async def job_state_listener(id):
            nonlocal current_state
            async for state in print_job_subscription(PrintJobId(id), print_management=print_management):
                current_state = state

        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        assert result is not None
        
        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management, user=User(uuid.uuid4(), "other", UserRoles.CLERK, "other user")
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        assert result is not None
        response = await print_query(
            [DOCUMENT_0], [], Money(Decimal("0.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        assert result is not None
        id0 = uuid.UUID(result)

        time.sleep(print_management.printing.job_polling_time/2)
        task = asyncio.create_task(job_state_listener(id0))

        response = await query_own_print_jobs(print_management=print_management)
        own_open_prints = response.data['ownOpenPrintJobs']
        assert len(own_open_prints) == 2

        # wait such that we can ensure the test state
        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] == "WAITING":
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "PROCESSING"
        printer.advance_print(print_management.printing.job_mapping[id0], "finished")
        while current_state.data['printJobState']['state'] == "PROCESSING":
            await asyncio.sleep(0.1)

        response = await query_own_print_jobs(print_management=print_management)
        own_open_prints = response.data['ownOpenPrintJobs']
        assert len(own_open_prints) == 1
        await asyncio.wait_for(task, timeout=print_management.printing.job_polling_time + 2)
        print_management._shutdown(True)

@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [0, 0.5])
async def test_no_invoice_after_partial_undo(print_management: MockPrintManagementClient, timeout):
    printer = DoNothingPrinter({}, timeout=timeout)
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
    }), setup_tmpdir(), database.connect() as connection:

        current_state = None
        async def job_state_listener(id):
            nonlocal current_state
            async for state in print_job_subscription(PrintJobId(id), print_management=print_management):
                current_state = state

        response = await print_query(
            [DOCUMENT_0], [[LECTURE_0]], Money(Decimal("5.1")), print_frontpage=False, print_management=print_management
        )
        result = response.data["submitPrintDocumentsJob"]['id']
        assert result is not None

        assert len(get_prepared_undo_statements(connection)) == 2
        assert len(unhandled_failed_print_jobs(connection)) == 0

        id = uuid.UUID(result)
        time.sleep(print_management.printing.job_polling_time/2)
        task = asyncio.create_task(job_state_listener(id))

        while current_state == None or current_state.data['printJobState'] is None or current_state.data['printJobState']['state'] == "WAITING":
            await asyncio.sleep(0.1)
        assert current_state.data['printJobState']['state'] == "PROCESSING"

        printer.advance_print(print_management.printing.job_mapping[id], "aborted")
        while current_state.data['printJobState']['state'] == "PROCESSING":
            await asyncio.sleep(0.1)
        assert print_management.printing.job_progress[id].state.to_db_str() == "aborted"
        assert current_state.data['printJobState']['state'] == "ABORTED"

        assert len(get_prepared_undo_statements(connection)) == 2
        assert len(unhandled_failed_print_jobs(connection)) == 1

        current_state = None
        await asyncio.wait_for(task, timeout=print_management.printing.job_polling_time + 2)
        assert len(connection.execute(select(models.t_unhandled_failed_print_jobs)).all()) == 1

        assert len(get_prepared_undo_statements(connection)) == 2
        assert len(unhandled_failed_print_jobs(connection)) == 1

        response = await finalize_print_job(id, print_management=print_management)
        assert response.data is not None
        assert response.errors is None
        error = response.data['finalizePrintDocumentsJob']
        assert len(error["undoTransactions"]) == 2 and len(error["abortedTransactions"]) == 2
        transaction = error["abortedTransactions"][0]
        assert transaction['value'] == Money(Decimal("0.1")).serialize()

        response = await undo_query(transaction["id"], print_management=print_management)
        assert response.data is not None
        assert response.errors is None
        assert response.data["undoTransaction"]["errorCode"] == "REVERT_INVOICE_PREFERRED"
        assert response.data["undoTransaction"]["printJobId"] == str(id)
        assert print_management.has_invoice(id)

        response = await undo_query(transaction["id"], force=True, print_management=print_management)
        assert response.data is not None
        assert response.errors is None
        
        assert response.data["undoTransaction"]["value"] == Money(Decimal("-0.1")).serialize()
        assert not print_management.has_invoice(id)
        
        print_management._shutdown(True)