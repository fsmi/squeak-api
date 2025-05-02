import uuid

import pytest
from sqlalchemy import func, select

from squeak_api import database
from squeak_api.context import GQLContext
from squeak_api.database import (deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, examiners,
                                 faculties, lecture_alias, lectures)
from squeak_api.permission import Permission
from squeak_api.schema import schema

from .test_db import (create_deposit, create_document, create_examiner,
                      create_lecture, setup_db)
from .utils.auth import context_with_permissions

DOCUMENT_0 = uuid.uuid4()
DOCUMENT_1 = uuid.uuid4()
DOCUMENT_2 = uuid.uuid4()
DOCUMENT_3 = uuid.uuid4()
FACULTY_0 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
LECTURE_2 = uuid.uuid4()
LECTURE_3 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
EXAMINER_2 = uuid.uuid4()
EXAMINER_3 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()
DEPOSIT_1 = uuid.uuid4()

_lecture_result = """
    ... on Lecture {
        id
        displayName
        aliases
        validated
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

_examiner_result = """
    ... on Examiner {
        id
        displayName
        name
        prename
        institute
        validated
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


def _context() -> GQLContext:
    all_permissions = [p for p in Permission.__members__.values()]
    return context_with_permissions(all_permissions)


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_merging")
def setup_data():
    with database.connect() as con:
        con.execute(
            faculties.insert(),
            [{"faculty_id": FACULTY_0, "name": "Info"}],
        )
        con.execute(
            lectures.insert(),
            [
                create_lecture(LECTURE_0, "GBI", FACULTY_0),
                create_lecture(LECTURE_1, "GdI", FACULTY_0, validated=False),
                create_lecture(LECTURE_2, "LA", FACULTY_0),
                create_lecture(LECTURE_3, "Proggen", FACULTY_0),
            ],
        )
        con.execute(
            lecture_alias.insert(),
            [
                {"lecture_id": LECTURE_0, "alias": "Grundbegriffe"},
                {"lecture_id": LECTURE_2, "alias": "Ella"},
            ],
        )
        con.execute(
            examiners.insert(),
            [
                create_examiner(EXAMINER_0, "Worsch"),
                create_examiner(EXAMINER_1, "Thomas", validated=False),
                create_examiner(EXAMINER_2, "Stefan"),
                create_examiner(EXAMINER_3, "K.", prename="Anne"),
            ],
        )
        con.execute(
            documents.insert(),
            [
                create_document(DOCUMENT_0),
                create_document(DOCUMENT_1, published_on=None),
                create_document(DOCUMENT_2),
                create_document(DOCUMENT_3),
            ],
        )
        con.execute(
            deposits.insert(),
            [
                create_deposit(DEPOSIT_0, None),
                create_deposit(DEPOSIT_1, None),
            ],
        )
        con.execute(
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_2, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_2, "lecture_id": LECTURE_2},
                {"document_id": DOCUMENT_3, "lecture_id": LECTURE_2},
            ],
        )
        con.execute(
            document_examiner.insert(),
            [
                {"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_1, "examiner_id": EXAMINER_1},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_2},
                {"document_id": DOCUMENT_3, "examiner_id": EXAMINER_2},
            ],
        )
        con.execute(
            deposit_lecture.insert(),
            [
                {"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_0},
                {"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_2},
                {"deposit_id": DEPOSIT_1, "lecture_id": LECTURE_2},
            ],
        )
        con.commit()


async def _merge_lectures_query(primary, secondary, force=False):
    query = f"""
        mutation {{
            mergeLectures(
                primaryLectureId: "{primary}",
                secondaryLectureId: "{secondary}",
                force: {str(force).lower()}
            ) {{
                {_lecture_result}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_merge_lectures():
    response = await _merge_lectures_query(LECTURE_0, LECTURE_3)
    result = response.data["mergeLectures"]
    assert result["id"] == str(LECTURE_0)
    assert "Proggen" in result["aliases"]

    response = await _merge_lectures_query(LECTURE_0, LECTURE_2)
    result = response.data["mergeLectures"]
    assert result["id"] == str(LECTURE_0)
    assert "LA" in result["aliases"] and "Ella" in result["aliases"]

    with database.connect() as con:
        num_lectures = con.execute(
            select(func.count()).select_from(lectures)
        ).scalar_one()
        assert num_lectures == 2
        doc_ids = con.execute(
            select(document_lecture.c.document_id)
            .select_from(document_lecture)
            .where(document_lecture.c.lecture_id == LECTURE_0)
        ).scalars().all()
        expected = [DOCUMENT_0, DOCUMENT_2, DOCUMENT_3]
        doc_ids.sort()
        expected.sort()
        assert doc_ids == expected
        deposit_ids = con.execute(
            select(deposit_lecture.c.deposit_id)
            .select_from(deposit_lecture)
            .where(deposit_lecture.c.lecture_id == LECTURE_0)
        ).scalars().all()
        expected = [DEPOSIT_0, DEPOSIT_1]
        deposit_ids.sort()
        expected.sort()
        assert deposit_ids == expected

    random_id = uuid.uuid4()
    response = await _merge_lectures_query(random_id, LECTURE_0)
    error = response.data["mergeLectures"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "LECTURE"
    assert error["invalidId"] == str(random_id)

    response = await _merge_lectures_query(LECTURE_0, random_id)
    error = response.data["mergeLectures"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "LECTURE"
    assert error["invalidId"] == str(random_id)

    response = await _merge_lectures_query(LECTURE_1, LECTURE_0)
    error = response.data["mergeLectures"]
    assert error["errorCode"] == "REVERSED_MERGE_PREFERABLE"

    response = await _merge_lectures_query(LECTURE_1, LECTURE_0, force=True)
    error = response.data["mergeLectures"]
    assert error["errorCode"] == "LECTURE_NOT_VALIDATED"


async def _merge_examiners_query(primary, secondary, force=False):
    query = f"""
        mutation {{
            mergeExaminers(
                primaryExaminerId: "{primary}",
                secondaryExaminerId: "{secondary}",
                force: {str(force).lower()}
            ) {{
                {_examiner_result}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_merge_examiners():
    response = await _merge_examiners_query(EXAMINER_0, EXAMINER_3)
    error = response.data["mergeExaminers"]
    assert error["errorCode"] == "REVERSED_MERGE_PREFERABLE"

    response = await _merge_examiners_query(EXAMINER_0, EXAMINER_3, force=True)
    result = response.data["mergeExaminers"]
    assert result["id"] == str(EXAMINER_0)

    response = await _merge_examiners_query(EXAMINER_0, EXAMINER_2)
    result = response.data["mergeExaminers"]
    assert result["id"] == str(EXAMINER_0)

    with database.connect() as con:
        num_examiners = con.execute(
            select(func.count()).select_from(examiners)
        ).scalar_one()
        assert num_examiners == 2
        doc_ids = con.execute(
            select(document_examiner.c.document_id)
            .select_from(document_examiner)
            .where(document_examiner.c.examiner_id == EXAMINER_0)
        ).scalars().all()
        expected = [DOCUMENT_0, DOCUMENT_2, DOCUMENT_3]
        doc_ids.sort()
        expected.sort()
        assert doc_ids == expected

    random_id = uuid.uuid4()
    response = await _merge_examiners_query(random_id, EXAMINER_0)
    error = response.data["mergeExaminers"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "EXAMINER"
    assert error["invalidId"] == str(random_id)

    response = await _merge_examiners_query(EXAMINER_0, random_id)
    error = response.data["mergeExaminers"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "EXAMINER"
    assert error["invalidId"] == str(random_id)

    response = await _merge_examiners_query(EXAMINER_1, EXAMINER_0)
    error = response.data["mergeExaminers"]
    assert error["errorCode"] == "REVERSED_MERGE_PREFERABLE"

    response = await _merge_examiners_query(EXAMINER_1, EXAMINER_0, force=True)
    error = response.data["mergeExaminers"]
    assert error["errorCode"] == "EXAMINER_NOT_VALIDATED"
