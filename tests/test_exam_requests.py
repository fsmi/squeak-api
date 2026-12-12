import os
import shutil
import uuid
from contextlib import contextmanager

import pytest
from starlette.testclient import TestClient
from strawberry.asgi.test import GraphQLTestClient

from squeak_api import cfg, database
from squeak_api.context import GQLContext, GraphQLWithContext
from squeak_api.database import (document_examiner, document_lecture,
                                 documents, exam_requests, examiners,
                                 faculties, lectures, users)
from squeak_api.document import DocumentType
from squeak_api.error import DataKind
from squeak_api.files import ORIGINAL, PROCESSED
from squeak_api.files.default_file_handler import DefaultFileHandler
from squeak_api.metadata_handling import MetadataHandler
from squeak_api.metadata_typing import MetaDefinition, parse_meta_type
from squeak_api.permission import Permission
from squeak_api.schema import schema
from tests.utils.config import override_config
from tests.utils.general import tempdir

from .test_db import (create_document, create_examiner, create_lecture,
                      create_request, setup_db)
from .utils.auth import context_with_permissions

MINIMAL_PDF = os.path.abspath(f"{__package__}/resources/minimal.pdf")
MEDIUM_PDF = os.path.abspath(f"{__package__}/resources/document.pdf")
TEXTFILE = os.path.abspath(f"{__package__}/resources/textfile")

TEST_FOLDER = "documents"

DOCUMENT_0 = uuid.uuid4()
FACULTY_0 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
REQUEST_0 = uuid.uuid4()

long_string = "".join(["x" for x in range(0, 1000)])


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


def _file_exists(document_id=None, suffix=PROCESSED) -> bool:
    if not os.path.exists(TEST_FOLDER):
        return False
    if document_id is None:
        return len(os.listdir(TEST_FOLDER)) > 0

    try:
        cfg.files.file_handler.get_file(document_id, suffix)
        return True
    except FileNotFoundError:
        return False


@contextmanager
def setup_config():
    with tempdir() as tmpdir, override_config(
        {
            "files.file_handler": DocumentTestFileHandler(),
            "documents.allowed_exam_request_types": [
                DocumentType.ORAL_EXAM,
                DocumentType.WRITTEN_EXAM,
            ],
        }
    ):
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
            ],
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
            [create_document(DOCUMENT_0, "oral", data={}, published_on=None)],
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
            users.insert(),
            [{"identifier": "testuser", "role": "clerk", "display_name": "Testuser"}]
        )
        con.execute(
            exam_requests.insert(),
            [create_request(REQUEST_0, DOCUMENT_0)],
        )
        con.commit()


def _create_request_query(
    graphql_client,
    state,
    lectures,
    examiners,
    language="de",
    public_comment=None,
    internal_comment=None,
    type="ORAL_EXAM",
    public=False,
    downloadable=False,
    rating="NEUTRAL",
    written_exam_data="null",
    filepath=MINIMAL_PDF,
    metadata=None,
    assert_no_errors=True,
):
    lecture_str = ", ".join([f'"{lec}"' for lec in lectures])
    examiner_str = ", ".join([f'"{ex}"' for ex in examiners])

    public_comment_str = "null"
    if public_comment:
        public_comment_str = f'"{public_comment}"'
    internal_comment_str = "null"
    if internal_comment:
        internal_comment_str = f'"{internal_comment}"'
    metadata_str = "null"
    if metadata:
        metadata_str = metadata

    query = f"""
        mutation($file: Upload) {{
            createExamRequest(state: {state},
                data: {{
                    date: "2022-01-01",
                    semester: "WS 2021",
                    languages: ["{language}"],
                    publicComment: {public_comment_str},
                    internalComment: {internal_comment_str},
                    type: {type},
                    public: {str(public).lower()},
                    downloadable: {str(downloadable).lower()},
                    rating: {rating},
                    lectureIds: [{lecture_str}],
                    examinerIds: [{examiner_str}],
                    writtenExamData: {written_exam_data},
                    metadata: {metadata_str},
            }}, file: $file) {{
                ... on ExamRequest {{
                    state
                    assignedUser {{
                        identifier
                        displayName
                    }}
                    document {{
                        id
                        public
                        publicComment
                        downloadable
                        type
                        examiners {{
                            id
                        }}
                        lectures {{
                            id
                        }}
                        metadata {{
                            key
                            value {{
                                json
                            }}
                        }}
                    }}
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


def test_create_request_basic(graphql_client):
    with setup_config():
        response = _create_request_query(
            graphql_client, "NEW", [LECTURE_0], [EXAMINER_0], filepath=None
        )
        result = response.data["createExamRequest"]
        assert result["state"] == "NEW"
        document = result["document"]
        assert document["type"] == "ORAL_EXAM"
        assert document["lectures"] == [{"id": str(LECTURE_0)}]
        assert document["examiners"] == [{"id": str(EXAMINER_0)}]
        assert document["public"] is False
        assert document["downloadable"] is False
        assert not _file_exists()

        response = _create_request_query(
            graphql_client, "TODO",
            [LECTURE_0], [EXAMINER_0], type="WRITTEN_EXAM",
            public=True, public_comment="public",
            written_exam_data="{solutionType: NONE}",
        )
        result = response.data["createExamRequest"]
        assert result["state"] == "TODO"
        document = result["document"]
        assert document["type"] == "WRITTEN_EXAM"
        assert document["public"] is True
        assert document["publicComment"] == "public"
        assert _file_exists(document["id"])
        assert _file_exists(document["id"], ORIGINAL)


def test_create_request_invalid_ids(graphql_client):
    new_id = uuid.uuid4()
    with setup_config():
        response = _create_request_query(
            graphql_client, "NEW", [], [EXAMINER_0]
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "NO_LECTURE_PROVIDED"

        response = _create_request_query(
            graphql_client, "NEW", [LECTURE_0], []
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "NO_EXAMINER_PROVIDED"
        assert not _file_exists()

        response = _create_request_query(
            graphql_client, "NEW", [new_id], [EXAMINER_0]
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.LECTURE.name

        response = _create_request_query(
            graphql_client, "NEW", [LECTURE_0], [EXAMINER_0, new_id]
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.EXAMINER.name

        response = _create_request_query(
            graphql_client, "NEW", [LECTURE_0, LECTURE_0], [EXAMINER_0]
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "DUPLICATE_ID"
        assert not _file_exists()


def test_create_request_invalid_data(graphql_client):
    with setup_config(), override_config({"files.max_size": 100000}):
        response = _create_request_query(
            graphql_client, "DONE", [LECTURE_0], [EXAMINER_0], language="fr"
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "INVALID_LANGUAGE"

        response = _create_request_query(
            graphql_client, "DONE", [LECTURE_0], [EXAMINER_0],
            type="ORAL_EXAM", written_exam_data="{solutionType: NONE}",
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "INVALID_DOCUMENT_DATA"

        response = _create_request_query(
            graphql_client, "DONE", [LECTURE_0], [EXAMINER_0],
            type="ORAL_REEXAM",
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "INVALID_TYPE_FOR_EXAM_REQUEST"

        response = _create_request_query(
            graphql_client, "DONE", [LECTURE_0], [EXAMINER_0],
            public=True, filepath=None,
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "NO_FILE_AVAILABLE"

        response = _create_request_query(
            graphql_client, "DONE", [LECTURE_1], [EXAMINER_0], public=True
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "LECTURE_NOT_VALIDATED"

        response = _create_request_query(
            graphql_client, "DONE", [LECTURE_0], [EXAMINER_1], public=True
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "EXAMINER_NOT_VALIDATED"

        response = _create_request_query(
            graphql_client, "DONE",
            [LECTURE_0], [EXAMINER_0], filepath=MEDIUM_PDF,
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "FILE_TOO_LARGE"
        assert error["maximumFileSize"] == 100

        response = _create_request_query(
            graphql_client, "DONE",
            [LECTURE_0], [EXAMINER_0], filepath=TEXTFILE,
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "PDF_PROCESSING"
        assert not _file_exists()


def test_create_request_metadata(graphql_client):
    defs = {DocumentType.ORAL_EXAM: [
        MetaDefinition("key1", False, parse_meta_type("str")),
    ]}

    with setup_config(), override_config({
        "documents.metadata_handler": MetadataTestHandler(defs),
        "documents.metadata_opt_out_allowed": False,
        "documents.metadata_require_description": False,
        "documents.metadata_value_max_size": 256,
    }):
        response = _create_request_query(
            graphql_client, "NEW", [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "key1", value: {string: "testval"} }]',
        )
        result = response.data["createExamRequest"]["document"]
        assert result["metadata"][0] == {
            "key": "key1",
            "value": {"json": '"testval"'},
        }
        assert _file_exists(result["id"])

        response = _create_request_query(
            graphql_client, "NEW", [LECTURE_0], [EXAMINER_0],
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "METADATA_MISSING_KEY"

        response = _create_request_query(
            graphql_client, "NEW", [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "key1", value: {int: 0} }]',
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "METADATA_TYPE_ERROR"

        response = _create_request_query(
            graphql_client, "NEW", [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "keyX", value: {int: 0} }]',
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "METADATA_INVALID_KEY"

        response = _create_request_query(
            graphql_client, "NEW", [LECTURE_0], [EXAMINER_0],
            metadata=f'[{{key: "key1", value: {{string: "{long_string}"}} }}]',
        )
        error = response.data["createExamRequest"]
        assert error["errorCode"] == "METADATA_TOO_LARGE"


async def _archive_request_query(request_id, archived):
    query = f"""
        mutation {{
            archiveExamRequest(
                requestId: "{request_id}", archived: {str(archived).lower()}
            ) {{
                ... on ExamRequest {{
                    id
                    state
                    archived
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


# Note: this test must run before test_update_request_state, because it
# asserts the initial archived state of REQUEST_0.
@pytest.mark.asyncio
async def test_archive_exam_request():
    with database.connect() as con:
        row = con.execute(
            exam_requests.select().where(
                exam_requests.c.request_id == REQUEST_0
            )
        ).one()
        assert row.archived is False

    # archive the request
    response = await _archive_request_query(REQUEST_0, True)
    result = response.data["archiveExamRequest"]
    assert result["id"] == str(REQUEST_0)
    assert result["state"] == "NEW"
    assert result["archived"] is True

    with database.connect() as con:
        row = con.execute(
            exam_requests.select().where(
                exam_requests.c.request_id == REQUEST_0
            )
        ).one()
        assert row.archived is True

    # unarchive the request again
    response = await _archive_request_query(REQUEST_0, False)
    result = response.data["archiveExamRequest"]
    assert result["id"] == str(REQUEST_0)
    assert result["archived"] is False

    with database.connect() as con:
        row = con.execute(
            exam_requests.select().where(
                exam_requests.c.request_id == REQUEST_0
            )
        ).one()
        assert row.archived is False

    unknown_id = uuid.uuid4()
    response = await _archive_request_query(unknown_id, True)
    error = response.data["archiveExamRequest"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(unknown_id)
    assert error["dataKind"] == DataKind.EXAM_REQUEST.name


async def _update_request_state_query(request_id, state):
    query = f"""
        mutation {{
            updateExamRequestState(
                requestId: "{request_id}", state: {state}
            ) {{
                ... on ExamRequest {{
                    state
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
async def test_update_request_state():
    response = await _update_request_state_query(REQUEST_0, "TODO")
    result = response.data["updateExamRequestState"]
    assert result["state"] == "TODO"

    new_id = uuid.uuid4()
    response = await _update_request_state_query(new_id, "DONE")
    error = response.data["updateExamRequestState"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(new_id)
    assert error["dataKind"] == DataKind.EXAM_REQUEST.name


async def _assign_user_query(request_id, username):
    username_str = "null"
    if username is not None:
        username_str = f'"{username}"'

    query = f"""
        mutation {{
            assignUserToExamRequest(
                requestId: "{request_id}",
                identifier: {username_str},
            ) {{
                ... on ExamRequest {{
                    assignedUser {{
                        identifier
                        displayName
                    }}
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
async def test_assign_user_to_exam_request():
    new_id = uuid.uuid4()
    with setup_config():
        response = await _assign_user_query(REQUEST_0, "testuser")
        result = response.data["assignUserToExamRequest"]
        assert result["assignedUser"] == {
            "identifier": "testuser", "displayName": "Testuser",
        }

        response = await _assign_user_query(REQUEST_0, None)
        result = response.data["assignUserToExamRequest"]
        assert result["assignedUser"] is None

        response = await _assign_user_query(REQUEST_0, "testuser")
        result = response.data["assignUserToExamRequest"]
        assert result["assignedUser"] == {
            "identifier": "testuser", "displayName": "Testuser",
        }

        response = await _assign_user_query(new_id, "testuser")
        error = response.data["assignUserToExamRequest"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.EXAM_REQUEST.name

        response = await _assign_user_query(REQUEST_0, "invalid")
        error = response.data["assignUserToExamRequest"]
        assert error["errorCode"] == "INVALID_CREDENTIALS"


async def _delete_request_query(request_id):
    query = f"""
        mutation {{
            deleteExamRequest(requestId: "{request_id}") {{
                ... on ExamRequest {{
                    id
                    state
                    archived
                    taskType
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
async def test_delete_exam_request():
    document_id = uuid.uuid4()
    request_id = uuid.uuid4()
    with database.connect() as con:
        con.execute(
            documents.insert(),
            [create_document(document_id, "oral", data={}, published_on=None)],
        )
        con.execute(
            document_lecture.insert(),
            [{"document_id": document_id, "lecture_id": LECTURE_0}],
        )
        con.execute(
            document_examiner.insert(),
            [{"document_id": document_id, "examiner_id": EXAMINER_0}],
        )
        con.execute(
            exam_requests.insert(),
            [create_request(request_id, document_id)],
        )
        con.commit()

    response = await _delete_request_query(request_id)
    result = response.data["deleteExamRequest"]
    assert result["id"] == str(request_id)
    assert result["state"] == "NEW"
    assert result["archived"] is False
    assert result["taskType"] == "EXAM_REQUEST"

    with database.connect() as con:
        assert con.execute(
            exam_requests.select().where(
                exam_requests.c.request_id == request_id
            )
        ).one_or_none() is None
        assert con.execute(
            documents.select().where(
                documents.c.document_id == document_id
            )
        ).one_or_none() is None

    unknown_id = uuid.uuid4()
    response = await _delete_request_query(unknown_id)
    error = response.data["deleteExamRequest"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["invalidId"] == str(unknown_id)
    assert error["dataKind"] == DataKind.EXAM_REQUEST.name
