import uuid

import pytest

from squeak_api import database
from squeak_api.context import create_context
from squeak_api.database import examiners, faculties, lectures
from squeak_api.schema import schema

from .test_db import create_lecture, setup_db

FACULTY_0 = uuid.uuid4()
FACULTY_1 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()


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
