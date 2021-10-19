from datetime import datetime
from uuid import UUID

from sqlalchemy import text

from squeak_api import database

TEST_DB = "dbname=squeak_test"
TYPES_DEFINITION = "database/types.sql"
SCHEMA_DEFINITION = "database/tables.sql"


def _initialize_test_db(dbname: str):
    """Creates a database with the specified name and initializes it."""

    database.initialize(TEST_DB)
    with database.connect() as conn:
        # CREATE DATABASE is not allowed within a transaction,
        # thus we need to end the transaction
        conn.execute(text("COMMIT;"))
        # sqlalchemy parameterized query does not work here,
        # because it adds ' around the database name
        conn.execute(text(f"DROP DATABASE IF EXISTS {dbname};"))
        conn.execute(text(f"CREATE DATABASE {dbname};"))

    database.close()
    database.initialize(TEST_DB + f" dbname={dbname}")
    with database.connect() as conn:
        conn.execute(
            text("CREATE EXTENSION pgcrypto; CREATE EXTENSION hstore;")
        )
        conn.commit()

    db_types = open(TYPES_DEFINITION)
    create_types = db_types.read()
    db_schema = open(SCHEMA_DEFINITION)
    create_schema = db_schema.read()
    with database.connect() as conn:
        if create_types != "":
            conn.execute(text(create_types))
        if create_schema != "":
            conn.execute(text(create_schema))
        conn.commit()


def _drop_test_db(dbname: str):
    database.close()
    database.initialize(TEST_DB)
    with database.connect() as conn:
        conn.execute(text("COMMIT"))
        conn.execute(text(f"DROP DATABASE IF EXISTS {dbname};"))


def setup_db(cls=None, *, dbname):
    """
    A decorator that adds setup/finalization of a test database
    at the start/end of the decorated function.
    """

    dbname = str(dbname)

    def finalize():
        _drop_test_db(dbname)

    def wrap(cls):
        def with_database_setup(request):
            _initialize_test_db(dbname)
            cls()
            request.addfinalizer(finalize)

        return with_database_setup

    if cls is None:
        return wrap

    return wrap(cls)


def create_lecture(id: UUID, name: str, faculty_id: UUID, comment: str = ""):
    return {
        "lecture_id": id,
        "name": name,
        "comment": comment,
        "faculty_id": faculty_id,
    }


def create_document(
    id: UUID,
    document_type: str = "written",
    exam_date: datetime = datetime.now(),
    semester: str = "SS2021",
    data={},
):
    return {
        "document_id": id,
        "exam_date": exam_date,
        "semester": semester,
        "document_type": document_type,
        "filename": "",
        "num_pages": 0,
        "published_on": None,
        "data": data,
    }


@setup_db(dbname="db_test")
def test_setup_db():
    pass
