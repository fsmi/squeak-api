import uuid

import pytest
from sqlalchemy.sql.elements import literal
from sqlalchemy.sql.expression import select

from squeak_api import Cursor, database
from squeak_api.context import UserContext, create_context
from squeak_api.database import (deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, exam_requests,
                                 examiners, faculties, lectures,
                                 order_document, orders, uploads)
from squeak_api.permission import Permission
from squeak_api.schema import schema

from .test_db import (create_deposit, create_document, create_lecture,
                      create_request, create_upload, setup_db)

FACULTY = uuid.uuid4()
LECTURE = uuid.uuid4()
EXAMINER = uuid.uuid4()
DOCUMENT = uuid.uuid4()
ORDER = uuid.uuid4()
DEPOSIT = uuid.uuid4()
UPLOAD = uuid.uuid4()
REQUEST = uuid.uuid4()

NUM_ENTRIES = 300


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_large_data")
def setup_data():
    with database.connect() as con:
        _document_ids = [uuid.uuid4() for _ in range(0, NUM_ENTRIES)]
        con.execute(
            faculties.insert(),
            [{"faculty_id": FACULTY, "name": "faculty"}],
        )
        con.execute(
            faculties.insert(),
            [
                {"faculty_id": uuid.uuid4(), "name": f"faculty{i}"}
                for i in range(0, NUM_ENTRIES)
            ],
        )
        con.execute(
            lectures.insert(),
            [create_lecture(LECTURE, "lecture", FACULTY)],
        )
        con.execute(
            lectures.insert(),
            [
                create_lecture(uuid.uuid4(), f"lecture{i}", FACULTY)
                for i in range(0, NUM_ENTRIES)
            ],
        )
        con.execute(
            examiners.insert(),
            [{"examiner_id": EXAMINER, "name": "examiner"}],
        )
        con.execute(
            examiners.insert(),
            [
                {"examiner_id": uuid.uuid4(), "name": f"examiner{i}"}
                for i in range(0, NUM_ENTRIES)
            ],
        )
        con.execute(
            documents.insert(),
            [create_document(DOCUMENT)],
        )
        con.execute(
            documents.insert(),
            [
                create_document(_document_ids[i])
                for i in range(0, NUM_ENTRIES)
            ],
        )
        con.execute(
            orders.insert(),
            [{"order_id": ORDER, "state": "pending", "user_identifier": None}],
        )
        con.execute(
            orders.insert(),
            [
                {
                    "order_id": uuid.uuid4(),
                    "state": "pending",
                    "user_identifier": None,
                }
                for _ in range(0, NUM_ENTRIES)
            ],
        )
        con.execute(
            deposits.insert(),
            [create_deposit(DEPOSIT, None)],
        )
        con.execute(
            deposits.insert(),
            [
                create_deposit(uuid.uuid4(), None)
                for _ in range(0, NUM_ENTRIES)
            ],
        )
        con.execute(
            uploads.insert(),
            [create_upload(UPLOAD, DOCUMENT)],
        )
        con.execute(
            uploads.insert(),
            [
                create_upload(uuid.uuid4(), _document_ids[i])
                for i in range(0, NUM_ENTRIES)
            ],
        )
        con.execute(
            exam_requests.insert(),
            [create_request(REQUEST, DOCUMENT)],
        )
        con.execute(
            exam_requests.insert(),
            [
                create_request(uuid.uuid4(), _document_ids[i])
                for i in range(0, NUM_ENTRIES)
            ],
        )
        con.execute(
            document_lecture.insert().from_select(
                ["document_id", "lecture_id"],
                select(documents.c.document_id, literal(LECTURE)).select_from(
                    documents
                ),
            ),
        )
        con.execute(
            document_examiner.insert().from_select(
                ["document_id", "examiner_id"],
                select(documents.c.document_id, literal(EXAMINER)).select_from(
                    documents
                ),
            ),
        )
        con.execute(
            order_document.insert().from_select(
                ["order_id", "document_id"],
                select(orders.c.order_id, literal(DOCUMENT)).select_from(
                    orders
                ),
            ),
        )
        con.execute(
            deposit_lecture.insert().from_select(
                ["deposit_id", "lecture_id"],
                select(deposits.c.deposit_id, literal(LECTURE)).select_from(
                    deposits
                ),
            ),
        )
        con.commit()


def _filter_query(endpoint: str, count: int, cursor="null"):
    query = f"""
        {{
            {endpoint}(cursor: {cursor}, filters: [], count: {count}) {{
                results {{
                    id
                }}
                cursor
            }}
        }}
        """
    permissions = [p for p in Permission]
    return schema.execute_sync(
        query, context_value=create_context(UserContext(permissions))
    )


def test_documents_pagination():
    result = _filter_query("documents", count=300)
    d_cursor = result.data["documents"]
    result_list_1 = d_cursor["results"]
    assert len(result_list_1) == 100
    assert d_cursor["cursor"] is not None
    cursor = Cursor.parse(d_cursor["cursor"])

    result = _filter_query("documents", cursor=f'"{cursor}"', count=50)
    d_cursor = result.data["documents"]
    result_list_2 = d_cursor["results"]
    assert len(result_list_2) == 50
    assert d_cursor["cursor"] is not None

    for el in result_list_2:
        assert el not in result_list_1


def test_orders_pagination():
    result = _filter_query("orders", count=300)
    d_cursor = result.data["orders"]
    result_list_1 = d_cursor["results"]
    assert len(result_list_1) == 100
    assert d_cursor["cursor"] is not None
    cursor = Cursor.parse(d_cursor["cursor"])

    result = _filter_query("orders", cursor=f'"{cursor}"', count=50)
    d_cursor = result.data["orders"]
    result_list_2 = d_cursor["results"]
    assert len(result_list_2) == 50
    assert d_cursor["cursor"] is not None

    for el in result_list_2:
        assert el not in result_list_1


def test_deposits_pagination():
    result = _filter_query("deposits", count=300)
    d_cursor = result.data["deposits"]
    result_list_1 = d_cursor["results"]
    assert len(result_list_1) == 100
    assert d_cursor["cursor"] is not None
    cursor = Cursor.parse(d_cursor["cursor"])

    result = _filter_query("deposits", cursor=f'"{cursor}"', count=50)
    d_cursor = result.data["deposits"]
    result_list_2 = d_cursor["results"]
    assert len(result_list_2) == 50
    assert d_cursor["cursor"] is not None

    for el in result_list_2:
        assert el not in result_list_1


def test_uploads_pagination():
    result = _filter_query("uploads", count=300)
    d_cursor = result.data["uploads"]
    result_list_1 = d_cursor["results"]
    assert len(result_list_1) == 100
    assert d_cursor["cursor"] is not None
    cursor = Cursor.parse(d_cursor["cursor"])

    result = _filter_query("uploads", cursor=f'"{cursor}"', count=50)
    d_cursor = result.data["uploads"]
    result_list_2 = d_cursor["results"]
    assert len(result_list_2) == 50
    assert d_cursor["cursor"] is not None

    for el in result_list_2:
        assert el not in result_list_1


def test_exam_requests_pagination():
    result = _filter_query("examRequests", count=300)
    d_cursor = result.data["examRequests"]
    result_list_1 = d_cursor["results"]
    assert len(result_list_1) == 100
    assert d_cursor["cursor"] is not None
    cursor = Cursor.parse(d_cursor["cursor"])

    result = _filter_query("examRequests", cursor=f'"{cursor}"', count=50)
    d_cursor = result.data["examRequests"]
    result_list_2 = d_cursor["results"]
    assert len(result_list_2) == 50
    assert d_cursor["cursor"] is not None

    for el in result_list_2:
        assert el not in result_list_1
