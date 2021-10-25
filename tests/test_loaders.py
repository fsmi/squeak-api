import uuid

import pytest

from squeak_api import Lecture, database
from squeak_api.database import (deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, examiners,
                                 faculties, lecture_alias, lectures,
                                 order_document, orders)
from squeak_api.document import Examiner, Faculty
from squeak_api.loaders import (load_aliases_of_lecture,
                                load_documents_of_order,
                                load_examiners_of_document,
                                load_faculty_of_lecture,
                                load_lectures_of_deposit,
                                load_lectures_of_document)

from .test_db import create_deposit, create_document, create_lecture, setup_db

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
ORDER_0 = uuid.uuid4()
ORDER_1 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()
DEPOSIT_1 = uuid.uuid4()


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
                create_lecture(LECTURE_1, "Algo", FACULTY_0),
                create_lecture(LECTURE_2, "LA", FACULTY_1),
            ],
        )
        con.execute(
            examiners.insert(),
            [
                {"examiner_id": EXAMINER_0, "name": "Prof. X"},
                {"examiner_id": EXAMINER_1, "name": "Dr. Y"},
            ],
        )
        con.execute(
            documents.insert(),
            [
                create_document(DOCUMENT_0),
                create_document(
                    DOCUMENT_1,
                    internal_comment="not published",
                    published_on=None,
                ),
                create_document(
                    DOCUMENT_2,
                    document_type="oral",
                    filename="url",
                    num_pages=10,
                    data={"oral_state": "approved"},
                ),
            ]
        )
        con.execute(
            orders.insert(),
            [
                {"order_id": ORDER_0, "state": "pending"},
                {"order_id": ORDER_1, "state": "printed"},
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
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_2, "lecture_id": LECTURE_2},
            ],
        )
        con.execute(
            document_examiner.insert(),
            [
                {"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_1, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_1},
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
        con.commit()


@pytest.mark.asyncio
async def test_load_lectures_of_document():
    gbi = Lecture(LECTURE_0, "GBI", "")
    algo = Lecture(LECTURE_1, "Algo", "")
    la = Lecture(LECTURE_2, "LA", "")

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
    prof_x = Examiner(EXAMINER_0, "Prof. X")
    dr_y = Examiner(EXAMINER_1, "Dr. Y")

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
async def test_load_lectures_of_deposit():
    gbi = Lecture(LECTURE_0, "GBI", "")
    algo = Lecture(LECTURE_1, "Algo", "")
    la = Lecture(LECTURE_2, "LA", "")

    lecture_list = await load_lectures_of_deposit([DEPOSIT_0, DEPOSIT_1])
    assert len(lecture_list) == 2
    assert lecture_list[0] == [gbi, algo, la]
    assert lecture_list[1] == [gbi]

    lecture_list = await load_lectures_of_deposit([DEPOSIT_1])
    assert len(lecture_list) == 1
    assert lecture_list[0] == [gbi]


@pytest.mark.asyncio
async def test_load_documents_of_order():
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
