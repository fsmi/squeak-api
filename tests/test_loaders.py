import uuid
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
import strawberry
from strawberry.schema.config import StrawberryConfig
from strawberry.types import Info

from squeak_api import Money, database
from squeak_api.accounting import (AccountingPosition, Transaction,
                                   TransactionType)
from squeak_api.accounting.cash_register.dummy import DummyProvider
from squeak_api.accounting.operations import record_transaction
from squeak_api.auth import Actor, UserData
from squeak_api.config import RoundingMode
from squeak_api.context import GQLContext
from squeak_api.database import (accounting_positions, billing_points,
                                 deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, exam_requests,
                                 examiners, faculties, lecture_alias, lectures,
                                 order_document, orders, payment_methods,
                                 transactions, uploads, users)
from squeak_api.document import (Document, DocumentType, Examiner, Faculty,
                                 Lecture, OralExam, WrittenExam)
from squeak_api.error import UserError
from squeak_api.loaders import (calculate_num_documents_and_pages_of_order,
                                load_accounting_position_of_transaction,
                                load_aliases_of_lecture,
                                load_billing_points_of_accounting_position,
                                load_deposit_of_upload,
                                load_document_of_request,
                                load_document_of_upload,
                                load_documents_of_order,
                                load_examiners_of_document,
                                load_examiners_of_order,
                                load_faculty_of_lecture,
                                load_lectures_of_deposit,
                                load_lectures_of_document,
                                load_lectures_of_order,
                                load_user_data_from_username)
from squeak_api.metadata_handling.no_metadata import NoMetadata
from squeak_api.metadata_typing import MetaDefinition, parse_meta_type
from squeak_api.order import (Deposit, DocumentUpload, ExamRequest, Order,
                              OrderState, RequestState, UploadState)
from squeak_api.permission import Permission
from squeak_api.scalars import DocumentId, scalar_map

from .test_db import (create_billing_point, create_deposit, create_document,
                      create_examiner, create_lecture, create_order,
                      create_request, create_transaction, create_upload,
                      setup_db)
from .utils.auth import context_with_permissions
from .utils.config import override_config

FACULTY_0 = uuid.uuid4()
FACULTY_1 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
LECTURE_2 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
DOCUMENT_0 = uuid.uuid4()
DOCUMENT_1 = uuid.uuid4()
DOCUMENT_2 = uuid.uuid4()
DOCUMENT_3 = uuid.uuid4()
ORDER_0 = uuid.uuid4()
ORDER_1 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()
DEPOSIT_1 = uuid.uuid4()
UPLOAD_0 = uuid.uuid4()
UPLOAD_1 = uuid.uuid4()
REQUEST_0 = uuid.uuid4()
REQUEST_1 = uuid.uuid4()
ACC_POS_0 = uuid.uuid4()
ACC_POS_1 = uuid.uuid4()
PAY_METH_0 = uuid.uuid4()
PAY_METH_1 = uuid.uuid4()
BP_0 = uuid.uuid4()
BP_1 = uuid.uuid4()
ORDER_X = uuid.uuid4()


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_loaders")
def setup_data():
    with database.connect() as con:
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
                create_lecture(LECTURE_1, "Algo", FACULTY_0, False),
                create_lecture(LECTURE_2, "LA", FACULTY_1),
            ],
        )
        con.execute(
            examiners.insert(),
            [
                create_examiner(EXAMINER_0, "Prof. X"),
                create_examiner(EXAMINER_1, "Dr. Y", False),
            ],
        )
        con.execute(
            documents.insert(),
            [
                create_document(DOCUMENT_0, num_pages=3),
                create_document(
                    DOCUMENT_1,
                    languages=["de", "en"],
                    internal_comment="not published",
                    published_on=None,
                    num_pages=1,
                ),
                create_document(
                    DOCUMENT_2,
                    document_type="oral",
                    num_pages=10,
                    data={},
                    published_on=None,
                    metadata={"test_key": ('"abc"', 0)},
                ),
                create_document(DOCUMENT_3),
            ],
        )
        con.execute(
            orders.insert(),
            [
                create_order(ORDER_0, "a", OrderState.PENDING),
                create_order(ORDER_1, "b", OrderState.PRINTED),
                create_order(ORDER_X, "c", OrderState.PENDING),
            ],
        )
        con.execute(
            deposits.insert(),
            [
                create_deposit(DEPOSIT_0, ORDER_0),
                create_deposit(DEPOSIT_1, None),
            ],
        )
        con.execute(
            uploads.insert(),
            [
                create_upload(UPLOAD_0, DOCUMENT_0),
                create_upload(UPLOAD_1, DOCUMENT_2, DEPOSIT_0),
            ],
        )
        con.execute(
            exam_requests.insert(),
            [
                create_request(REQUEST_0, DOCUMENT_1),
                create_request(REQUEST_1, DOCUMENT_3),
            ],
        )
        con.execute(
            accounting_positions.insert(),
            [
                {
                    "accounting_position_id": ACC_POS_0,
                    "name": "A0",
                    "data": {}
                },
                {
                    "accounting_position_id": ACC_POS_1,
                    "name": "A1",
                    "data": {}
                },
            ],
        )
        con.execute(
            payment_methods.insert(),
            [
                {
                    "payment_method_id": PAY_METH_0,
                    "name": "PAY0",
                    "is_default": True,
                    "data": {}
                },
                {
                    "payment_method_id": PAY_METH_1,
                    "name": "PAY1",
                    "is_default": False,
                    "data": {}
                }
            ],
        )
        con.execute(
            transactions.insert(),
            [
                create_transaction(ACC_POS_0, PAY_METH_0),
                create_transaction(ACC_POS_1, PAY_METH_1),
            ],
        )
        con.execute(
            billing_points.insert(),
            [
                create_billing_point(BP_0, ACC_POS_0),
                create_billing_point(BP_1, ACC_POS_0),
            ],
        )
        con.execute(
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_2, "lecture_id": LECTURE_2},
                {"document_id": DOCUMENT_3, "lecture_id": LECTURE_0},
            ],
        )
        con.execute(
            document_examiner.insert(),
            [
                {"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_1, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_1},
                {"document_id": DOCUMENT_3, "examiner_id": EXAMINER_0},
            ],
        )
        con.execute(
            lecture_alias.insert(),
            [
                {"lecture_id": LECTURE_0, "alias": "Grundbegriffe"},
                {"lecture_id": LECTURE_2, "alias": "LA I"},
                {"lecture_id": LECTURE_2, "alias": "Lineare Algebra"},
            ],
        )
        con.execute(
            order_document.insert(),
            [
                {"order_id": ORDER_0, "document_id": DOCUMENT_0},
                {"order_id": ORDER_0, "document_id": DOCUMENT_1},
                {"order_id": ORDER_0, "document_id": DOCUMENT_2},
                {"order_id": ORDER_1, "document_id": DOCUMENT_0},
                {"order_id": ORDER_X, "document_id": DOCUMENT_0},
            ],
        )
        con.execute(
            deposit_lecture.insert(),
            [
                {"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_0},
                {"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_1},
                {"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_2},
                {"deposit_id": DEPOSIT_1, "lecture_id": LECTURE_0},
            ],
        )
        con.execute(
            users.insert(),
            [
                {"identifier": "user1", "role": "clerk", "display_name": "User 1"},
                {"identifier": "user2", "role": "clerk", "display_name": "User 2"},
            ],
        )
        con.commit()


@contextmanager
def setup_metadata_def(second_key=False):
    class MetadataTestHandler(NoMetadata):
        def parameter_definitions(self):
            defs = [
                MetaDefinition(
                    "test_key",
                    False,
                    parse_meta_type("Tuple[str, int]"),
                    "just a test",
                ),
                MetaDefinition("optional", True, parse_meta_type("str"), "opt")
            ]
            if second_key:
                defs.append(MetaDefinition(
                    "other_key", False, parse_meta_type("str"), "one more"
                ))
            return {DocumentType.ORAL_EXAM: defs}

    with override_config(
        "documents.metadata_handler", MetadataTestHandler({})
    ):
        yield


@pytest.mark.asyncio
async def test_load_lectures_of_document():
    gbi = Lecture(LECTURE_0, "GBI", True, None)
    algo = Lecture(LECTURE_1, "Algo", False, None)
    la = Lecture(LECTURE_2, "LA", True, None)

    lecture_list = await load_lectures_of_document(
        [DOCUMENT_0, DOCUMENT_1, DOCUMENT_2]
    )
    assert len(lecture_list) == 3
    assert lecture_list[0] == [gbi]
    assert lecture_list[1] == [gbi, algo]
    assert lecture_list[2] == [la]

    lecture_list = await load_lectures_of_document([DOCUMENT_1])
    assert len(lecture_list) == 1
    assert lecture_list[0] == [gbi, algo]


@pytest.mark.asyncio
async def test_load_examiners_of_document():
    prof_x = Examiner(EXAMINER_0, "Prof. X", True)
    dr_y = Examiner(EXAMINER_1, "Dr. Y", False)

    examiner_list = await load_examiners_of_document(
        [DOCUMENT_0, DOCUMENT_1, DOCUMENT_2]
    )
    assert len(examiner_list) == 3
    assert examiner_list[0] == [prof_x]
    assert examiner_list[1] == [prof_x]
    assert examiner_list[2] == [prof_x, dr_y]

    examiner_list = await load_examiners_of_document([DOCUMENT_2])
    assert len(examiner_list) == 1
    assert examiner_list[0] == [prof_x, dr_y]


@pytest.mark.asyncio
async def test_load_aliases_of_document():
    alias_list = await load_aliases_of_lecture(
        [LECTURE_0, LECTURE_1, LECTURE_2]
    )
    assert len(alias_list) == 3
    assert alias_list[0] == ["Grundbegriffe"]
    assert alias_list[1] == []
    assert alias_list[2] == ["LA I", "Lineare Algebra"]

    alias_list = await load_aliases_of_lecture([LECTURE_2])
    assert len(alias_list) == 1
    assert alias_list[0] == ["LA I", "Lineare Algebra"]


@pytest.mark.asyncio
async def test_load_faculty_of_lecture():
    faculty_list = await load_faculty_of_lecture(
        [LECTURE_0, LECTURE_1, LECTURE_2]
    )
    assert len(faculty_list) == 3
    assert faculty_list[0] == Faculty(FACULTY_0, "Info")
    assert faculty_list[1] == Faculty(FACULTY_0, "Info")
    assert faculty_list[2] == Faculty(FACULTY_1, "Mathe")

    faculty_list = await load_faculty_of_lecture([LECTURE_1])
    assert len(faculty_list) == 1
    assert faculty_list[0] == Faculty(FACULTY_0, "Info")


@pytest.mark.asyncio
async def test_load_lectures_of_order():
    gbi = Lecture(LECTURE_0, "GBI", True, None)
    algo = Lecture(LECTURE_1, "Algo", False, None)
    la = Lecture(LECTURE_2, "LA", True, None)

    lecture_list = await load_lectures_of_order([ORDER_1, ORDER_0])
    assert len(lecture_list) == 2
    assert lecture_list[0] == [gbi]
    assert len(lecture_list[1]) == 3
    assert (
        gbi in lecture_list[1]
        and algo in lecture_list[1]
        and la in lecture_list[1]
    )

    lecture_list = await load_lectures_of_order([ORDER_1])
    assert len(lecture_list) == 1
    assert lecture_list[0] == [gbi]


@pytest.mark.asyncio
async def test_load_examiners_of_order():
    prof_x = Examiner(EXAMINER_0, "Prof. X", True)
    dr_y = Examiner(EXAMINER_1, "Dr. Y", False)

    examiner_list = await load_examiners_of_order([ORDER_1, ORDER_0])
    assert len(examiner_list) == 2
    assert examiner_list[0] == [prof_x]
    assert len(examiner_list[1]) == 2
    assert prof_x in examiner_list[1] and dr_y in examiner_list[1]

    examiner_list = await load_examiners_of_order([ORDER_1])
    assert len(examiner_list) == 1
    assert examiner_list[0] == [prof_x]


@pytest.mark.asyncio
async def test_load_lectures_of_deposit():
    gbi = Lecture(LECTURE_0, "GBI", True, None)
    algo = Lecture(LECTURE_1, "Algo", False, None)
    la = Lecture(LECTURE_2, "LA", True, None)

    lecture_list = await load_lectures_of_deposit([DEPOSIT_0, DEPOSIT_1])
    assert len(lecture_list) == 2
    assert lecture_list[0] == [gbi, algo, la]
    assert lecture_list[1] == [gbi]

    lecture_list = await load_lectures_of_deposit([DEPOSIT_1])
    assert len(lecture_list) == 1
    assert lecture_list[0] == [gbi]


@pytest.mark.asyncio
async def test_load_documents_of_order():
    with setup_metadata_def():
        document_list = await load_documents_of_order([ORDER_0, ORDER_1])
        assert len(document_list) == 2

        entry_0 = document_list[0]
        assert len(entry_0) == 3
        assert entry_0[0].id == DOCUMENT_0
        assert entry_0[1].id == DOCUMENT_1
        assert entry_0[2].id == DOCUMENT_2

        entry_1 = document_list[1]
        assert len(entry_1) == 1
        assert entry_1[0].id == DOCUMENT_0


@pytest.mark.asyncio
async def test_load_num_documents_and_pages_of_order():
    result_list = await calculate_num_documents_and_pages_of_order(
        [ORDER_0, ORDER_1]
    )
    assert result_list == [(3, 14), (1, 3)]

    result_list = await calculate_num_documents_and_pages_of_order([ORDER_1])
    assert result_list == [(1, 3)]


@pytest.mark.asyncio
async def test_load_document_of_upload():
    with setup_metadata_def():
        document_list = await load_document_of_upload([UPLOAD_0, UPLOAD_1])
        assert len(document_list) == 2
        assert document_list[0].id == DOCUMENT_0
        assert document_list[1].id == DOCUMENT_2

        document_list = await load_document_of_upload([UPLOAD_1])
        assert len(document_list) == 1
        assert document_list[0].id == DOCUMENT_2


@pytest.mark.asyncio
async def test_load_document_invalid_metadata():
    with setup_metadata_def(True), pytest.raises(UserError):
        await load_document_of_upload([UPLOAD_1])


@pytest.mark.asyncio
async def test_load_document_of_request():
    document_list = await load_document_of_request([REQUEST_0, REQUEST_1])
    assert len(document_list) == 2
    assert document_list[0].id == DOCUMENT_1
    assert document_list[1].id == DOCUMENT_3

    document_list = await load_document_of_request([REQUEST_0])
    assert len(document_list) == 1
    assert document_list[0].id == DOCUMENT_1


@pytest.mark.asyncio
async def test_load_deposit_of_upload():
    deposit_list = await load_deposit_of_upload([UPLOAD_0, UPLOAD_1])
    assert len(deposit_list) == 2
    assert deposit_list[0] is None
    assert deposit_list[1].id == DEPOSIT_0

    deposit_list = await load_deposit_of_upload([UPLOAD_1])
    assert len(deposit_list) == 1
    assert deposit_list[0].id == DEPOSIT_0


@pytest.mark.asyncio
async def test_load_accounting_position_of_transaction():
    acc_pos_list = await load_accounting_position_of_transaction([1, 2])
    acc_pos_list == [
        AccountingPosition(ACC_POS_0, "A0"),
        AccountingPosition(ACC_POS_1, "A1"),
    ]

    acc_pos_list = await load_accounting_position_of_transaction([2])
    acc_pos_list == [AccountingPosition(ACC_POS_1, "A1")]


@pytest.mark.asyncio
async def test_load_billing_points_of_accounting_position():
    bp_points_list = await load_billing_points_of_accounting_position(
        [ACC_POS_0, ACC_POS_1]
    )
    assert len(bp_points_list) == 2
    assert set(bp.id for bp in bp_points_list[0]) == {BP_0, BP_1}

    bp_points_list = await load_billing_points_of_accounting_position(
        [ACC_POS_1]
    )
    bp_points_list == [[]]


@pytest.mark.asyncio
async def test_load_user_data():
    user_list = await load_user_data_from_username(["user1", "user2"])
    assert user_list == [
        UserData("user1", "User 1"), UserData("user2", "User 2")
    ]

    user_list = await load_user_data_from_username(["user2"])
    assert user_list == [UserData("user2", "User 2")]


@pytest.mark.asyncio
async def test_document_validated():
    @strawberry.type
    class Query:
        @strawberry.field
        async def document(self, id: DocumentId) -> Document:
            with database.connect() as con:
                stmt = documents.select().where(documents.c.document_id == id)
                row = con.execute(stmt).one()
                return Document.from_db(row)

    schema = strawberry.Schema(
        query=Query,
        types=[WrittenExam, OralExam],
        config=StrawberryConfig(scalar_map=scalar_map),
    )

    async def query_validated(id: DocumentId) -> bool:
        query = f"""{{ document(id: "{id}") {{ validated }} }}"""
        return (
            await schema.execute(
                query, context_value=context_with_permissions([])
            )
        ).data["document"]["validated"]

    with setup_metadata_def():
        assert await query_validated(DOCUMENT_0)
        assert not await query_validated(DOCUMENT_1)
        assert not await query_validated(DOCUMENT_2)


@pytest.mark.asyncio
async def test_gql_query():
    @strawberry.type
    class Query:
        @strawberry.field
        async def document(self, info: Info[GQLContext, Any]) -> Document:
            # a small hack to get document_0
            return (await info.context.documents_of_order.load(ORDER_X))[0]

        @strawberry.field
        def order(self) -> Order:
            return Order(
                ORDER_X, "x", OrderState.PENDING,
                datetime.now(), datetime.now(),
            )

        @strawberry.field
        def deposit(self) -> Deposit:
            return Deposit(
                DEPOSIT_1, "0", datetime.now(), Money(Decimal(0)), "test"
            )

        @strawberry.field
        def upload(self) -> DocumentUpload:
            return DocumentUpload(
                UPLOAD_1, None, UploadState.PENDING,
                datetime.now(), True, True, None,
            )

        @strawberry.field
        def request(self) -> ExamRequest:
            return ExamRequest(
                REQUEST_0, RequestState.NEW, datetime.now(), "user1", False
            )

        @strawberry.field
        def transaction(self) -> Transaction:
            with database.connect() as con:
                transaction = record_transaction(
                    con,
                    DummyProvider({}).create_invoice(ACC_POS_1, PAY_METH_1),
                    Money(Decimal(1)),
                    TransactionType.EXAM_PRINTED,
                    ACC_POS_1,
                    PAY_METH_1,
                    Actor(None),
                )
                con.commit()
            return transaction

    schema = strawberry.Schema(
        query=Query,
        types=[WrittenExam, OralExam],
        config=StrawberryConfig(scalar_map=scalar_map))

    query = """
        {
            document {
                faculty {
                    id
                }
                lectures {
                    id
                    aliases
                    faculty {
                        id
                    }
                    availableRewards {
                        documentType
                        language
                    }
                }
                examiners {
                    id
                }
                validated
            }
            order {
                documents {
                    id
                }
                lectures {
                    id
                }
                examiners {
                    id
                }
                numPages
                price(numOralExamDeposits: 1) {
                    total
                }
            }
            deposit {
                lectures {
                    id
                }
            }
            upload {
                document {
                    id
                }
                deposit {
                    id
                }
                rewardAvailable
                assignedUser {
                    identifier
                }
            }
            request {
                document {
                    id
                }
                assignedUser {
                    identifier
                }
            }
            transaction {
                accountingPosition {
                    id
                    billingPoints {
                        id
                    }
                }
            }
        }
        """

    with override_config({
        "pricing.price.per_order": Money(Decimal(1)),
        "pricing.price.per_document": Money(Decimal("0.2")),
        "pricing.price.per_page": Money(Decimal("0.02")),
        "pricing.price.per_oral_exam_deposit": Money(Decimal(2)),
        "pricing.price.rounding_mode": RoundingMode.HALF_AWAY_FROM_ZERO,
        "pricing.price.rounding_target": Money(Decimal("0.1"))
    }), setup_metadata_def():
        result = (
            await schema.execute(query, context_value=context_with_permissions(
                Permission.ACCESS_USER_DATA
            ))
        ).data
        assert result["document"] == {
            "faculty": {"id": str(FACULTY_0)},
            "lectures": [
                {
                    "id": str(LECTURE_0),
                    "aliases": ["Grundbegriffe"],
                    "faculty": {"id": str(FACULTY_0)},
                    "availableRewards": [],
                }
            ],
            "examiners": [{"id": str(EXAMINER_0)}],
            "validated": True,
        }
        assert result["order"] == {
            "documents": [{"id": str(DOCUMENT_0)}],
            "lectures": [{"id": str(LECTURE_0)}],
            "examiners": [{"id": str(EXAMINER_0)}],
            "numPages": 3,
            "price": {"total": Money(Decimal("3.3")).serialize()},
        }
        assert result["deposit"] == {
            "lectures": [{"id": str(LECTURE_0)}],
        }
        assert result["upload"] == {
            "document": {"id": str(DOCUMENT_2)},
            "deposit": {"id": str(DEPOSIT_0)},
            "rewardAvailable": True,
            "assignedUser": None,
        }
        assert result["request"] == {
            "document": {"id": str(DOCUMENT_1)},
            "assignedUser": {"identifier": "user1"},
        }
        assert result["transaction"] == {
            "accountingPosition": {"id": str(ACC_POS_1), "billingPoints": []},
        }
