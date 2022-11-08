import uuid

import pytest

from squeak_api import database
from squeak_api.context import UserContext, create_context
from squeak_api.database import (document_examiner, document_lecture,
                                 documents, examiners, faculties, lectures,
                                 order_document, orders)
from squeak_api.error import DataKind
from squeak_api.order import OrderState
from squeak_api.permission import Permission
from tests.test_db import (create_document, create_examiner, create_lecture,
                           setup_db)

from .schematest import schema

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

_all_permissions = [p for p in Permission.__members__.values()]


def _context():
    return create_context(UserContext(_all_permissions))


ORDER_RESULT_QUERY = """
    ... on Order {
        id
        tag
        state
        documents {
            id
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


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_orders")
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
                {"order_id": ORDER_0, "user_identifier": "test"},
                {"order_id": ORDER_1, "user_identifier": None},
            ],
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
            ],
        )
        con.commit()


@pytest.mark.asyncio
async def create_order_query(tag, documents):
    document_str = ", ".join([f'"{doc}"' for doc in documents])

    query = f"""
        mutation {{
            createOrder(tag: {tag}, documents: [{document_str}]) {{
               {ORDER_RESULT_QUERY}
            }}
        }}
    """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_create_order_basic():
    response = await create_order_query('"abc"', [DOCUMENT_0])
    result = response.data["createOrder"]
    assert result["tag"] == "abc"
    assert result["state"] == OrderState.PENDING.name
    assert result["documents"] == [{"id": str(DOCUMENT_0)}]

    response = await create_order_query("null", [DOCUMENT_0, DOCUMENT_1])
    result = response.data["createOrder"]
    assert result["tag"] is None
    assert result["state"] == OrderState.PENDING.name
    assert len(result["documents"]) == 2
    assert {"id": str(DOCUMENT_0)} in result["documents"]
    assert {"id": str(DOCUMENT_1)} in result["documents"]


@pytest.mark.asyncio
async def test_create_order_invalid_input():
    response = await create_order_query('""', [DOCUMENT_0])
    error = response.data["createOrder"]
    assert error["errorCode"] == "EMPTY_TAG"

    long_string = "".join(["x" for x in range(0, 1000)])
    response = await create_order_query(f'"{long_string}"', [DOCUMENT_0])
    error = response.data["createOrder"]
    assert error["errorCode"] == "STRING_TOO_LARGE"

    response = await create_order_query('"abc"', [])
    error = response.data["createOrder"]
    assert error["errorCode"] == "NO_DOCUMENT_PROVIDED"


@pytest.mark.asyncio
async def test_create_order_invalid_or_duplicate_id():
    new_id = uuid.uuid4()
    response = await create_order_query('"abc"', [new_id])
    error = response.data["createOrder"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(new_id)
    assert error["dataKind"] == DataKind.DOCUMENT.name

    response = await create_order_query(
        '"abc"', [DOCUMENT_1, new_id, DOCUMENT_0]
    )
    error = response.data["createOrder"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(new_id)
    assert error["dataKind"] == DataKind.DOCUMENT.name

    response = await create_order_query(
        '"abc"', [DOCUMENT_0, DOCUMENT_0]
    )
    error = response.data["createOrder"]
    assert error["errorCode"] == "DUPLICATE_ID"


@pytest.mark.asyncio
async def update_order_query(order_id, documents):
    document_str = ", ".join([f'"{doc}"' for doc in documents])

    query = f"""
        mutation {{
            updateOrderDocuments(orderId: "{str(order_id)}",
                                 documents: [{document_str}]) {{
               {ORDER_RESULT_QUERY}
            }}
        }}
    """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_update_order_basic():
    response = await update_order_query(ORDER_0, [DOCUMENT_1])
    result = response.data["updateOrderDocuments"]
    assert result["tag"] == "test"
    assert result["documents"] == [{"id": str(DOCUMENT_1)}]

    response = await update_order_query(ORDER_1, [DOCUMENT_1])
    result = response.data["updateOrderDocuments"]
    assert result["tag"] is None
    assert result["documents"] == [{"id": str(DOCUMENT_1)}]


@pytest.mark.asyncio
async def test_update_order_invalid():
    new_id = uuid.uuid4()
    response = await update_order_query(ORDER_0, [])
    error = response.data["updateOrderDocuments"]
    assert error["errorCode"] == "NO_DOCUMENT_PROVIDED"

    response = await update_order_query(new_id, [DOCUMENT_1])
    error = response.data["updateOrderDocuments"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(new_id)
    assert error["dataKind"] == DataKind.ORDER.name

    response = await update_order_query(ORDER_0, [new_id])
    error = response.data["updateOrderDocuments"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(new_id)
    assert error["dataKind"] == DataKind.DOCUMENT.name

    response = await update_order_query(ORDER_0, [DOCUMENT_0, DOCUMENT_0])
    error = response.data["updateOrderDocuments"]
    assert error["errorCode"] == "DUPLICATE_ID"

    response = await update_order_query(new_id, [])
    error = response.data["updateOrderDocuments"]
    assert error["errorCode"] in ["NO_DOCUMENT_PROVIDED", "INVALID_ID"]
