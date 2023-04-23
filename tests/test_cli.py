import datetime
import os
import sys
import uuid
from contextlib import redirect_stdout

import pytest
from sqlalchemy import select

from squeak_api import database, files
from squeak_api.cli import parse_cli_args
from squeak_api.database import (all_deposits, deposit_lecture, deposits,
                                 document_examiner, document_lecture,
                                 documents, examiners, faculties, lectures,
                                 order_document, orders, printers)
from squeak_api.error import UserError
from squeak_api.files.default_file_handler import DefaultFileHandler
from squeak_api.printing.simple import DoNothingPrinter
from squeak_api.scalars import PrinterId

from .test_db import (create_deposit, create_document, create_examiner,
                      create_lecture, create_order, setup_db)
from .utils.config import override_config
from .utils.general import tempdir

MINIMAL_PDF = os.path.abspath(f"{__package__}/resources/minimal.pdf")
MEDIUM_PDF = os.path.abspath(f"{__package__}/resources/document.pdf")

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
ORDER_0 = uuid.uuid4()
ORDER_1 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()
DEPOSIT_1 = uuid.uuid4()
UPLOAD_0 = uuid.uuid4()


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_cli")
def setup_data():
    with database.connect() as con:
        con.execute(
            faculties.insert(),
            [{"faculty_id": FACULTY_0, "name": "Info"}],
        )
        con.commit()
    setup_document_data()


# use separate function to allow reset for specific tests
def setup_document_data():
    with database.connect() as con:
        con.execute(deposit_lecture.delete())
        con.execute(order_document.delete())
        con.execute(document_examiner.delete())
        con.execute(document_lecture.delete())
        con.execute(all_deposits.delete())
        con.execute(orders.delete())
        con.execute(documents.delete())
        con.execute(lectures.delete())
        con.execute(examiners.delete())
        con.execute(
            lectures.insert(),
            [
                create_lecture(LECTURE_0, "GBI", FACULTY_0),
                create_lecture(LECTURE_1, "GdI", FACULTY_0, validated=False),
                create_lecture(LECTURE_2, "GI", FACULTY_0, validated=False),
                create_lecture(LECTURE_3, "Lec", FACULTY_0, validated=False),
            ],
        )
        con.execute(
            examiners.insert(),
            [
                create_examiner(EXAMINER_0, "Prof. X"),
                create_examiner(EXAMINER_1, "Dr. X", validated=False),
            ],
        )
        con.execute(
            documents.insert(),
            [
                create_document(
                    DOCUMENT_0,
                    last_updated=datetime.datetime.now()
                    - datetime.timedelta(days=10),
                ),
                create_document(
                    DOCUMENT_1, published_on=None, file_exists=False
                ),
                create_document(
                    DOCUMENT_2,
                    published_on=None,
                    last_updated=datetime.datetime.now()
                    - datetime.timedelta(days=2),
                ),
                create_document(
                    DOCUMENT_3,
                    published_on=None,
                    last_updated=datetime.datetime.now()
                    - datetime.timedelta(days=5),
                ),
            ],
        )
        con.execute(
            orders.insert(),
            [
                create_order(
                    ORDER_0,
                    "test",
                    last_updated=datetime.datetime.now()
                    - datetime.timedelta(days=2),
                ),
                create_order(
                    ORDER_1,
                    None,
                    last_updated=datetime.datetime.now()
                    - datetime.timedelta(days=5),
                ),
            ],
        )
        con.execute(
            deposits.insert(),
            [
                create_deposit(
                    DEPOSIT_0, ORDER_0,
                    deleted=datetime.datetime.now()
                    - datetime.timedelta(days=2),
                ),
                create_deposit(
                    DEPOSIT_1, ORDER_1,
                    deleted=datetime.datetime.now()
                    - datetime.timedelta(days=5),
                ),
            ]
        )
        con.execute(
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_2},
                {"document_id": DOCUMENT_2, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_3, "lecture_id": LECTURE_0},
            ],
        )
        con.execute(
            document_examiner.insert(),
            [
                {"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_1, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_3, "examiner_id": EXAMINER_0},
            ],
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
                {"deposit_id": DEPOSIT_1, "lecture_id": LECTURE_0},
                {"deposit_id": DEPOSIT_1, "lecture_id": LECTURE_3},
            ],
        )
        con.commit()


def _run_cli(*args: str):
    with open('/dev/null', 'w') as f,  redirect_stdout(f):
        sys.argv = list(("", *args))
        cli_args = parse_cli_args()
        cli_args.func(cli_args)


def test_get_set_rm_file():
    setup_document_data()

    file_handler = DefaultFileHandler({"file-path": "."})
    with tempdir(), override_config({
        "files.file_handler": file_handler,
        "files.max_size": 1000,
    }):
        with pytest.raises(RuntimeError):
            _run_cli("set-file", str(uuid.uuid4()), MINIMAL_PDF)

        _run_cli("set-file", str(DOCUMENT_0), MINIMAL_PDF)
        _run_cli("get-file", str(DOCUMENT_0))
        _run_cli("get-file", str(DOCUMENT_0), "-o")

        _run_cli("set-file", str(DOCUMENT_2), MINIMAL_PDF)
        _run_cli("get-file", str(DOCUMENT_0), "-o")
        _run_cli("rm-file", str(DOCUMENT_2))
        with pytest.raises(FileNotFoundError):
            _run_cli("get-file", str(DOCUMENT_2))
        with pytest.raises(FileNotFoundError):
            _run_cli("get-file", str(DOCUMENT_2), "-o")

        with pytest.raises(UserError):
            _run_cli("set-file", str(DOCUMENT_1), MEDIUM_PDF)
        with pytest.raises(UserError):
            _run_cli("set-file", str(DOCUMENT_1), MEDIUM_PDF, "-m", "1")

        _run_cli("set-file", str(DOCUMENT_1), MEDIUM_PDF, "-s", "suffix")
        with pytest.raises(FileNotFoundError):
            _run_cli("get-file", str(DOCUMENT_1))
        _run_cli("get-file", str(DOCUMENT_1), "-s", "suffix")
        _run_cli("rm-file", str(DOCUMENT_1), "-s", "suffix")
        with pytest.raises(FileNotFoundError):
            _run_cli("get-file", str(DOCUMENT_1), "-s", "suffix")


def _order_exists(order_id) -> bool:
    with database.connect() as con:
        stmt = select(orders.c.order_id).select_from(orders)
        result = con.execute(stmt).scalars().all()
        return order_id in result


def test_cleanup_orders():
    setup_document_data()

    _run_cli("cleanup-db", "-k", "orders", "-s", "-d", "1")
    assert _order_exists(ORDER_0)
    assert _order_exists(ORDER_1)

    # days = 0 means do not perform cleanup
    with override_config("cleanup.pending_orders", 0):
        _run_cli("cleanup-db", "-k", "orders")
        assert _order_exists(ORDER_0)
        assert _order_exists(ORDER_1)

    _run_cli("cleanup-db", "-k", "orders", "-d", "3", "-q")
    assert _order_exists(ORDER_0)
    assert not _order_exists(ORDER_1)

    with override_config("cleanup.pending_orders", 1):
        _run_cli("cleanup-db", "-k", "orders")
        assert not _order_exists(ORDER_0)


def _deposit_exists(deposit_id) -> bool:
    with database.connect() as con:
        stmt = select(all_deposits.c.deposit_id).select_from(all_deposits)
        result = con.execute(stmt).scalars().all()
        return deposit_id in result


def test_cleanup_deposits():
    setup_document_data()

    _run_cli("cleanup-db", "-k", "deposits", "-s", "-d", "1")
    assert _deposit_exists(DEPOSIT_0)
    assert _deposit_exists(DEPOSIT_1)

    with override_config("cleanup.deleted_deposits", 0):
        _run_cli("cleanup-db", "-k", "deposits")
        assert _deposit_exists(DEPOSIT_0)
        assert _deposit_exists(DEPOSIT_1)

    _run_cli("cleanup-db", "-k", "deposits", "-d", "3", "-l")
    assert _deposit_exists(DEPOSIT_0)
    assert not _deposit_exists(DEPOSIT_1)

    with override_config("cleanup.deleted_deposits", 1):
        _run_cli("cleanup-db", "-k", "deposits")
        assert not _deposit_exists(DEPOSIT_0)


def _document_exists(document_id) -> bool:
    with database.connect() as con:
        stmt = select(documents.c.document_id).select_from(documents)
        result = con.execute(stmt).scalars().all()
        return document_id in result


def test_cleanup_documents():
    setup_document_data()

    _run_cli("cleanup-db", "-k", "documents", "-s", "-d", "1")
    assert _document_exists(DOCUMENT_2)
    assert _document_exists(DOCUMENT_3)

    with override_config("cleanup.non_public_documents", 0):
        _run_cli("cleanup-db", "-k", "documents")
        assert _document_exists(DOCUMENT_2)
        assert _document_exists(DOCUMENT_3)

    _run_cli("cleanup-db", "-k", "documents", "-d", "3", "-q")
    assert _document_exists(DOCUMENT_2)
    assert not _document_exists(DOCUMENT_3)

    with override_config("cleanup.non_public_documents", 1):
        _run_cli("cleanup-db", "-k", "documents")
        assert not _deposit_exists(DOCUMENT_2)
    assert _document_exists(DOCUMENT_0)
    assert _document_exists(DOCUMENT_1)


def _lecture_exists(lecture_id) -> bool:
    with database.connect() as con:
        stmt = select(lectures.c.lecture_id).select_from(lectures)
        result = con.execute(stmt).scalars().all()
        return lecture_id in result


def test_cleanup_lectures():
    setup_document_data()

    _run_cli("cleanup-db", "-k", "lectures", "-sl")
    assert _lecture_exists(LECTURE_0)
    assert _lecture_exists(LECTURE_1)
    assert _lecture_exists(LECTURE_2)
    assert _lecture_exists(LECTURE_3)

    _run_cli("cleanup-db", "-k", "lectures")
    assert _lecture_exists(LECTURE_0)
    assert not _lecture_exists(LECTURE_1)
    assert _lecture_exists(LECTURE_2)
    assert _lecture_exists(LECTURE_3)


def _examiner_exists(examiner_id) -> bool:
    with database.connect() as con:
        stmt = select(examiners.c.examiner_id).select_from(examiners)
        result = con.execute(stmt).scalars().all()
        return examiner_id in result


def test_cleanup_examiners():
    setup_document_data()

    _run_cli("cleanup-db", "-k", "examiners", "-s", "-q")
    assert _examiner_exists(EXAMINER_0)
    assert _examiner_exists(EXAMINER_1)

    _run_cli("cleanup-db", "-k", "examiners")
    assert _examiner_exists(EXAMINER_0)
    assert not _examiner_exists(EXAMINER_1)


def test_cleanup_general():
    setup_document_data()

    _run_cli("cleanup-db", "-sl", "-d", "1")
    _run_cli("cleanup-db")
    _run_cli("cleanup-db", "-l", "-k", "documents")
    assert _deposit_exists(DEPOSIT_0)
    assert _deposit_exists(DEPOSIT_1)
    assert _document_exists(DOCUMENT_2)
    assert _document_exists(DOCUMENT_3)
    assert _lecture_exists(LECTURE_0)
    assert _examiner_exists(EXAMINER_0)
    assert _order_exists(ORDER_0)
    assert _order_exists(ORDER_1)

    _run_cli("cleanup-db", "-l", "-d", "0")
    assert not _deposit_exists(DEPOSIT_0)
    assert not _deposit_exists(DEPOSIT_1)
    assert not _document_exists(DOCUMENT_2)
    assert not _document_exists(DOCUMENT_3)
    assert not _lecture_exists(LECTURE_1)
    assert not _lecture_exists(LECTURE_3)
    assert not _examiner_exists(EXAMINER_1)
    assert not _order_exists(ORDER_0)
    assert not _order_exists(ORDER_1)


def test_cleanup_files():
    file_handler = DefaultFileHandler({"file-path": "."})
    with tempdir(), override_config("files.file_handler", file_handler):
        id1 = uuid.uuid4()
        id2 = uuid.uuid4()
        _run_cli("set-file", str(id1), MINIMAL_PDF, "-s", files.PROCESSED)
        _run_cli("set-file", str(id2), MINIMAL_PDF, "-s", f'"{files.PREVIEW}"')
        _run_cli(
            "set-file", str(DOCUMENT_1), MINIMAL_PDF, "-s", files.PROCESSED
        )

        with override_config("cleanup.unreferenced_files", 0):
            _run_cli("cleanup-files", "-q")
        _run_cli("cleanup-files", "-q", "-d", "1")
        _run_cli("get-file", str(id1))
        _run_cli("get-file", str(DOCUMENT_1))

        # this is a bit ugly, but we need to modify the timestamps
        t = (
            datetime.datetime.now() - datetime.timedelta(days=2)
        ).timestamp()
        os.utime(file_handler._path(id1) + files.PROCESSED, (t, t))

        with override_config("cleanup.unreferenced_files", 1):
            _run_cli("cleanup-files")

        with pytest.raises(FileNotFoundError):
            _run_cli("get-file", str(id1))
        _run_cli("get-file", str(id2), "-s", f'"{files.PREVIEW}"')
        _run_cli("get-file", str(DOCUMENT_1))

        _run_cli("cleanup-files", "-q", "-d", "0")
        with pytest.raises(FileNotFoundError):
            _run_cli("get-file", str(DOCUMENT_1))
        with pytest.raises(FileNotFoundError):
            _run_cli("get-file", str(id2), "-s", f'"{files.PREVIEW}"')


def test_check():
    class UnavailablePrinter(DoNothingPrinter):
        def printer_available(self, id: PrinterId) -> bool:
            return False

    setup_document_data()
    file_handler = DefaultFileHandler({"file-path": "."})
    with tempdir(), override_config({
        "files.file_handler": file_handler,
        "printing.printer_connection": UnavailablePrinter({}),
    }):
        _run_cli("set-file", str(DOCUMENT_0), MINIMAL_PDF)
        _run_cli(
            "set-file", str(DOCUMENT_1), MINIMAL_PDF, "-s", files.PROCESSED
        )
        with pytest.raises(RuntimeError):
            _run_cli("check")

        _run_cli("set-file", str(DOCUMENT_2), MINIMAL_PDF)
        _run_cli("set-file", str(DOCUMENT_3), MINIMAL_PDF)
        _run_cli("check", "-q")
        with pytest.raises(RuntimeError):
            _run_cli("check", "-e")

        file_handler.delete_file(DOCUMENT_1)
        _run_cli("check", "-e")

        id = uuid.uuid4()
        _run_cli("set-file", str(id), MINIMAL_PDF, "-s", files.PROCESSED)
        _run_cli("check", "-q")
        with pytest.raises(RuntimeError):
            _run_cli("check", "-e")

        _run_cli("rm-file", str(id), "-s", files.PROCESSED)
        with database.connect() as con:
            con.execute(
                printers.insert().values(
                    printer_id=uuid.uuid4(),
                    display_name="unavailable",
                    data={},
                )
            )
            con.commit()
        _run_cli("check")
        with pytest.raises(RuntimeError):
            _run_cli("check", "-e")


def test_periodic():
    file_handler = DefaultFileHandler({"file-path": "."})
    with tempdir(), override_config({
        "files.file_handler": file_handler,
        "cleanup.unreferenced_files": 1,
    }):
        _run_cli("set-file", str(DOCUMENT_0), MINIMAL_PDF)
        _run_cli(
            "set-file", str(DOCUMENT_1), MINIMAL_PDF, "-s", files.PROCESSED
        )

        # this is a bit ugly, but we need to modify the timestamps
        t = (
            datetime.datetime.now() - datetime.timedelta(days=2)
        ).timestamp()
        os.utime(file_handler._path(DOCUMENT_1) + files.PROCESSED, (t, t))

        with pytest.raises(RuntimeError):
            _run_cli("periodic")

        _run_cli("set-file", str(DOCUMENT_2), MINIMAL_PDF)
        _run_cli("set-file", str(DOCUMENT_3), MINIMAL_PDF)
        _run_cli("periodic")
        with pytest.raises(RuntimeError):
            _run_cli("periodic", "-qe")
        _run_cli("get-file", str(DOCUMENT_1))

        # set back access time again
        os.utime(file_handler._path(DOCUMENT_1) + files.PROCESSED, (t, t))

        _run_cli("periodic", "-f")
        with pytest.raises(FileNotFoundError):
            _run_cli("get-file", str(DOCUMENT_1))
