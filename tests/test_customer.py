import datetime
import uuid
import shutil
import pytest
import os
import pikepdf
import time
from typing import Optional, List, Tuple
from starlette.testclient import TestClient
from strawberry.asgi.test import GraphQLTestClient
from importlib import resources

from decimal import Decimal
from contextlib import contextmanager
from tests.utils.general import tempdir
from sqlalchemy import insert, select
from squeak_api import cfg, database, models
from squeak_api.auth import UserRoles
from squeak_api.auth_providers.simple import EmptyUserAuthProvider, EmptyAuthProvider
from squeak_api.context import GQLContext, GraphQLWithContext
from squeak_api.database import (deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, examiners,
                                 faculties, lectures, order_document, orders,
                                 printers, accounting_position_payment_method, 
                                 accounting_positions, payment_methods, printer_accounting_position)
from squeak_api.files import ORIGINAL, PREVIEW, PROCESSED
from squeak_api.printing.simple import DoNothingPrinter
from squeak_api.error import DataKind
from squeak_api.order import OrderState
from squeak_api.permission import Permission
from squeak_api.auth import User, User
from squeak_api.scalars import (AccountingPositionId, DocumentId, LectureId, PrinterId,
                                UploadId, PaymentMethodId, Money, DepositId, UserId)
from tests.test_db import (create_deposit, create_document, create_examiner,
                           create_lecture, create_order, setup_db)
from .schematest import schema
from .utils.auth import context_with_permissions
from .utils.config import override_config
from .utils.print_management import MockPrintManagementClient

MINIMAL_PDF = os.path.abspath(f"{__package__}/resources/minimal.pdf")
DOCUMENT_0 = uuid.uuid4()
DOCUMENT_1 = uuid.uuid4()
FACULTY_0 = uuid.uuid4()
FACULTY_1 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
ORDER_0 = uuid.uuid4()
ORDER_1 = uuid.uuid4()
ORDER_2 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()
USER_0 = uuid.uuid4()
USER_1 = uuid.uuid4()
USER_2 = uuid.uuid4()
USER_3 = uuid.uuid4()
PRINTER = uuid.uuid4()
ACCOUNTING_POSITION = uuid.uuid4()
PAYMENT_METHOD = uuid.uuid4()
TEST_FOLDER = "documents"

user = User(USER_3, "user", UserRoles.CLERK, "Name")

_all_permissions = [p for p in Permission.__members__.values()]

@pytest.fixture
def print_management():
    yield MockPrintManagementClient()

def _context(user: Optional[User] = user, provider: Optional[str] = None, print_management: Optional[MockPrintManagementClient] = None):
    return context_with_permissions(_all_permissions, user, print_management, provider)

_upload_fields = """
    id
    tag
    state
    depositAvailable
    rewardAvailable
    rewardValue
    assignedUser {
        identifier
        displayName
    }
    deposit {
        id
    }
    document {
        id
        date
        semester
        languages
        public
        publishedOn
        downloadable
        type
        numPages
        faculty {
            id
        }
        examiners {
            id
        }
        lectures {
            id
        }
        metadata {
            key
            value {
                json
            }
        }
    }
"""




def _order_result(resolve_document_fields=False):
    document_fields = ""
    if resolve_document_fields:
        document_fields = """
            lectures {
                id
                aliases
                availableRewards
                faculty {
                    id
                }
            }
            examiners {
                id
            }
        """

    return f"""
    ... on Order {{
        id
        tag
        state
        lastUpdated
        documents {{
            id
            {document_fields}
        }}
        lectures {{
            id
            faculty {{
                id
            }}
        }}
        examiners {{
            id
        }}
    }}
    ... on InvalidIdError {{
        errorCode
        dataKind
        invalidId
    }}
    ... on Error {{
        errorCode
    }}
"""

def print_query(
    user_id: UserId,
    documents: List[DocumentId],
    deposits: List[List[LectureId]],
    total_price: Money,
    tag="abc",
    printer_id: PrinterId = PRINTER,
    accounting_position_id: AccountingPositionId = ACCOUNTING_POSITION,
    paymend_method_id: PaymentMethodId = PAYMENT_METHOD,
    donation: Money = Money(Decimal(0)),
    returned_deposits: List[Tuple[DepositId, UploadId]] = [],
    rewards: List[UploadId] = [],
    print_frontpage: bool = True,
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
    return f"""
        mutation {{
            printDocuments(
                documentIds: [{document_str}],
                deposits: [{deposit_str}],
                tag: "{tag}",
                totalPrice: "{total_price.serialize()}",
                printerId: "{printer_id}",
                accountingPositionId: "{accounting_position_id}",
                paymentMethodId: "{paymend_method_id}",
                userId: "{user_id}",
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
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """

@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_orders")
def setup_data():
    with database.connect() as con:
        con.execute((
            insert(models.Users)
            .values(
                [
                    { "user_id": USER_0, "role": "clerk", "identifier": "customer0", "display_name": None },
                    { "user_id": USER_1, "role": "clerk", "identifier": "customer1", "display_name": None },
                    { "user_id": USER_2, "role": "clerk", "identifier": "customer2", "display_name": None },
                    { "user_id": USER_3, "role": "clerk", "identifier": "user", "display_name": "Name"}
                ]
            )
        ))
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
                "data": {},
            }],
        )
        con.execute(
            payment_methods.insert(),
            [{
                "payment_method_id": PAYMENT_METHOD,
                "name": "PAY",
                "is_default": True,
                "data": {},
            }],
        )
        con.execute(
            accounting_position_payment_method.insert(),
            [{
                "accounting_position_id": ACCOUNTING_POSITION,
                "payment_method_id": PAYMENT_METHOD,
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
            [create_document(DOCUMENT_0), create_document(DOCUMENT_1)],
        )
        con.execute(
            orders.insert(),
            [
                create_order(ORDER_0, "test", user_id=USER_0),
                create_order(
                    ORDER_1,
                    None,
                    created=datetime.datetime.now()
                    - datetime.timedelta(days=1),
                    last_updated=datetime.datetime.now()
                    - datetime.timedelta(days=1),
                    user_id=USER_0
                ),
                create_order(ORDER_2, None, user_id=USER_1),
            ],
        )
        con.execute(
            deposits.insert(),
            [create_deposit(DEPOSIT_0, ORDER_2)]
        )
        con.execute(
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_1},
            ],
        )
        con.execute(
            document_examiner.insert(),
            [
                {"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_1, "examiner_id": EXAMINER_1},
            ],
        )
        con.execute(
            order_document.insert(),
            [
                {"order_id": ORDER_0, "document_id": DOCUMENT_0},
                {"order_id": ORDER_1, "document_id": DOCUMENT_1},
                {"order_id": ORDER_2, "document_id": DOCUMENT_0},
            ],
        )
        con.execute(
            deposit_lecture.insert(),
            [{"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_0}],
        )
        con.execute(
            models.t_user_deposit_mapping.insert(),
            [{"deposit_id": DEPOSIT_0, "user_id": USER_1}],
        )
        con.commit()


@contextmanager
def setup_tmpdir():
    with tempdir() as tmpdir:
        with open(MINIMAL_PDF, "rb") as file:
            content = file.read()
            cfg.files.file_handler.set_file(DOCUMENT_0, content)
            cfg.files.file_handler.set_file(DOCUMENT_1, content)
        yield tmpdir



@pytest.mark.asyncio
async def create_order_query(tag, documents, customer: str):
    document_str = ", ".join([f'"{doc}"' for doc in documents])
    query = f"""
        mutation {{
            createOrder(tag: {tag}, documentIds: [{document_str}], userId: "{USER_2}") {{
               {_order_result()}
            }}
        }}
    """
    return await schema.execute(query, context_value=_context(customer))

class GQLTestApplication(GraphQLWithContext):
    async def get_context(self, request, response) -> GQLContext:
        all_permissions = [p for p in Permission.__members__.values()]
        return context_with_permissions(all_permissions)


application = GQLTestApplication(schema)

@pytest.fixture()
def graphql_client():
    yield GraphQLTestClient(TestClient(application))


@contextmanager
def setup_config(setup_file: bool = False):
    with tempdir() as tmpdir:
        # write config
        with open(os.path.join(tmpdir, "config.cfg"), "w") as f, (
            resources.files(
                f"{__package__}.config"
            ).joinpath("test_uploads.cfg")
        ).open("r") as config:
            shutil.copyfileobj(config, f)
        cfg.initialize("squeak_api", "config.cfg")
        if setup_file:
            with open(MINIMAL_PDF, 'rb') as file:
                data = file.read()
                for doc in [DOCUMENT_0, DOCUMENT_1]:
                    cfg.files.file_handler.set_file(doc, data)
                    cfg.files.file_handler.set_file(doc, data, ORIGINAL)
        yield tmpdir

def upload_query_by_tag(
    graphql_client,
    lectures,
    examiners,
    user_id: UserId,
    language="de",
    tag="abc",
    type="ORAL_EXAM",
    written_exam_data=None,
    filepath=MINIMAL_PDF,
    metadata=None,
    assert_no_errors=True,
):
    lecture_str = ", ".join([f'"{lec}"' for lec in lectures])
    examiner_str = ", ".join([f'"{ex}"' for ex in examiners])
    written_exam_data_str = ""
    if written_exam_data:
        written_exam_data_str = f"writtenExamData: {written_exam_data},"
    metadata_str = ""
    if metadata:
        metadata_str = f"metadata: {metadata},"

    query = f"""
        mutation($file: Upload!) {{
            createUploadForTag(tag: "{tag}", data: {{
                date: "2022-01-01",
                semester: "WS 2021",
                languages: ["{language}"],
                type: {type},
                lectureIds: [{lecture_str}],
                examinerIds: [{examiner_str}],
                {written_exam_data_str}
                {metadata_str}
            }}, file: $file, userId: "{user_id}") {{
                ... on DocumentUpload {{
                    {_upload_fields}
                }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
                ... on FileTooLargeError {{
                    errorCode
                    maximumFileSize
                }}
                ... on StringTooLargeError {{
                    errorCode
                    maximumNumChars
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    result= graphql_client.query(
        query=query,
        variables={"file": None},
        files={"file": open(filepath, "rb")},
        assert_no_errors=False,
    )
    print(result)
    return result

def _delete_upload_query(graphql_client, id):
    query = f"""
        mutation {{
            deleteUpload(uploadId: "{id}") {{
                ... on DocumentUpload {{
                    {_upload_fields}
                }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
        """
    return graphql_client.query(query=query)

def _file_exists(document_id=None, suffix=PROCESSED, pages=None) -> bool:
    if not os.path.exists(TEST_FOLDER):
        return False
    if document_id is None:
        return len(os.listdir(TEST_FOLDER)) > 0

    try:
        with cfg.files.file_handler.get_file(document_id, suffix) as file:
            if pages is not None:
                with pikepdf.open(file) as pdf:
                    return len(pdf.pages) == pages
            return True
    except FileNotFoundError:
        return False

@pytest.mark.asyncio
async def test_create_delete_order_basic():
    with override_config({
        "auth.providers": { "test": {  }},
    }):
        customer = User(USER_2, "customer", UserRoles.CUSTOMER, None)
        query = f"""
            query {{
                ownOrders {{
                    totalAvailable
                    results {{
                        tag
                        id
                    }}
                }}
            }}
        """
        result = (await schema.execute(query, context_value=_context(customer, "test"))).data['ownOrders']
        assert result['totalAvailable'] == 0
        assert len(result['results']) == 0
        await create_order_query('"abc"', [DOCUMENT_0], USER_2)
        result = (await schema.execute(query, context_value=_context(customer, "test"))).data['ownOrders']
        assert result['totalAvailable'] == 1
        assert len(result['results']) == 1
        assert result['results'][0]['tag'] == 'abc'

        mutation = f"""
            mutation {{
                deleteOwnOrder(orderId: "{str(result['results'][0]['id'])}") {{
                   {_order_result()}
                }}
            }}
        """
        await schema.execute(mutation, context_value=context_with_permissions([Permission.DELETE_OWN_ORDERS], customer, "test"))
        result = (await schema.execute(query, context_value=_context(customer, "test"))).data['ownOrders']
        assert len(result['results']) == 0

@pytest.mark.asyncio
async def test_print_with_customer(print_management: MockPrintManagementClient):
    customer = User(USER_2, "customer", UserRoles.CUSTOMER, None)
    customer_print_history_query = """
        query {
            ownOrderHistory(filters: []) {
                totalAvailable
                results {
                    id
                    pages
                    boughtOn
                    tag
                    semester
                    documentId
                    lectures
                    examiners
                }
            }
        }
    """
    customer_deposits_query = """
        query {
            ownDeposits {
                id
                tag
                created
                value
                comment
            }
        }
    """
    printer = DoNothingPrinter({})
    with override_config({
        "auth.providers": { "test": {  }},
        "pricing.price.per_page": Money(Decimal("0.1")),
        "pricing.price.per_oral_exam_deposit": Money(Decimal(5)),
        "printing.printer_connection": printer,
    }), setup_tmpdir():
        response = (await schema.execute(customer_print_history_query, context_value=_context(customer, "test"))).data['ownOrderHistory']
        assert response['totalAvailable'] == 0
        assert len(response['results']) == 0
        response = (await schema.execute(customer_deposits_query, context_value=_context(customer, "test"))).data['ownDeposits']
        assert len(response) == 0
        response = (await schema.execute(
            print_query(
                USER_2,
                [DOCUMENT_0], 
                [[LECTURE_0]], 
                Money(Decimal("5.1")), 
                print_frontpage=False,
            ),
            context_value=_context(print_management=print_management)
        ))
        assert response.data['printDocuments'] != None
        assert response.errors == None

        response = (await schema.execute(customer_print_history_query, context_value=_context(customer, "test"))).data['ownOrderHistory']
        assert response['totalAvailable'] == 1
        assert len(response['results']) == 1
        assert response['results'][0]['lectures'] == ["GBI"]
        assert response['results'][0]['examiners'] == ["Prof. X"]
        response = (await schema.execute(customer_deposits_query, context_value=_context(customer, "test"))).data['ownDeposits']
        assert len(response) == 1

@pytest.mark.asyncio
async def test_upload_basic(graphql_client):
    customer = User(USER_2, "customer", UserRoles.CUSTOMER, None)
    own_uploads_query = """
        query OwnUploads {
            ownUploads {
                id
                tag
            }
        }
    """
    with setup_config():
        with override_config({
            "auth.providers": { "test": {  }},
        }):
            response = (await schema.execute(own_uploads_query, context_value=_context(customer, "test"))).data['ownUploads']
            assert len(response) == 0
            response = upload_query_by_tag(
                graphql_client, [LECTURE_0], [EXAMINER_0], user_id=USER_2, tag=""
            )
            error = response.data["createUploadForTag"]
            assert error["errorCode"] == "EMPTY_TAG"
            assert not _file_exists()
            response = (await schema.execute(own_uploads_query, context_value=_context(customer, "test"))).data['ownUploads']
            assert len(response) == 0

            response = upload_query_by_tag(
                graphql_client, [LECTURE_0], [EXAMINER_0], user_id=USER_2
            )
            result = response.data["createUploadForTag"]
            assert result["tag"] == "abc"
            assert result["depositAvailable"] is True
            assert result["document"]["type"] == "ORAL_EXAM"
            assert result["document"]["public"] is False
            assert result["document"]["downloadable"] is False
            assert _file_exists(result["document"]["id"])
            assert _file_exists(result["document"]["id"], ORIGINAL)
            upload_id = result['id']

            response = (await schema.execute(own_uploads_query, context_value=_context(customer, "test"))).data['ownUploads']
            assert len(response) == 1
            assert response[0]['id'] == upload_id

            result = _delete_upload_query(graphql_client, upload_id)
            response = (await schema.execute(own_uploads_query, context_value=_context(customer, "test"))).data['ownUploads']
            assert len(response) == 0

def get_last_login(identifier: str):
    with database.connect() as connection:
        stmt = (
            select(models.Users.last_login)
            .select_from(models.Users)
            .where(models.Users.identifier == identifier)
        )
        return connection.execute(stmt).scalar_one()

@pytest.mark.asyncio
async def test_repeated_login():
    with override_config({
        "auth.providers": { "test": { 
            "provider": EmptyUserAuthProvider({}, role=UserRoles.CLERK), 
            "token_expiry": 30 }},
        "auth.default_permissions": {Permission.QUERY_DOCUMENTS}
    }):
        new_login = """
            mutation {
                login(username: "new", password: "1234", provider: "test") {
                    ... on Credentials {
                        user {
                            identifier
                            displayName
                        }
                    }
                    ... on Error { errorCode }
                }
            }
        """
        result = schema.execute_sync(new_login, context_value=_context()).data
        assert result['login']['user']['identifier'] == "new"
        assert result['login']['user'].get("username") == None
        assert result['login']['user'].get('displayName') == None
        first_login = get_last_login("new")

        time.sleep(1)

        result = schema.execute_sync(new_login, context_value=_context()).data
        assert result['login']['user']['identifier'] == "new"
        second_login = get_last_login("new")

        assert first_login < second_login
        
