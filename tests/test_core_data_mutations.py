import os
import shutil
import uuid
from contextlib import contextmanager

import pikepdf
import pytest
from starlette.testclient import TestClient
from strawberry.asgi.test import GraphQLTestClient

from squeak_api import cfg, database
from squeak_api.context import GQLContext, GraphQLWithContext
from squeak_api.database import (deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, examiners,
                                 faculties, lecture_alias, lectures,
                                 order_document, orders)
from squeak_api.document import DocumentType
from squeak_api.error import DataKind
from squeak_api.files import ORIGINAL, PROCESSED
from squeak_api.files.default_file_handler import DefaultFileHandler
from squeak_api.files.pdf import process_pdf
from squeak_api.metadata_handling import MetadataHandler
from squeak_api.metadata_typing import MetaDefinition, parse_meta_type
from squeak_api.permission import Permission
from squeak_api.schema import schema
from tests.utils.config import override_config
from tests.utils.general import tempdir

from .test_db import (create_deposit, create_document, create_examiner,
                      create_lecture, create_order, setup_db)
from .utils.auth import context_with_permissions

ZERO_PAGES = os.path.abspath(f"{__package__}/resources/zero_pages.pdf")
MINIMAL_PDF = os.path.abspath(f"{__package__}/resources/minimal.pdf")
MEDIUM_PDF = os.path.abspath(f"{__package__}/resources/document.pdf")
TEXTFILE = os.path.abspath(f"{__package__}/resources/textfile")
# processed variant of MINIMAL_PDF
PROCESSED_FILE = "processed.pdf"

TEST_FOLDER = "documents"

DOCUMENT_0 = uuid.uuid4()
DOCUMENT_1 = uuid.uuid4()
DOCUMENT_2 = uuid.uuid4()
DOCUMENT_3 = uuid.uuid4()
FACULTY_0 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
LECTURE_2 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
ORDER_0 = uuid.uuid4()
ORDER_1 = uuid.uuid4()
ORDER_2 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()

long_string = "".join(["x" for x in range(0, 1000)])

_lecture_result = """
    ... on Lecture {
        id
        displayName
        aliases
        comment
        validated
        availableRewards {
            documentType
            language
        }
        faculty {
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

_examiner_result = """
    ... on Examiner {
        id
        displayName
        name
        prename
        institute
        validated
    }
    ... on Error {
        errorCode
    }
"""

_examiner_result_invalid_id = """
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


def _document_fields(resolve_lecture_fields=False):
    lecture_fields = ""
    if resolve_lecture_fields:
        lecture_fields = """
            aliases
            availableRewards {
                documentType
                language
            }
            faculty {
                id
            }
        """

    return f"""
        id
        date
        semester
        languages
        rating
        publicComment
        internalComment
        public
        publishedOn
        downloadable
        type
        numPages
        faculty {{
            id
        }}
        examiners {{
            id
        }}
        lectures {{
            id
            {lecture_fields}
        }}
        metadata {{
            key
            value {{
                ... on MetadataString {{ string }}
                ... on MetadataInt {{ int }}
                ... on MetadataFloat {{ float }}
                ... on MetadataBoolean {{ boolean }}
                ... on MetadataSemester {{ semester }}
                ... on MetadataDate {{ date }}
                ... on MetadataList {{ values {{ json }} }}
                json
            }}
            type
        }}
    """


class DocumentTestFileHandler(DefaultFileHandler):
    def __init__(self):
        super().__init__({"file-path": "."})

    def _folder(self, id) -> str:
        return TEST_FOLDER


class MetadataTestHandler(MetadataHandler):
    def __init__(self, defs):
        self.defs = defs

    def parameter_definitions(self):
        return self.defs

    def should_generate_pdf(self, data):
        return len(data.metadata) > 0

    def should_update_pdf(self, data, update):
        return bool(update.metadata) or update.delete_old_metadata

    def generate_pdf_from_metadata(self, data, output_path):
        shutil.copy(MINIMAL_PDF, output_path)


def _file_exists(document_id=None, suffix=PROCESSED, pages=None) -> bool:
    if not os.path.exists(TEST_FOLDER):
        return False
    if document_id is None:
        return len(os.listdir(TEST_FOLDER)) > 0

    try:
        with cfg.files.file_handler.get_file(document_id, suffix) as file:
            if pages is not None:
                with pikepdf.open(file) as pdf:
                    return len(pdf.pages) == pages
            return True
    except FileNotFoundError:
        return False


@contextmanager
def setup_config(setup_file: bool = False):
    with tempdir() as tmpdir, override_config(
        {"files.file_handler": DocumentTestFileHandler()}
    ):
        if setup_file:
            with open(MINIMAL_PDF, 'rb') as file:
                process_pdf(file, PROCESSED_FILE, "original.pdf", 10000, None)
            with open(PROCESSED_FILE, 'rb') as file:
                data = file.read()
                cfg.files.file_handler.set_file(DOCUMENT_0, data)
                cfg.files.file_handler.set_file(DOCUMENT_3, data)
            with open(MINIMAL_PDF, 'rb') as file:
                data = file.read()
                cfg.files.file_handler.set_file(DOCUMENT_0, data, ORIGINAL)
                cfg.files.file_handler.set_file(DOCUMENT_3, data, ORIGINAL)
        yield tmpdir


def _context() -> GQLContext:
    all_permissions = [p for p in Permission.__members__.values()]
    return context_with_permissions(all_permissions)


class GQLTestApplication(GraphQLWithContext):
    async def get_context(self, request, response) -> GQLContext:
        return _context()


@pytest.fixture()
def graphql_client():
    application = GQLTestApplication(schema)
    yield GraphQLTestClient(TestClient(application))


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_core_data_mutations")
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
            ],
        )
        con.execute(
            lecture_alias.insert(),
            [{"lecture_id": LECTURE_0, "alias": "Grundbegriffe"}],
        )
        con.execute(
            examiners.insert(),
            [
                create_examiner(EXAMINER_0, "Worsch"),
                create_examiner(EXAMINER_1, "Thomas", validated=False),
            ],
        )
        con.execute(
            documents.insert(),
            [
                create_document(
                    DOCUMENT_0, "oral", data={}, published_on=None
                ),
                create_document(
                    DOCUMENT_1, published_on=None, file_exists=False
                ),
                create_document(
                    DOCUMENT_2, published_on=None, file_exists=False
                ),
                create_document(DOCUMENT_3),
            ],
        )
        con.execute(
            orders.insert(),
            [
                create_order(ORDER_0),
                create_order(ORDER_1),
                create_order(ORDER_2),
            ],
        )
        con.execute(
            deposits.insert(),
            [create_deposit(DEPOSIT_0, None)],
        )
        con.execute(
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_0},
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
                {"order_id": ORDER_0, "document_id": DOCUMENT_3},
                {"order_id": ORDER_1, "document_id": DOCUMENT_0},
                {"order_id": ORDER_2, "document_id": DOCUMENT_0},
                {"order_id": ORDER_2, "document_id": DOCUMENT_3},
            ],
        )
        con.execute(
            deposit_lecture.insert(),
            [{"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_2}],
        )
        con.commit()


async def _unvalidated_lecture_query(name, f_id=FACULTY_0):
    query = f"""
        mutation {{
            createUnvalidatedLecture(name: "{name}", facultyId: "{f_id}") {{
                {_lecture_result}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_create_unvalidated_lecture():
    response = await _unvalidated_lecture_query("lecture x")
    result = response.data["createUnvalidatedLecture"]
    assert result["displayName"] == "lecture x"
    assert result["aliases"] == []
    assert result["comment"] is None
    assert result["validated"] is False

    response = await _unvalidated_lecture_query("")
    error = response.data["createUnvalidatedLecture"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _unvalidated_lecture_query("GBI")
    error = response.data["createUnvalidatedLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    faculty_id = uuid.uuid4()
    response = await _unvalidated_lecture_query("lecture y", faculty_id)
    error = response.data["createUnvalidatedLecture"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "FACULTY"
    assert error["invalidId"] == str(faculty_id)

    response = await _unvalidated_lecture_query("Grundbegriffe")
    error = response.data["createUnvalidatedLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _unvalidated_lecture_query(long_string)
    error = response.data["createUnvalidatedLecture"]
    assert error["errorCode"] == "STRING_TOO_LARGE"


async def _lecture_query(name, comment=None, f_id=FACULTY_0, validated=True):
    comment_str = ""
    if comment:
        comment_str = f'comment: "{comment}",'
    query = f"""
        mutation {{
            createLecture(data: {{
                name: "{name}",
                facultyId: "{f_id}",
                {comment_str}
            }}, validated: {str(validated).lower()}) {{
                {_lecture_result}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_create_lecture():
    response = await _lecture_query("Lec x")
    result = response.data["createLecture"]
    assert result["displayName"] == "Lec x"
    assert result["aliases"] == []
    assert result["comment"] is None
    assert result["validated"] is True

    response = await _lecture_query("Lec y", "comment", validated=False)
    result = response.data["createLecture"]
    assert result["displayName"] == "Lec y"
    assert result["aliases"] == []
    assert result["comment"] == "comment"
    assert result["validated"] is False

    response = await _lecture_query("")
    error = response.data["createLecture"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _lecture_query("GBI")
    error = response.data["createLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    faculty_id = uuid.uuid4()
    response = await _lecture_query("Lec z", f_id=faculty_id)
    error = response.data["createLecture"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "FACULTY"
    assert error["invalidId"] == str(faculty_id)

    response = await _lecture_query("Grundbegriffe")
    error = response.data["createLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _lecture_query(long_string)
    error = response.data["createLecture"]
    assert error["errorCode"] == "STRING_TOO_LARGE"


def _update_input_to_str(input):
    result = "null"
    if input:
        result = "{value: null}"
        if input["value"]:
            result = f"""{{value: "{input['value']}" }}"""
    return result


async def _update_lecture_query(l_id, name=None, f_id=None, comment=None):
    name_str = "null"
    if name is not None:
        name_str = f'"{name}"'
    f_id_str = "null"
    if f_id:
        f_id_str = f'"{f_id}"'
    comment_str = _update_input_to_str(comment)
    query = f"""
        mutation {{
            updateLecture(lectureId: "{l_id}",
                data: {{
                    name: {name_str},
                    facultyId: {f_id_str},
                    comment: {comment_str},
                }}) {{
                    {_lecture_result}
                }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_update_lecture():
    id = (await _lecture_query("Tmp Lecture")).data["createLecture"]["id"]

    response = await _update_lecture_query(id, "new name")
    result = response.data["updateLecture"]
    assert result["displayName"] == "new name"
    assert result["aliases"] == []
    assert result["comment"] is None
    assert result["validated"] is True

    response = await _update_lecture_query(
        id, "third name", comment={"value": "comment"}
    )
    result = response.data["updateLecture"]
    assert result["displayName"] == "third name"
    assert result["comment"] == "comment"

    response = await _update_lecture_query(id)
    result = response.data["updateLecture"]
    assert result["displayName"] == "third name"
    assert result["comment"] == "comment"

    response = await _update_lecture_query(id, comment={"value": None})
    result = response.data["updateLecture"]
    assert result["comment"] is None

    response = await _update_lecture_query(id, "")
    error = response.data["updateLecture"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _update_lecture_query(id, "Grundbegriffe")
    error = response.data["updateLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _update_lecture_query(id, long_string)
    error = response.data["updateLecture"]
    assert error["errorCode"] == "STRING_TOO_LARGE"

    random_id = uuid.uuid4()
    response = await _update_lecture_query(id, "lec a", f_id=random_id)
    error = response.data["updateLecture"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "FACULTY"
    assert error["invalidId"] == str(random_id)

    response = await _update_lecture_query(random_id, "lec a")
    error = response.data["updateLecture"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "LECTURE"
    assert error["invalidId"] == str(random_id)

    response = await _lecture_query("third name")
    error = response.data["createLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"


async def _update_aliases_query(l_id, aliases, remove_existing=False):
    aliases_str = ", ".join([f'"{alias}"' for alias in aliases])
    query = f"""
        mutation {{
            updateLectureAliases(lectureId: "{l_id}", aliases: [{aliases_str}],
                removeExisting: {str(remove_existing).lower()}) {{
                    {_lecture_result}
                }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_update_aliases():
    id = (await _lecture_query("Tmp")).data["createLecture"]["id"]

    response = await _update_aliases_query(id, ["alias1"])
    result = response.data["updateLectureAliases"]
    assert result["aliases"] == ["alias1"]

    response = await _update_aliases_query(id, [])
    result = response.data["updateLectureAliases"]
    assert result["aliases"] == ["alias1"]

    response = await _update_aliases_query(
        id, ["alias1"], remove_existing=True
    )
    result = response.data["updateLectureAliases"]
    assert result["aliases"] == ["alias1"]

    response = await _update_aliases_query(id, [""])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _update_aliases_query(id, ["GBI"])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _update_aliases_query(
        id, ["A", "A"], remove_existing=True
    )
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _update_aliases_query(id, ["alias1"])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _update_aliases_query(id, [long_string])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "STRING_TOO_LARGE"

    random_id = uuid.uuid4()
    response = await _update_aliases_query(random_id, [])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "LECTURE"
    assert error["invalidId"] == str(random_id)

    response = await _update_aliases_query(random_id, ["alias1"])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "DUPLICATE_NAME"


async def _validate_lecture_query(l_id):
    query = f"""
        mutation {{
            validateLecture(lectureId: "{l_id}") {{
                ... on Lecture {{ validated }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_validate_lecture():
    id = (await _lecture_query("Unvalidated")).data["createLecture"]["id"]

    response = await _validate_lecture_query(id)
    result = response.data["validateLecture"]
    assert result["validated"]

    response = await _validate_lecture_query(id)
    result = response.data["validateLecture"]
    assert result["validated"]

    random_id = uuid.uuid4()
    response = await _validate_lecture_query(random_id)
    error = response.data["validateLecture"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "LECTURE"
    assert error["invalidId"] == str(random_id)


async def _delete_lecture_query(id):
    query = f"""
        mutation {{
            deleteLecture(lectureId: "{id}") {{
                {_lecture_result}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_delete_lecture():
    response = await _lecture_query("Lec A")
    lecture_id = response.data["createLecture"]["id"]

    response = await _delete_lecture_query(lecture_id)
    result = response.data["deleteLecture"]
    assert result["displayName"] == "Lec A"
    assert result["faculty"]["id"] == str(FACULTY_0)

    response = await _lecture_query("Lec B")
    lecture_id = response.data["createLecture"]["id"]
    response = await _update_aliases_query(lecture_id, "B")

    response = await _delete_lecture_query(lecture_id)
    result = response.data["deleteLecture"]
    assert result["displayName"] == "Lec B"
    assert result["aliases"] == ["B"]

    response = await _delete_lecture_query(LECTURE_0)
    error = response.data["deleteLecture"]
    assert error["errorCode"] == "LECTURE_STILL_REFERENCED"

    response = await _delete_lecture_query(lecture_id)
    error = response.data["deleteLecture"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "LECTURE"
    assert error["invalidId"] == str(lecture_id)

    response = await _delete_lecture_query(LECTURE_2)
    error = response.data["deleteLecture"]
    assert error["errorCode"] == "LECTURE_STILL_REFERENCED"


async def _unvalidated_examiner_query(name, prename=None, institute=None):
    prename_str = "null"
    if prename:
        prename_str = f'"{prename}"'
    institute_str = "null"
    if institute:
        institute_str = f'"{institute}"'
    query = f"""
        mutation {{
            createUnvalidatedExaminer(name: "{name}", prename: {prename_str},
                                      institute: {institute_str}) {{
                {_examiner_result}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_create_unvalidated_examiner():
    response = await _unvalidated_examiner_query("examiner x")
    result = response.data["createUnvalidatedExaminer"]
    assert result["displayName"] == "examiner x"
    assert result["prename"] is None
    assert result["institute"] is None
    assert result["validated"] is False

    response = await _unvalidated_examiner_query("examiner x", institute="inf")
    result = response.data["createUnvalidatedExaminer"]
    assert result["displayName"] == "examiner x (inf)"
    assert result["institute"] == "inf"

    response = await _unvalidated_examiner_query("")
    error = response.data["createUnvalidatedExaminer"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _unvalidated_examiner_query("examiner x")
    error = response.data["createUnvalidatedExaminer"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _unvalidated_examiner_query("examiner x", institute="inf")
    error = response.data["createUnvalidatedExaminer"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _unvalidated_examiner_query(long_string)
    error = response.data["createUnvalidatedExaminer"]
    assert error["errorCode"] == "STRING_TOO_LARGE"


async def _examiner_query(name, prename=None, institute=None, validated=True):
    prename_str = ""
    if prename:
        prename_str = f'prename: "{prename}",'
    institute_str = ""
    if institute:
        institute_str = f'institute: "{institute}",'
    query = f"""
        mutation {{
            createExaminer(data: {{
                name: "{name}",
                {prename_str}
                {institute_str}
            }}, validated: {str(validated).lower()}) {{
                {_examiner_result}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_create_examiner():
    response = await _examiner_query("examiner y")
    result = response.data["createExaminer"]
    assert result["displayName"] == "examiner y"
    assert result["prename"] is None
    assert result["institute"] is None
    assert result["validated"] is True

    response = await _examiner_query(
        "examiner y", prename="mr", validated=False
    )
    result = response.data["createExaminer"]
    assert result["displayName"] == "mr examiner y"
    assert result["prename"] == "mr"
    assert result["validated"] is False

    response = await _examiner_query("")
    error = response.data["createExaminer"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _examiner_query("examiner y")
    error = response.data["createExaminer"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _examiner_query("examiner y", prename="mr")
    error = response.data["createExaminer"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _examiner_query(long_string)
    error = response.data["createExaminer"]
    assert error["errorCode"] == "STRING_TOO_LARGE"


async def _update_examiner_query(
    e_id, name=None, prename=None, institute=None
):
    name_str = "null"
    if name is not None:
        name_str = f'"{name}"'
    prename_str = _update_input_to_str(prename)
    institute_str = _update_input_to_str(institute)
    query = f"""
        mutation {{
            updateExaminer(examinerId: "{e_id}",
                data: {{
                    name: {name_str},
                    prename: {prename_str},
                    institute: {institute_str},
                }}) {{
                    {_examiner_result_invalid_id}
                }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_update_examiner():
    id = (await _examiner_query("Tmp Examiner")).data["createExaminer"]["id"]

    response = await _update_examiner_query(id, "new name")
    result = response.data["updateExaminer"]
    assert result["displayName"] == "new name"
    assert result["name"] == "new name"
    assert result["prename"] is None
    assert result["institute"] is None
    assert result["validated"] is True

    response = await _update_examiner_query(
        id, "surname", {"value": "prename"}, {"value": "institute"}
    )
    result = response.data["updateExaminer"]
    assert result["displayName"] == "prename surname (institute)"

    response = await _update_examiner_query(
        id, "surname", None, {"value": None}
    )
    result = response.data["updateExaminer"]
    assert result["displayName"] == "prename surname"

    response = await _update_examiner_query(id)
    result = response.data["updateExaminer"]
    assert result["displayName"] == "prename surname"

    response = await _update_examiner_query(id, "")
    error = response.data["updateExaminer"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _update_examiner_query(id, "Worsch", {"value": None})
    error = response.data["updateExaminer"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _update_examiner_query(id, long_string)
    error = response.data["updateExaminer"]
    assert error["errorCode"] == "STRING_TOO_LARGE"

    random_id = uuid.uuid4()
    response = await _update_examiner_query(random_id, "ex x")
    error = response.data["updateExaminer"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "EXAMINER"
    assert error["invalidId"] == str(random_id)


async def _validate_examiner_query(e_id):
    query = f"""
        mutation {{
            validateExaminer(examinerId: "{e_id}") {{
                ... on Examiner {{ validated }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_validate_examiner():
    id = (await _examiner_query("Unvalidated")).data["createExaminer"]["id"]

    response = await _validate_examiner_query(id)
    result = response.data["validateExaminer"]
    assert result["validated"]

    response = await _validate_examiner_query(id)
    result = response.data["validateExaminer"]
    assert result["validated"]

    random_id = uuid.uuid4()
    response = await _validate_examiner_query(random_id)
    error = response.data["validateExaminer"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "EXAMINER"
    assert error["invalidId"] == str(random_id)


async def _delete_examiner_query(id):
    query = f"""
        mutation {{
            deleteExaminer(examinerId: "{id}") {{
                {_examiner_result_invalid_id}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_delete_examiner():
    response = await _examiner_query("Examiner A")
    examiner_id = response.data["createExaminer"]["id"]

    response = await _delete_examiner_query(examiner_id)
    result = response.data["deleteExaminer"]
    assert result["displayName"] == "Examiner A"

    response = await _delete_examiner_query(EXAMINER_0)
    error = response.data["deleteExaminer"]
    assert error["errorCode"] == "EXAMINER_STILL_REFERENCED"

    response = await _delete_examiner_query(examiner_id)
    error = response.data["deleteExaminer"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "EXAMINER"
    assert error["invalidId"] == str(examiner_id)


def _create_document_query(
    graphql_client,
    lectures,
    examiners,
    languages=["de"],
    public_comment=None,
    internal_comment=None,
    type="ORAL_EXAM",
    public=False,
    downloadable=False,
    rating="NEUTRAL",
    written_exam_data=None,
    filepath=MINIMAL_PDF,
    metadata=None,
    assert_no_errors=False,
):
    lecture_str = ", ".join([f'"{lec}"' for lec in lectures])
    examiner_str = ", ".join([f'"{ex}"' for ex in examiners])

    public_comment_str = ""
    if public_comment:
        public_comment_str = f'publicComment: "{public_comment}",'
    internal_comment_str = ""
    if internal_comment:
        internal_comment_str = f'internalComment: "{internal_comment}",'
    written_exam_data_str = ""
    if written_exam_data:
        written_exam_data_str = f"writtenExamData: {written_exam_data},"
    metadata_str = ""
    if metadata:
        metadata_str = f"metadata: {metadata},"

    query = f"""
        mutation($file: Upload) {{
            createDocument(data: {{
                date: "2022-01-01",
                semester: "WS 2021",
                languages: [{",".join(f'"{l}"' for l in languages)}],
                {public_comment_str}
                {internal_comment_str}
                type: {type},
                public: {str(public).lower()},
                downloadable: {str(downloadable).lower()},
                rating: {rating},
                lectureIds: [{lecture_str}],
                examinerIds: [{examiner_str}],
                {written_exam_data_str}
                {metadata_str}
            }}, file: $file) {{
                ... on Document {{
                    {_document_fields(False)}
                }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
                ... on FileTooLargeError {{
                    errorCode
                    maximumFileSize
                }}
                ... on MetadataError {{
                    errorCode
                    key
                    expectedType
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    files = None
    if filepath:
        files = {"file": open(filepath, "rb")}
    return graphql_client.query(
        query=query,
        variables={"file": None},
        files=files,
        assert_no_errors=assert_no_errors,
    )


def test_create_document_basic(graphql_client):
    with setup_config():
        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], filepath=None
        )
        result = response.data["createDocument"]
        assert result["type"] == "ORAL_EXAM"
        assert result["lectures"] == [{"id": str(LECTURE_0)}]
        assert result["examiners"] == [{"id": str(EXAMINER_0)}]
        assert result["public"] is False
        assert result["downloadable"] is False
        assert result["numPages"] is None
        assert not _file_exists()

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            type="WRITTEN_TRANSCRIPT",
            public=True, downloadable=True,
            public_comment="public", internal_comment="internal",
            written_exam_data="{solutionType: NONE}"
        )
        result = response.data["createDocument"]
        assert result["type"] == "WRITTEN_TRANSCRIPT"
        assert result["public"] is True
        assert result["downloadable"] is True
        assert result["numPages"] == 1
        assert _file_exists(result["id"])
        assert _file_exists(result["id"], ORIGINAL)


def _file_is_processed_pdf(document_id=DOCUMENT_0):
    with open(PROCESSED_FILE, 'rb') as file, open(MINIMAL_PDF, 'rb') as pdf:
        estimated = len(file.read())
        actual = len(cfg.files.file_handler.get_file(document_id).read())
        # the pdf processing is not idempotent, thus we only compare the size
        processed_is_correct = (
            0.9 * estimated <= actual and actual <= 1.1 * estimated
        )
        original_is_correct = cfg.files.file_handler.get_file(
            document_id, ORIGINAL
        ).read() == pdf.read()
        return processed_is_correct and original_is_correct


def test_create_document_invalid_ids(graphql_client):
    new_id = uuid.uuid4()
    with setup_config():
        response = _create_document_query(graphql_client, [], [EXAMINER_0])
        error = response.data["createDocument"]
        assert error["errorCode"] == "NO_LECTURE_PROVIDED"

        response = _create_document_query(graphql_client, [LECTURE_0], [])
        error = response.data["createDocument"]
        assert error["errorCode"] == "NO_EXAMINER_PROVIDED"
        assert not _file_exists()

        response = _create_document_query(
            graphql_client, [LECTURE_0, new_id], [EXAMINER_0]
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.LECTURE.name

        response = _create_document_query(
            graphql_client, [LECTURE_0], [new_id]
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.EXAMINER.name

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0, EXAMINER_0]
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "DUPLICATE_ID"
        assert not _file_exists()


def test_create_document_invalid_data(graphql_client):
    with setup_config(), override_config({
        "files.max_size": 100000
    }):
        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], languages=["xy"]
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "INVALID_LANGUAGE"

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], languages=["@!?"]
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "INVALID_LANGUAGE"

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], type="WRITTEN_EXAM"
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "INVALID_DOCUMENT_DATA"

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            public=True, filepath=None,
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "NO_FILE_AVAILABLE"

        response = _create_document_query(
            graphql_client, [LECTURE_1], [EXAMINER_0], public=True
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "LECTURE_NOT_VALIDATED"

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_1], public=True
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "EXAMINER_NOT_VALIDATED"

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], filepath=MEDIUM_PDF
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "FILE_TOO_LARGE"
        assert error["maximumFileSize"] == 100

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], filepath=TEXTFILE
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "PDF_PROCESSING"
        assert not _file_exists()

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], filepath=ZERO_PAGES
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "PDF_PROCESSING"
        assert not _file_exists()


@pytest.mark.asyncio
async def test_create_document_metadata(graphql_client):
    defs = {DocumentType.ORAL_EXAM: [
        MetaDefinition("key1", False, parse_meta_type("str")),
        MetaDefinition("key2", True, parse_meta_type("Semester")),
    ]}

    with setup_config(), override_config({
        "documents.metadata_handler": MetadataTestHandler(defs),
        "documents.metadata_opt_out_allowed": False,
        "documents.metadata_require_description": False,
        "documents.metadata_value_max_size": 256,
    }):
        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], filepath=None,
            metadata='[{key: "key1", value: {string: "testval"} }]',
        )
        result = response.data["createDocument"]
        assert result["type"] == "ORAL_EXAM"
        assert result["numPages"] is None
        assert result["metadata"][0] == {
            "key": "key1",
            "value": {"string": "testval", "json": '"testval"'},
            "type": "String",
        }
        assert not _file_exists(result["id"])

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "key1", value: {string: "testval"} }, '
            '{key: "key2", value: {semester: "WS2022"} }]',
        )
        result = response.data["createDocument"]
        assert result["type"] == "ORAL_EXAM"
        assert result["numPages"] == 2
        assert len(result["metadata"]) == 2
        assert {
            "key": "key1",
            "value": {"string": "testval", "json": '"testval"'},
            "type": "String",
        } in result["metadata"]
        assert {
            "key": "key2",
            "value": {"semester": "WS 2022", "json": '"WS 2022"'},
            "type": "Semester",
        } in result["metadata"]
        assert _file_exists(result["id"], ORIGINAL, pages=1)
        assert _file_exists(result["id"], pages=2)
        result = await _delete_document_query(result["id"])
        assert "id" in result.data["deleteDocument"]

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "METADATA_MISSING_KEY"
        assert error["key"] == "key1"
        assert error["expectedType"] == "String"
        assert not _file_exists()

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "key1", value: {string: ""} }]',
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "METADATA_MISSING_KEY"
        assert error["key"] == "key1"
        assert not _file_exists()

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "invalid", value: {string: "x"} }]',
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "METADATA_INVALID_KEY"
        assert error["key"] == "invalid"
        assert not _file_exists()

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], type="WRITTEN_EXAM",
            metadata='[{key: "key1", value: {string: "x"} }]',
            written_exam_data="{solutionType: NONE}",
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "METADATA_INVALID_KEY"
        assert error["key"] == "key1"
        assert not _file_exists()

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "key1", value: {int: 0} }]',
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "METADATA_TYPE_ERROR"
        assert error["key"] == "key1"
        assert not _file_exists()

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata=f'[{{key: "key1", value: {{string: "{long_string}"}} }}]',
        )
        error = response.data["createDocument"]
        assert error["errorCode"] == "METADATA_TOO_LARGE"
        assert error["key"] == "key1"
        assert not _file_exists()

        with override_config(
            "documents.metadata_opt_out_allowed", True
        ):
            response = _create_document_query(
                graphql_client, [LECTURE_0], [EXAMINER_0],
            )
            result = response.data["createDocument"]
            assert result["numPages"] == 1
            assert result["metadata"] == []
            assert _file_exists(result["id"], pages=1)

        defs = {DocumentType.WRITTEN_EXAM: [
            MetaDefinition("key1", False, parse_meta_type("int")),
        ]}
        with override_config(
            "documents.metadata_handler", MetadataTestHandler(defs)
        ):
            response = _create_document_query(
                graphql_client, [LECTURE_0], [EXAMINER_0], type="WRITTEN_EXAM",
                metadata='[{key: "key1", value: {int: 0} }]',
                written_exam_data="{solutionType: NONE}",
            )
            result = response.data["createDocument"]
            assert result["numPages"] == 2
            assert result["metadata"][0] == {
                "key": "key1",
                "value": {"int": 0, "json": "0"},
                "type": "Int",
            }
            assert _file_exists(result["id"], pages=2)


def _optional_str(value, quote=True):
    if value is not None:
        return f'"{value}"' if quote else value
    return "null"


def _update_str(value):
    if value is not None:
        return f'{{ value: {_optional_str(value["value"])} }}'
    return "null"


def _optional_bool(value):
    if value is not None:
        return f"{str(value).lower()}"
    return "null"


def _optional_list(values):
    if values is not None:
        return f"""[{", ".join([f'"{e}"' for e in values])}]"""
    return "null"


async def _update_document_data_query(
    document_id,
    lectures=None,
    examiners=None,
    date=None,
    semester=None,
    languages=None,
    public_comment=None,
    internal_comment=None,
    type=None,
    public=None,
    downloadable=None,
    rating=None,
    written_exam_data="null",
    metadata=None,
    delete_old=None,
):
    metadata_str = "null"
    if metadata:
        metadata_str = metadata
    query = f"""
        mutation {{
            updateDocumentData(
                documentId: "{str(document_id)}",
                data: {{
                    date: {_optional_str(date)},
                    semester: {_optional_str(semester)},
                    languages: {_optional_list(languages)},
                    publicComment: {_update_str(public_comment)},
                    internalComment: {_update_str(internal_comment)},
                    type: {_optional_str(type, quote=False)},
                    public: {_optional_bool(public)},
                    downloadable: {_optional_bool(downloadable)},
                    rating: {_optional_str(rating, quote=False)},
                    lectureIds: {_optional_list(lectures)},
                    examinerIds: {_optional_list(examiners)},
                    writtenExamData: {written_exam_data},
                    metadata: {metadata_str},
                    deleteOldMetadata: {str(bool(delete_old)).lower()},
            }}) {{
                ... on Document {{
                    {_document_fields(False)}
                }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
                ... on MetadataError {{
                    errorCode
                    key
                    expectedType
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_update_document_data_basic():
    response = await _update_document_data_query(DOCUMENT_0)
    result = response.data["updateDocumentData"]
    assert result["lectures"] == [{"id": str(LECTURE_0)}]
    assert result["examiners"] == [{"id": str(EXAMINER_0)}]
    assert result["public"] is False
    assert result["downloadable"] is False
    assert result["type"] == "ORAL_EXAM"

    response = await _update_document_data_query(
        DOCUMENT_0, date="2022-02-22",
        public_comment={"value": "abc"}, internal_comment={"value": "-"},
        lectures=[LECTURE_1], downloadable=True
    )
    result = response.data["updateDocumentData"]
    assert result["date"] == "2022-02-22"
    assert result["publicComment"] == "abc"
    assert result["internalComment"] == "-"
    assert result["lectures"] == [{"id": str(LECTURE_1)}]
    assert result["examiners"] == [{"id": str(EXAMINER_0)}]
    assert result["public"] is False
    assert result["downloadable"] is True

    response = await _update_document_data_query(
        DOCUMENT_0, semester="SS22", rating="EXCELLENT",
        public_comment=None, internal_comment={"value": None},
        lectures=[LECTURE_0], examiners=[EXAMINER_0], public=True
    )
    result = response.data["updateDocumentData"]
    assert result["semester"] == "SS 2022"
    assert result["rating"] == "EXCELLENT"
    assert result["publicComment"] == "abc"
    assert result["internalComment"] is None
    assert result["lectures"] == [{"id": str(LECTURE_0)}]
    assert result["examiners"] == [{"id": str(EXAMINER_0)}]
    assert result["public"] is True

    response = await _update_document_data_query(
        DOCUMENT_0, public_comment={"value": ""},
        examiners=[EXAMINER_1], public=False,
        type="WRITTEN_EXAM", written_exam_data='{solutionType: NONE}'
    )
    result = response.data["updateDocumentData"]
    assert result["publicComment"] is None
    assert result["lectures"] == [{"id": str(LECTURE_0)}]
    assert result["examiners"] == [{"id": str(EXAMINER_1)}]
    assert result["public"] is False
    assert result["type"] == "WRITTEN_EXAM"

    response = await _update_document_data_query(
        DOCUMENT_0, type="WRITTEN_MOCK", languages=["en"]
    )
    result = response.data["updateDocumentData"]
    assert result["type"] == "WRITTEN_MOCK"
    assert result["languages"] == ["en"]


@pytest.mark.asyncio
async def test_update_document_data_ids():
    new_id = uuid.uuid4()
    response = await _update_document_data_query(new_id)
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(new_id)
    assert error["dataKind"] == DataKind.DOCUMENT.name

    response = await _update_document_data_query(DOCUMENT_0, [], [EXAMINER_0])
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "NO_LECTURE_PROVIDED"

    response = await _update_document_data_query(DOCUMENT_0, [LECTURE_0], [])
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "NO_EXAMINER_PROVIDED"

    response = await _update_document_data_query(
        DOCUMENT_0, [new_id], [EXAMINER_0]
    )
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(new_id)
    assert error["dataKind"] == DataKind.LECTURE.name

    response = await _update_document_data_query(
        DOCUMENT_0, [LECTURE_0], [EXAMINER_0, new_id]
    )
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(new_id)
    assert error["dataKind"] == DataKind.EXAMINER.name

    response = await _update_document_data_query(
        DOCUMENT_0, [LECTURE_0], [EXAMINER_0, EXAMINER_0]
    )
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "DUPLICATE_ID"


@pytest.mark.asyncio
async def test_update_document_data_invalid_data():
    response = await _update_document_data_query(DOCUMENT_0, languages=["xz"])
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "INVALID_LANGUAGE"

    response = await _update_document_data_query(
        DOCUMENT_0, type="ORAL_EXAM", written_exam_data='{solutionType: NONE}'
    )
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "INVALID_DOCUMENT_DATA"

    await _update_document_data_query(DOCUMENT_0, type="ORAL_EXAM")
    response = await _update_document_data_query(
        DOCUMENT_0, type="WRITTEN_EXAM"
    )
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "INVALID_DOCUMENT_DATA"

    response = await _update_document_data_query(DOCUMENT_2, public=True)
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "NO_FILE_AVAILABLE"

    with database.connect() as con:
        con.execute(documents.update().where(
            documents.c.document_id == DOCUMENT_2
        ).values(num_pages=1))
        con.commit()

    response = await _update_document_data_query(
        DOCUMENT_2, examiners=[EXAMINER_1]
    )
    assert response.data is not None

    response = await _update_document_data_query(DOCUMENT_2, public=True)
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "EXAMINER_NOT_VALIDATED"

    response = await _update_document_data_query(
        DOCUMENT_2, examiners=[EXAMINER_0], public=True
    )
    assert response.data is not None

    response = await _update_document_data_query(
        DOCUMENT_2, lectures=[LECTURE_1]
    )
    error = response.data["updateDocumentData"]
    assert error["errorCode"] == "LECTURE_NOT_VALIDATED"


@pytest.mark.asyncio
async def test_update_document_data_metadata():
    defs = {DocumentType.ORAL_EXAM: [
        MetaDefinition("key1", False, parse_meta_type("str")),
        MetaDefinition("key2", True, parse_meta_type("int")),
    ], DocumentType.WRITTEN_EXAM: [
        MetaDefinition("key0", False, parse_meta_type("bool")),
        MetaDefinition("key2", True, parse_meta_type("int")),
    ], DocumentType.WRITTEN_MOCK: [
        MetaDefinition("key0", False, parse_meta_type("bool")),
    ]}

    with setup_config(setup_file=True), override_config({
        "documents.metadata_handler": MetadataTestHandler(defs),
        "documents.metadata_opt_out_allowed": False,
        "documents.metadata_require_description": False,
        "documents.metadata_value_max_size": 256,
    }):
        response = await _update_document_data_query(
            DOCUMENT_1, type="ORAL_EXAM", delete_old=True,
            metadata='[{key: "key1", value: {string: "x"} }]',
        )
        result = response.data["updateDocumentData"]
        assert result["type"] == "ORAL_EXAM"
        assert result["metadata"][0] == {
            "key": "key1",
            "value": {"string": "x", "json": '"x"'},
            "type": "String",
        }

        response = await _update_document_data_query(DOCUMENT_1)
        result = response.data["updateDocumentData"]
        assert result["metadata"][0] == {
            "key": "key1",
            "value": {"string": "x", "json": '"x"'},
            "type": "String",
        }

        response = await _update_document_data_query(
            DOCUMENT_1, metadata='[{key: "key2", value: {int: 0} }]',
        )
        result = response.data["updateDocumentData"]
        assert result["type"] == "ORAL_EXAM"
        assert len(result["metadata"]) == 2
        assert {
            "key": "key1",
            "value": {"string": "x", "json": '"x"'},
            "type": "String",
        } in result["metadata"]
        assert {
            "key": "key2",
            "value": {"int": 0, "json": "0"},
            "type": "Int",
        } in result["metadata"]

        response = await _update_document_data_query(
            DOCUMENT_1, type="WRITTEN_EXAM",
            metadata='[{key: "key0", value: {boolean: true} }]',
            written_exam_data="{solutionType: NONE}",
        )
        result = response.data["updateDocumentData"]
        assert result["type"] == "WRITTEN_EXAM"
        assert len(result["metadata"]) == 2
        assert {
            "key": "key0",
            "value": {"boolean": True, "json": "true"},
            "type": "Boolean",
        } in result["metadata"]
        assert {
            "key": "key2",
            "value": {"int": 0, "json": "0"},
            "type": "Int",
        } in result["metadata"]

        response = await _update_document_data_query(
            DOCUMENT_1, type="WRITTEN_EXAM",
            metadata='[{key: "key0", value: {boolean: true} }]',
            written_exam_data="{solutionType: NONE}",
        )
        result = response.data["updateDocumentData"]
        assert result["type"] == "WRITTEN_EXAM"
        assert len(result["metadata"]) == 2
        assert {
            "key": "key0",
            "value": {"boolean": True, "json": "true"},
            "type": "Boolean",
        } in result["metadata"]
        assert {
            "key": "key2",
            "value": {"int": 0, "json": "0"},
            "type": "Int",
        } in result["metadata"]

        response = await _update_document_data_query(
            DOCUMENT_1, delete_old=True,
            metadata='[{key: "key0", value: {boolean: false} }]',
        )
        result = response.data["updateDocumentData"]
        assert result["metadata"][0] == {
            "key": "key0",
            "value": {"boolean": False, "json": "false"},
            "type": "Boolean",
        }

        response = await _update_document_data_query(
            DOCUMENT_1, type="ORAL_EXAM",
            metadata='[{key: "key1", value: {string: "x"} }]',
        )
        result = response.data["updateDocumentData"]
        assert result["type"] == "ORAL_EXAM"
        assert result["metadata"][0] == {
            "key": "key1",
            "value": {"string": "x", "json": '"x"'},
            "type": "String",
        }

        # preserve metadata when changing the type
        response = await _update_document_data_query(
            DOCUMENT_1, type="WRITTEN_MOCK",
            written_exam_data="{solutionType: NONE}",
        )
        result = response.data["updateDocumentData"]
        assert result["metadata"][0] == {
            "key": "key0",
            "value": {"boolean": False, "json": "false"},
            "type": "Boolean",
        }

        with override_config("documents.metadata_opt_out_allowed", True):
            response = await _update_document_data_query(
                DOCUMENT_1, delete_old=True
            )
            result = response.data["updateDocumentData"]
            assert result["metadata"] == []

        response = await _update_document_data_query(
            DOCUMENT_1, type="ORAL_REEXAM"
        )
        result = response.data["updateDocumentData"]
        assert result["type"] == "ORAL_REEXAM"
        assert result["metadata"] == []

        # error cases
        response = await _update_document_data_query(
            DOCUMENT_1, type="ORAL_EXAM"
        )
        error = response.data["updateDocumentData"]
        assert error["errorCode"] == "METADATA_MISSING_KEY"
        assert error["key"] == "key1"
        assert error["expectedType"] == "String"

        response = await _update_document_data_query(
            DOCUMENT_1, type="ORAL_EXAM",
            metadata='[{key: "key1", value: {string: "x"} }]',
        )
        response = await _update_document_data_query(
            DOCUMENT_1, delete_old=True,
            metadata='[{key: "key2", value: {int: 1} }]',
        )
        error = response.data["updateDocumentData"]
        assert error["errorCode"] == "METADATA_MISSING_KEY"
        assert error["key"] == "key1"
        assert error["expectedType"] == "String"

        response = await _update_document_data_query(
            DOCUMENT_1,
            metadata='[{key: "key3", value: {int: 1} }]',
        )
        error = response.data["updateDocumentData"]
        assert error["errorCode"] == "METADATA_INVALID_KEY"
        assert error["key"] == "key3"

        response = await _update_document_data_query(
            DOCUMENT_1,
            metadata='[{key: "key1", value: {int: 1} }]',
        )
        error = response.data["updateDocumentData"]
        assert error["errorCode"] == "METADATA_TYPE_ERROR"
        assert error["key"] == "key1"
        assert error["expectedType"] == "String"

        response = await _update_document_data_query(
            DOCUMENT_1,
            metadata=f'[{{key: "key1", value: {{string: "{long_string}"}} }}]',
        )
        error = response.data["updateDocumentData"]
        assert error["errorCode"] == "METADATA_TOO_LARGE"
        assert error["key"] == "key1"


@pytest.mark.asyncio
async def test_update_document_data_new_file(graphql_client):
    defs = {DocumentType.ORAL_EXAM: [
        MetaDefinition("key", True, parse_meta_type("int")),
    ]}

    class MetadataUpdateTest(MetadataTestHandler):
        def should_generate_pdf(self, data):
            return len(data.metadata) > 0

        def should_update_pdf(self, data, update):
            return bool(update.metadata) or update.lecture_ids is not None

        def generate_pdf_from_metadata(self, data, output_path):
            n_pages = len(data.lecture_ids)
            with pikepdf.open(MINIMAL_PDF) as pdf:
                while n_pages > 1:
                    pdf.pages.append(pdf.pages[0])
                    n_pages -= 1
                pdf.save(output_path)

    with setup_config(setup_file=True), override_config({
        "documents.metadata_handler": MetadataUpdateTest(defs),
        "documents.metadata_opt_out_allowed": False,
        "documents.metadata_require_description": False,
    }):
        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], filepath=MINIMAL_PDF
        )
        result = response.data["createDocument"]
        document_id = result["id"]
        assert result["numPages"] == 1
        assert _file_exists(document_id, pages=1)

        response = await _update_document_data_query(
            document_id, metadata='[{key: "key", value: {int: 1} }]'
        )
        result = response.data["updateDocumentData"]
        assert result["numPages"] == 2
        assert _file_exists(document_id, pages=2)

        response = await _update_document_data_query(
            document_id, lectures=[LECTURE_0, LECTURE_1]
        )
        result = response.data["updateDocumentData"]
        assert result["numPages"] == 3
        assert _file_exists(document_id, pages=3)

        response = await _update_document_data_query(
            document_id, delete_old=True
        )
        result = response.data["updateDocumentData"]
        assert result["numPages"] == 3
        assert _file_exists(document_id, pages=3)

        response = await _update_document_data_query(
            document_id, lectures=[]
        )
        error = response.data["updateDocumentData"]
        assert error["errorCode"] == "NO_LECTURE_PROVIDED"
        # test that the file is correctly restored
        assert _file_exists(document_id, pages=3)

        # update only applies here
        response = await _update_document_data_query(
            document_id, lectures=[LECTURE_0]
        )
        result = response.data["updateDocumentData"]
        assert result["numPages"] == 1
        assert _file_exists(document_id, pages=1)


def _update_file_query(
    graphql_client,
    document_id,
    filepath=MINIMAL_PDF,
    assert_no_errors=True,
):
    query = f"""
        mutation($file: Upload) {{
            updateDocumentFile(documentId: "{document_id}", file: $file) {{
                ... on Document {{
                    {_document_fields(False)}
                }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
                ... on FileTooLargeError {{
                    errorCode
                    maximumFileSize
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """

    files = None
    if filepath:
        files = {"file": open(filepath, "rb")}
    return graphql_client.query(
        query=query,
        variables={"file": None},
        files=files,
        assert_no_errors=assert_no_errors,
    )


def test_update_document_file(graphql_client):
    defs = {DocumentType.ORAL_EXAM: [
        MetaDefinition("key1", False, parse_meta_type("str")),
    ]}

    new_id = uuid.uuid4()
    with setup_config(setup_file=True), override_config({
        "files.max_size": 100000,
        "documents.metadata_handler": MetadataTestHandler(defs),
        "documents.metadata_opt_out_allowed": True,
        "documents.metadata_require_description": False,
    }):
        assert _file_is_processed_pdf()
        response = _update_file_query(graphql_client, DOCUMENT_0, MINIMAL_PDF)
        result = response.data["updateDocumentFile"]
        assert result["id"] == str(DOCUMENT_0)
        assert result["numPages"] == 1
        assert _file_is_processed_pdf()

        response = _update_file_query(graphql_client, DOCUMENT_0, None)
        result = response.data["updateDocumentFile"]
        assert result["id"] == str(DOCUMENT_0)
        assert result["numPages"] is None
        assert not _file_exists(DOCUMENT_0)
        assert not _file_exists(DOCUMENT_0, ORIGINAL)

        # evil test to check whether orphaned files can be created
        class FailAfterSetFileHandler(DocumentTestFileHandler):
            def set_file(self, id, input, suffix=PROCESSED) -> None:
                super().set_file(id, input, suffix)
                if suffix == ORIGINAL:
                    raise RuntimeError()

        with override_config("files.file_handler", FailAfterSetFileHandler()):
            response = _update_file_query(
                graphql_client, DOCUMENT_0, MINIMAL_PDF, assert_no_errors=False
            )
            assert response.data is None
            assert not _file_exists(DOCUMENT_0)
            assert not _file_exists(DOCUMENT_0, ORIGINAL)

        response = _update_file_query(graphql_client, DOCUMENT_0, MINIMAL_PDF)
        result = response.data["updateDocumentFile"]
        assert result["id"] == str(DOCUMENT_0)
        assert _file_is_processed_pdf()

        response = _update_file_query(graphql_client, new_id, MINIMAL_PDF)
        error = response.data["updateDocumentFile"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["dataKind"] == "DOCUMENT"
        assert error["invalidId"] == str(new_id)
        assert _file_is_processed_pdf()

        response = _update_file_query(graphql_client, DOCUMENT_0, TEXTFILE)
        error = response.data["updateDocumentFile"]
        assert error["errorCode"] == "PDF_PROCESSING"
        assert _file_is_processed_pdf()

        response = _update_file_query(graphql_client, DOCUMENT_0, MEDIUM_PDF)
        error = response.data["updateDocumentFile"]
        assert error["errorCode"] == "FILE_TOO_LARGE"
        assert error["maximumFileSize"] == 100
        assert _file_is_processed_pdf()

        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            filepath=MINIMAL_PDF, public=True,
        )
        result = response.data["createDocument"]
        document_id = result["id"]
        assert _file_is_processed_pdf(document_id)

        response = _update_file_query(graphql_client, document_id, None)
        error = response.data["updateDocumentFile"]
        assert error["errorCode"] == "NO_FILE_AVAILABLE"
        assert _file_is_processed_pdf(document_id)

        with override_config("files.max_size", 100000000):
            # with metadata
            response = _create_document_query(
                graphql_client, [LECTURE_0], [EXAMINER_0],
                metadata='[{key: "key1", value: {string: "testval"} }]',
            )
            result = response.data["createDocument"]
            doc_id = result["id"]
            assert result["numPages"] == 2
            assert result["metadata"][0] == {
                "key": "key1",
                "value": {"string": "testval", "json": '"testval"'},
                "type": "String",
            }
            assert _file_exists(doc_id, pages=2)

            response = _update_file_query(graphql_client, doc_id, MEDIUM_PDF)
            result = response.data["updateDocumentFile"]
            assert result["numPages"] == 3
            assert result["metadata"][0] == {
                "key": "key1",
                "value": {"string": "testval", "json": '"testval"'},
                "type": "String",
            }
            assert _file_exists(result["id"], pages=3)

            response = _update_file_query(graphql_client, doc_id, None)
            result = response.data["updateDocumentFile"]
            assert result["numPages"] is None
            assert result["metadata"][0] == {
                "key": "key1",
                "value": {"string": "testval", "json": '"testval"'},
                "type": "String",
            }
            assert not _file_exists(result["id"])


def _update_file_query_incorrect_type(
    graphql_client, document_id, filepath=MINIMAL_PDF
):
    query = f"""
        mutation($file: Upload) {{
            updateDocumentFile(documentId: "{document_id}", file: [$file]) {{
                ... on Document {{
                    {_document_fields(False)}
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """

    files = {"file": open(filepath, "rb")}
    return graphql_client.query(
        query=query,
        variables={"file": None},
        files=files,
        assert_no_errors=False,
    )


def test_upload_list_reports_type_error(graphql_client):
    response = _update_file_query_incorrect_type(
        graphql_client, DOCUMENT_0
    )
    assert response.data is None
    [error] = response.errors
    assert "Internal error" not in error["message"]
    assert "type" in error["message"]


async def _delete_document_query(id, delete_from_orders=False):
    query = f"""
        mutation {{
            deleteDocument(
                documentId: "{id}",
                deleteFromOrders:{str(delete_from_orders).lower()}
            ) {{
                ... on Document {{
                    {_document_fields(True)}
                }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_delete_document(graphql_client):
    with setup_config(True):
        response = _create_document_query(
            graphql_client, [LECTURE_0], [EXAMINER_0]
        )
        document_id = response.data["createDocument"]["id"]

        response = await _delete_document_query(document_id)
        result = response.data["deleteDocument"]
        assert result["id"] == document_id
        assert not _file_exists(document_id)
        assert not _file_exists(document_id, ORIGINAL)

        response = await _delete_document_query(document_id)
        error = response.data["deleteDocument"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(document_id)
        assert error["dataKind"] == DataKind.DOCUMENT.name

        response = await _delete_document_query(DOCUMENT_3)
        error = response.data["deleteDocument"]
        assert error["errorCode"] == "DOCUMENT_STILL_REFERENCED"
        assert _file_is_processed_pdf(DOCUMENT_3)

        response = await _delete_document_query(
            DOCUMENT_3, delete_from_orders=True
        )
        result = response.data["deleteDocument"]
        assert result["id"] == str(DOCUMENT_3)
        assert not _file_exists(DOCUMENT_3)
        assert not _file_exists(DOCUMENT_3, ORIGINAL)

        response = await _delete_document_query(document_id)
        error = response.data["deleteDocument"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(document_id)
        assert error["dataKind"] == DataKind.DOCUMENT.name
