import os
import uuid
from contextlib import contextmanager

import pytest
from starlette.testclient import TestClient
from strawberry.asgi import GraphQL
from strawberry.asgi.test import GraphQLTestClient
from strawberry.schema import Schema

from squeak_api import cfg, database
from squeak_api.context import GQLContext
from squeak_api.database import (document_examiner, document_lecture,
                                 documents, exam_requests, examiners,
                                 faculties, lectures)
from squeak_api.document import DocumentType
from squeak_api.error import DataKind
from squeak_api.files import ORIGINAL, PROCESSED
from squeak_api.files.default_file_handler import DefaultFileHandler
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


class DocumentTestFileHandler(DefaultFileHandler):
    def __init__(self):
        super().__init__({"file-path": "."})

    def _folder(self, id) -> str:
        return TEST_FOLDER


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


class GraphQLWithContext(GraphQL):
    def __init__(self, schema: Schema):
        super().__init__(schema, graphiql=False)

    async def get_context(self, request, response=None) -> GQLContext:
        return _context()


@pytest.fixture()
def graphql_client():
    application = GraphQLWithContext(schema)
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
            exam_requests.insert(),
            [create_request(REQUEST_0, DOCUMENT_0)],
        )
        con.commit()


def _create_request_query(
    graphql_client,
    state,
    lectures,
    examiners,
    public_comment=None,
    internal_comment=None,
    type="ORAL_EXAM",
    public=False,
    downloadable=False,
    rating="NEUTRAL",
    written_exam_data="null",
    filepath=MINIMAL_PDF,
    asserts_errors=True,
):
    lecture_str = ", ".join([f'"{lec}"' for lec in lectures])
    examiner_str = ", ".join([f'"{ex}"' for ex in examiners])

    public_comment_str = "null"
    if public_comment:
        public_comment_str = f'"{public_comment}"'
    internal_comment_str = "null"
    if internal_comment:
        internal_comment_str = f'"{internal_comment}"'

    query = f"""
        mutation($file: Upload) {{
            createExamRequest(state: {state},
                data: {{
                    date: "2022-01-01",
                    semester: "WS 2021",
                    publicComment: {public_comment_str},
                    internalComment: {internal_comment_str},
                    type: {type},
                    public: {str(public).lower()},
                    downloadable: {str(downloadable).lower()},
                    rating: {rating},
                    lectureIds: [{lecture_str}],
                    examinerIds: [{examiner_str}],
                    writtenExamData: {written_exam_data}
            }}, file: $file) {{
                ... on ExamRequest {{
                    state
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
        asserts_errors=asserts_errors,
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
