import json
from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

import pytest
from sqlalchemy import text

from squeak_api import (OralExamType, OrderState, Rating, RequestState,
                        Semester, SemesterKind, SolutionType, UploadState,
                        WrittenExamType, cfg, database)
from squeak_api.accounting import TransactionType
from squeak_api.document import DocumentType
from squeak_api.scalars import Money

from psycopg2.extensions import parse_dsn, make_dsn

from alembic import command
from alembic.config import Config

TYPES_DEFINITION = "database/types.sql"
TABLES_DEFINITION = "database/tables.sql"
VIEWS_DEFINITION = "database/views.sql"

import uuid
def random_db_name(length: int = 16) -> str:
    return str(uuid.uuid4()).replace('-', '')[:length]

from squeak_api import cfg
from sqlalchemy import text

def initialize_test_db(dbname: str, initialize_schema: bool = True):
    """Creates a database if it doesn't exist and initializes it."""
    connection_string = cfg.database.url
    database.initialize_connection(connection_string=connection_string)

    with database._engine.connect() as conn:
        # CREATE DATABASE is not allowed within a transaction
        conn.execute(text("COMMIT"))

        # avoid dropping an already existing db as another process may access it currently
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :dbname"),
            {"dbname": dbname},
        ).scalar()

        if not exists:
            # Database creation must run outside a transaction
            conn.execute(text(
                f"CREATE DATABASE {dbname} ENCODING='UTF-8' TEMPLATE template0"
            ))

    database.close()
    database.initialize_connection(
        connection_string=connection_string,
        dbname=dbname,
    )

    alembic_cfg = Config("alembic.ini")
    alembic_cfg.attributes["connection"] = database._engine

    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "heads")
    with database._engine.connect() as conn:
        conn.commit()

    if initialize_schema:
        database.initialize_schema()
    print("database migrated")

def drop_test_db(dbname: str):
    database.close()
    connection_string = cfg.database.url
    database.initialize_connection(connection_string=connection_string)
    with database._engine.connect() as conn:
        conn.execute(text("COMMIT"))
        conn.execute(text(f"DROP DATABASE IF EXISTS \"{dbname}\";"))


def setup_db(
    cls=None, 
    *, 
    dbname: Optional[str] = None, 
    initialize_schema=True,
    random: bool = True,
    drop: bool = True
):
    """
    A decorator that adds setup/finalization of a test database
    at the start/end of the decorated function.
    """

    dbname = str(dbname or '') + (random_db_name() if random else "")

    def finalize():
        drop_test_db(dbname)

    def wrap(cls):
        def with_database_setup(request: pytest.FixtureRequest):
            initialize_test_db(dbname, initialize_schema)
            cls()
            if drop:
                request.addfinalizer(finalize)

        return with_database_setup

    if cls is None:
        return wrap

    return wrap(cls)


def create_lecture(
    id: UUID, name: str, faculty_id: UUID, validated=True, comment: str = ""
):
    return {
        "lecture_id": id,
        "name": name,
        "validated": validated,
        "comment": comment,
        "faculty_id": faculty_id,
    }


def create_examiner(
    id: UUID, name: str, validated=True, prename="", institute=""
):
    return {
        "examiner_id": id,
        "name": name,
        "validated": validated,
        "prename": prename,
        "institute": institute,
    }


def create_document(
    id: UUID,
    document_type: str = "written",
    exam_date: date = date.today(),
    semester: str = "2021SS",
    languages: str = ["de"],
    public_comment: str = "",
    internal_comment: str = "",
    rating: str = "neutral",
    file_exists: bool = True,
    num_pages: int = 1,
    published_on: Optional[datetime] = datetime.now(),
    downloadable: bool = False,
    last_updated: datetime = datetime.now(),
    data={"solution": "none"},
    metadata={},
):
    if not file_exists:
        num_pages = 0
    else:
        assert num_pages > 0
    prefix = cfg.documents.metadata_prefix
    full_data = dict(data)
    for key, val in metadata.items():
        full_data[prefix + key] = json.dumps(val)
    return {
        "document_id": id,
        "exam_date": exam_date,
        "semester": semester,
        "languages": languages,
        "public_comment": public_comment,
        "internal_comment": internal_comment,
        "rating": rating,
        "document_type": document_type,
        "num_pages": num_pages,
        "published_on": published_on,
        "downloadable": downloadable,
        "last_updated": last_updated,
        "data": full_data,
    }


def create_deposit(
    deposit_id: UUID,
    order_id: Optional[UUID],
    user_identifier: str = "id",
    value: int = 500,
    created: datetime = datetime.now(),
    comment: str = "",
    deleted: Optional[datetime] = None,
):
    return {
        "deposit_id": deposit_id,
        "order_id": order_id,
        "user_identifier": user_identifier,
        "value": value,
        "created": created,
        "comment": comment,
        "deleted": deleted,
    }


def create_upload(
    upload_id: UUID,
    document_id: UUID,
    deposit_id: Optional[UUID] = None,
    state: UploadState = UploadState.PENDING,
    user_identifier: Optional[str] = None,
    created: datetime = datetime.now(),
    deposit_available: bool = True,
    reward_available: bool = True,
    assigned_user: Optional[str] = None,
):
    return {
        "upload_id": upload_id,
        "document_id": document_id,
        "deposit_id": deposit_id,
        "state": state.to_db_str(),
        "user_identifier": user_identifier,
        "created": created,
        "deposit_available": deposit_available,
        "reward_available": reward_available,
        "assigned_user": assigned_user,
    }


def create_request(
    request_id: UUID,
    document_id: UUID,
    state: RequestState = RequestState.NEW,
    created: datetime = datetime.now(),
    assigned_user: Optional[str] = None,
):
    return {
        "request_id": request_id,
        "document_id": document_id,
        "state": state.to_db_str(),
        "created": created,
        "assigned_user": assigned_user,
    }


def create_order(
    order_id: UUID,
    user_identifier: Optional[str] = None,
    state: OrderState = OrderState.PENDING,
    created: datetime = datetime.now(),
    last_updated: datetime = datetime.now(),
    customer_id: Optional[None] = None
):
    return {
        "order_id": order_id,
        "user_identifier": user_identifier,
        "state": state.to_db_str(),
        "created": created,
        "last_updated": last_updated,
        "customer_id": customer_id
    }


def create_transaction(
    accounting_position_id: UUID,
    payment_method_id: UUID,
    value: Money = Money(Decimal(5)),
    taxes: int = 70,
    transaction_type: TransactionType = TransactionType.EXAM_PRINTED,
    user_identifier: Optional[str] = None,
    undo_data={},
):
    return {
        "value": value.to_db(),
        "taxes": taxes,
        "transaction_type": transaction_type.to_db_str(),
        "accounting_position_id": accounting_position_id,
        "payment_method_id": payment_method_id,
        "user_identifier": user_identifier,
        "undo_data": undo_data,
    }


def create_billing_point(
    billing_point_id: UUID,
    accounting_position_id: UUID,
    newest_transaction: Optional[int] = None,
):
    return {
        "billing_point_id": billing_point_id,
        "accounting_position_id": accounting_position_id,
        "newest_transaction": newest_transaction,
    }


def _possible_enum_vals(enum_name: str):
    with database.connect() as con:
        return con.execute(
            text(f"SELECT unnest(enum_range(null, null::{enum_name}));")
        )


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="db_test")
def setup():
    pass


def test_rating_values():
    db_string_to_enum = {
        "neutral": Rating.NEUTRAL,
        "excellent": Rating.EXCELLENT,
        "needs_improvement": Rating.NEEDS_IMPROVEMENT,
    }

    for (val,) in _possible_enum_vals("rating"):
        assert Rating.from_db_str(val) == db_string_to_enum[val]
        assert db_string_to_enum[val].to_db_str() == val

    with pytest.raises(ValueError):
        Rating.from_db_str("")


def test_document_type_values():
    db_string_to_enum = {
        "written": WrittenExamType.EXAM,
        "written_transcript": WrittenExamType.TRANSCRIPT,
        "written_mock": WrittenExamType.MOCK,
        "oral": OralExamType.EXAM,
        "oral_reexam": OralExamType.REEXAM,
    }
    written = ["written", "written_transcript", "written_mock"]

    values = {val for (val,) in _possible_enum_vals("document_type")}
    assert values == set(db_string_to_enum.keys())

    for val in values:
        if val in written:
            assert WrittenExamType.from_db_str(val) == db_string_to_enum[val]
        else:
            assert OralExamType.from_db_str(val) == db_string_to_enum[val]
        assert db_string_to_enum[val].to_db_str() == val

    with pytest.raises(ValueError):
        WrittenExamType.from_db_str("")
    with pytest.raises(ValueError):
        OralExamType.from_db_str("")


def test_request_state_values():
    db_string_to_enum = {
        "new": RequestState.NEW,
        "requested": RequestState.REQUESTED,
        "todo": RequestState.TODO,
        "done": RequestState.DONE,
        "rejected": RequestState.REJECTED,
    }

    for (val,) in _possible_enum_vals("request_state"):
        assert RequestState.from_db_str(val) == db_string_to_enum[val]
        assert db_string_to_enum[val].to_db_str() == val

    with pytest.raises(ValueError):
        RequestState.from_db_str("")


def test_upload_state_values():
    db_string_to_enum = {
        "pending": UploadState.PENDING,
        "approved": UploadState.APPROVED,
        "rejected": UploadState.REJECTED,
    }

    for (val,) in _possible_enum_vals("upload_state"):
        assert UploadState.from_db_str(val) == db_string_to_enum[val]
        assert db_string_to_enum[val].to_db_str() == val

    with pytest.raises(ValueError):
        UploadState.from_db_str("")


def test_solution_type_values():
    db_string_to_enum = {
        "official": SolutionType.OFFICIAL,
        "unofficial": SolutionType.UNOFFICIAL,
        "none": SolutionType.NONE,
    }

    for val in db_string_to_enum.keys():
        assert SolutionType.from_db_str(val) == db_string_to_enum[val]
        assert db_string_to_enum[val].to_db_str() == val

    with pytest.raises(ValueError):
        SolutionType.from_db_str("")


def test_order_state_values():
    db_string_to_enum = {
        "pending": OrderState.PENDING,
        "paid": OrderState.PAID,
        "printed": OrderState.PRINTED,
    }

    for (val,) in _possible_enum_vals("order_state"):
        assert OrderState.from_db_str(val) == db_string_to_enum[val]
        assert db_string_to_enum[val].to_db_str() == val

    with pytest.raises(ValueError):
        OrderState.from_db_str("")


def test_document_type_combined_values():
    db_string_to_enum = {
        "written": DocumentType.WRITTEN_EXAM,
        "written_transcript": DocumentType.WRITTEN_TRANSCRIPT,
        "written_mock": DocumentType.WRITTEN_MOCK,
        "oral": DocumentType.ORAL_EXAM,
        "oral_reexam": DocumentType.ORAL_REEXAM,
    }

    for val in db_string_to_enum.keys():
        assert DocumentType.from_db_str(val) == db_string_to_enum[val]
        assert db_string_to_enum[val].to_db_str() == val

    with pytest.raises(ValueError):
        DocumentType.from_db_str("")


def test_transaction_type_values():
    db_string_to_enum = {
        "exam_printed": TransactionType.EXAM_PRINTED,
        "deposit_taken": TransactionType.DEPOSIT_TAKEN,
        "deposit_returned": TransactionType.DEPOSIT_RETURNED,
        "reward": TransactionType.REWARD,
        "accounting_correction": TransactionType.ACCOUNTING_CORRECTION,
        "donation": TransactionType.DONATION,
    }

    for (val,) in _possible_enum_vals("transaction_type"):
        assert TransactionType.from_db_str(val) == db_string_to_enum[val]
        assert db_string_to_enum[val].to_db_str() == val

    with pytest.raises(ValueError):
        TransactionType.from_db_str("")


def test_semester_format():
    assert Semester.from_db_str("2021SS") == Semester(SemesterKind.SS, 2021)
    assert "2021SS" == Semester(SemesterKind.SS, 2021).to_db_str()
    assert Semester.from_db_str("0011WS") == Semester(SemesterKind.WS, 11)
    assert "0011WS" == Semester(SemesterKind.WS, 11).to_db_str()
