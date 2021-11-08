import uuid

import pytest

from squeak_api import Money, OrderState, database
from squeak_api.context import create_context
from squeak_api.database import (deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, examiners,
                                 faculties, lectures, order_document, orders,
                                 uploads)
from squeak_api.schema import schema

from .test_db import (create_deposit, create_document, create_lecture,
                      create_upload, setup_db)
from .test_gql import to_data

FACULTY_0 = uuid.uuid4()
FACULTY_1 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
DOCUMENT_0 = uuid.uuid4()
ORDER_0 = uuid.uuid4()
ORDER_1 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()
DEPOSIT_1 = uuid.uuid4()
UPLOAD_0 = uuid.uuid4()
UPLOAD_1 = uuid.uuid4()
UPLOAD_2 = uuid.uuid4()


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_query")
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
                {"examiner_id": EXAMINER_0, "name": "Prof. X"},
                {"examiner_id": EXAMINER_1, "name": "Dr. Y"},
            ],
        )
        con.execute(documents.insert(), [create_document(DOCUMENT_0)])
        con.execute(
            orders.insert(),
            [
                {
                    "order_id": ORDER_0,
                    "state": "pending",
                    "user_identifier": "a",
                },
                {
                    "order_id": ORDER_1,
                    "state": "printed",
                    "user_identifier": None,
                },
            ],
        )
        con.execute(
            deposits.insert(),
            [
                create_deposit(DEPOSIT_0, None, "c", 10),
                create_deposit(DEPOSIT_1, None, "d", 20),
            ],
        )
        con.execute(
            uploads.insert(),
            [
                # anonymous
                create_upload(UPLOAD_0, DOCUMENT_0),
                # references deposit
                create_upload(UPLOAD_1, DOCUMENT_0, deposit_id=DEPOSIT_0),
                # explicit tag/user_identifier
                create_upload(UPLOAD_2, DOCUMENT_0, user_identifier="abc"),
            ],
        )
        con.execute(
            document_lecture.insert(),
            [{"document_id": DOCUMENT_0, "lecture_id": LECTURE_0}],
        )
        con.execute(
            document_examiner.insert(),
            [{"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0}],
        )
        con.execute(
            order_document.insert(),
            [
                {"order_id": ORDER_0, "document_id": DOCUMENT_0},
                {"order_id": ORDER_1, "document_id": DOCUMENT_0},
            ],
        )
        con.execute(
            deposit_lecture.insert(),
            [
                {"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_0},
                {"deposit_id": DEPOSIT_1, "lecture_id": LECTURE_1},
            ],
        )
        con.commit()


def test_lectures():
    query = """
        {
            lectures {
                id
            }
        }
        """

    result = schema.execute_sync(query, context_value=create_context()).data[
        "lectures"
    ]

    assert len(result) == 2
    assert {"id": str(LECTURE_0)} in result
    assert {"id": str(LECTURE_1)} in result


def test_examiners():
    query = """
        {
            examiners {
                id
            }
        }
        """

    result = schema.execute_sync(query, context_value=create_context()).data[
        "examiners"
    ]

    assert len(result) == 2
    assert {"id": str(EXAMINER_0)} in result
    assert {"id": str(EXAMINER_1)} in result


def test_orders():
    query = f"""
        {{
            ordersById(ids: ["{str(ORDER_0)}",
                "{str(uuid.uuid4())}",
                "{str(ORDER_1)}"]) {{
                id
                tag
                state
            }}
        }}
        """

    result = schema.execute_sync(query, context_value=create_context()).data[
        "ordersById"
    ]

    assert result == [
        {
            "id": to_data(ORDER_0),
            "tag": to_data("a"),
            "state": to_data(OrderState.PENDING),
        },
        None,
        {
            "id": to_data(ORDER_1),
            "tag": to_data(None),
            "state": to_data(OrderState.PRINTED),
        },
    ]

    query = """
        {
            ordersById(ids: ["invalid"]) {
                id
            }
        }
        """

    result = schema.execute_sync(query, context_value=create_context())
    assert result.data is None
    assert len(result.errors) > 0


def test_deposits():
    query = f"""
        {{
            depositsById(ids: ["{str(DEPOSIT_0)}",
                "{str(uuid.uuid4())}",
                "{str(DEPOSIT_1)}"]) {{
                id
                tag
                value
            }}
        }}
        """

    result = schema.execute_sync(query, context_value=create_context()).data[
        "depositsById"
    ]

    assert result == [
        {
            "id": to_data(DEPOSIT_0),
            "tag": to_data("c"),
            "value": to_data(Money(10)),
        },
        None,
        {
            "id": to_data(DEPOSIT_1),
            "tag": to_data("d"),
            "value": to_data(Money(20)),
        },
    ]

    query = """
        {
            depositsById(ids: ["invalid"]) {
                id
            }
        }
        """

    result = schema.execute_sync(query, context_value=create_context())
    assert result.data is None
    assert len(result.errors) > 0


def test_uploads():
    query = f"""
        {{
            uploadsById(ids: ["{str(UPLOAD_0)}",
                "{str(uuid.uuid4())}",
                "{str(UPLOAD_2)}",
                "{str(UPLOAD_1)}"]) {{
                id
                tag
            }}
        }}
        """

    result = schema.execute_sync(query, context_value=create_context()).data[
        "uploadsById"
    ]

    assert result == [
        {"id": to_data(UPLOAD_0), "tag": to_data(None)},
        None,
        {"id": to_data(UPLOAD_2), "tag": to_data("abc")},
        {"id": to_data(UPLOAD_1), "tag": to_data("c")},
    ]

    query = """
        {
            uploadsById(ids: ["invalid"]) {
                id
            }
        }
        """

    result = schema.execute_sync(query, context_value=create_context())
    assert result.data is None
    assert len(result.errors) > 0
