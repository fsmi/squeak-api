import re
import uuid

import pytest
import sqlalchemy
from psycopg2.errors import (CheckViolation, DatabaseError,
                             ForeignKeyViolation, NotNullViolation,
                             RaiseException, StringDataRightTruncation,
                             UniqueViolation)

from squeak_api import database
from squeak_api.database import (document_examiner, document_lecture,
                                 documents, examiners, faculties, lectures)
from squeak_api.error import (DatabaseErrorMapper, DataKind, GeneralError,
                              InvalidIdError, UserError, define_error,
                              map_error, possible_errors)
from squeak_api.utils.gql_annotations import gql_mutation
from squeak_api.utils.mask_errors import ExplicitError
from tests.test_db import (create_document, create_examiner, create_lecture,
                           setup_db)

FACULTY_0 = uuid.uuid4()
FACULTY_1 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
DOCUMENT_0 = uuid.uuid4()


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_error")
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
        con.execute(documents.insert(), [create_document(DOCUMENT_0)])
        con.execute(
            document_lecture.insert(),
            [{"document_id": DOCUMENT_0, "lecture_id": LECTURE_0}],
        )
        con.execute(
            document_examiner.insert(),
            [{"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0}],
        )
        con.commit()


@pytest.fixture(scope="module", autouse=True)
def setup_test_errors():
    define_error("0", GeneralError, "")
    define_error("1", GeneralError, "")
    define_error("2", GeneralError, "")
    define_error("3", GeneralError, "")


def execute_and_map(mapper, stmt):
    with database.connect() as con:
        try:
            con.execute(stmt)
            con.commit()
        except Exception as e:
            con.rollback()
            assert isinstance(e, sqlalchemy.exc.DatabaseError)
            return mapper.map_error(e.orig)


def test_not_null_violation():
    mapper = DatabaseErrorMapper()
    mapper.not_null_mapping_by_table("lectures", GeneralError("0"))
    mapper.not_null_mapping_by_table("document_examiner", GeneralError("1"))
    mapper.not_null_mapping_by_table_column(
        "document_lecture", "lecture_id", GeneralError("2")
    )

    error = execute_and_map(
        mapper,
        lectures.insert().values(create_lecture(None, "Error", FACULTY_0)),
    )
    assert error.error_code == "0"
    error = execute_and_map(
        mapper,
        document_examiner.insert().values(
            document_id=None, examiner_id=EXAMINER_0
        ),
    )
    assert error.error_code == "1"
    error = execute_and_map(
        mapper,
        document_lecture.insert().values(
            document_id=DOCUMENT_0, lecture_id=None
        ),
    )
    assert error.error_code == "2"
    with pytest.raises(NotNullViolation):
        execute_and_map(
            mapper,
            document_lecture.insert().values(
                document_id=None, lecture_id=LECTURE_0
            ),
        )


def test_foreign_key_violation():
    mapper = DatabaseErrorMapper()
    mapper.foreign_key_mapping_by_column("examiner_id", GeneralError("0"))
    mapper.foreign_key_mapping_by_column_and_id(
        "lecture_id", lambda id: InvalidIdError(DataKind.LECTURE, id)
    )

    error = execute_and_map(
        mapper,
        document_examiner.insert().values(
            document_id=DOCUMENT_0, examiner_id=uuid.uuid4()
        ),
    )
    assert error.error_code == "0"

    new_id = uuid.uuid4()
    error = execute_and_map(
        mapper,
        document_lecture.insert().values(
            document_id=DOCUMENT_0, lecture_id=new_id
        ),
    )
    assert error.error_code == "INVALID_ID"
    assert error.invalid_id == new_id

    with pytest.raises(ForeignKeyViolation):
        execute_and_map(
            mapper,
            lectures.insert().values(
                create_lecture(uuid.uuid4(), "-", uuid.uuid4())
            ),
        )
    with pytest.raises(ExplicitError):
        # no uuid for the error is found
        mapper.map_error(ForeignKeyViolation("... lecture_id_fkey ..."))


def test_unique_violation():
    mapper = DatabaseErrorMapper()
    mapper.unique_mapping_by_column("name", GeneralError("0"))

    error = execute_and_map(
        mapper, faculties.insert().values(faculty_id=uuid.uuid4(), name="Info")
    )
    assert error.error_code == "0"

    with pytest.raises(UniqueViolation):
        execute_and_map(
            mapper, documents.insert().values(create_document(DOCUMENT_0))
        )


def test_primary_key_violation():
    mapper = DatabaseErrorMapper()
    mapper.primary_key_mapping_by_table("examiners", GeneralError("0"))

    error = execute_and_map(
        mapper, examiners.insert().values(create_examiner(EXAMINER_0, "test"))
    )
    assert error.error_code == "0"

    with pytest.raises(UniqueViolation):
        execute_and_map(
            mapper, documents.insert().values(create_document(DOCUMENT_0))
        )


def test_check_violation():
    mapper = DatabaseErrorMapper()
    mapper.constraint_mapping("valid_document", GeneralError("0"))

    error = execute_and_map(
        mapper,
        documents.insert().values(create_document(uuid.uuid4(), data={})),
    )
    assert error.error_code == "0"

    with pytest.raises(CheckViolation):
        execute_and_map(
            mapper,
            documents.insert().values(
                create_document(DOCUMENT_0, semester="WS20")
            ),
        )


def test_raise_exception():
    mapper = DatabaseErrorMapper()
    mapper.exception_mapping("[document_lecture_deleted]", GeneralError("0"))

    error = execute_and_map(mapper, document_lecture.delete())
    assert error.error_code == "0"

    with pytest.raises(RaiseException):
        execute_and_map(
            mapper, documents.insert().values(create_document(uuid.uuid4()))
        )


def test_string_too_large():
    mapper = DatabaseErrorMapper()
    long_string = "".join(["x" for x in range(0, 1000)])
    lec = create_lecture(LECTURE_0, long_string, FACULTY_0)

    with pytest.raises(StringDataRightTruncation):
        execute_and_map(mapper, lectures.insert().values(lec))

    mapper.string_size_mapping(lambda _: GeneralError("0"))

    error = execute_and_map(mapper, lectures.insert().values(lec))
    assert error.error_code == "0"

    with pytest.raises(ExplicitError):
        # no int for the error is found
        mapper.map_error(StringDataRightTruncation("..."))


def test_map_error():
    error = map_error(UserError(GeneralError("0")), GeneralError)
    assert error.error_code == "0"
    error = map_error(
        ValueError("test"),
        GeneralError,
        tmp_mapping={ValueError: GeneralError("1")},
    )
    assert error.error_code == "1"
    error = map_error(
        sqlalchemy.exc.DatabaseError("", {}, ValueError("test")),
        GeneralError,
        tmp_mapping={ValueError: GeneralError("2")},
    )
    assert error.error_code == "2"

    with pytest.raises(DatabaseError):
        # error type is not known to mapper
        map_error(
            sqlalchemy.exc.DatabaseError("", {}, DatabaseError("...")), ()
        )
    with pytest.raises(ValueError):
        # error type is not known to mapper
        map_error(ValueError("..."), ValueError)
    with pytest.raises(UserError):
        # return type does not match expectation
        map_error(UserError(GeneralError("0")), ())


@pytest.mark.asyncio
async def test_possible_errors():
    def invalid_annotation():
        @possible_errors(error_codes=["INVALID_ERROR"])
        def invalid():
            pass

    with pytest.raises(ValueError):
        invalid_annotation()

    @possible_errors(error_codes=["EMPTY_NAME"])
    def identity(x):
        return x

    @possible_errors(error_codes=["EMPTY_NAME"])
    async def identity_async(x):
        return x

    assert identity("") == ""
    assert possible_errors(identity, error_codes=[])("") == ""
    assert identity(GeneralError("EMPTY_NAME")).error_code == "EMPTY_NAME"
    with pytest.raises(ValueError):
        identity(GeneralError("EMPTY_TAG"))

    assert (
        await identity_async(GeneralError("EMPTY_NAME"))
    ).error_code == "EMPTY_NAME"
    with pytest.raises(ValueError):
        await identity_async(GeneralError("EMPTY_TAG"))


def test_missing_possible_errors():
    def empty():
        pass

    def invalid_endpoint():
        @gql_mutation(impl=empty)
        def invalid():
            pass

    with pytest.raises(
        ValueError, match=re.escape("missing @possible_errors annotation")
    ):
        invalid_endpoint()
