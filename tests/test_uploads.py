import datetime
import os
import shutil
import uuid
from contextlib import contextmanager
from decimal import Decimal
from importlib import resources
from uuid import UUID

import pikepdf
import pytest
from starlette.testclient import TestClient
from strawberry.asgi.test import GraphQLTestClient

from squeak_api import cfg, database
from squeak_api.context import GQLContext, GraphQLWithContext
from squeak_api.database import (deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, examiners,
                                 faculties, lectures, order_document, orders,
                                 uploads, users)
from squeak_api.document import DocumentType
from squeak_api.error import DataKind
from squeak_api.files import ORIGINAL, PREVIEW, PROCESSED
from squeak_api.files.default_file_handler import DefaultFileHandler
from squeak_api.metadata_handling import MetadataHandler
from squeak_api.metadata_typing import MetaDefinition, parse_meta_type
from squeak_api.order import UploadState, UploadStateInput
from squeak_api.permission import Permission
from squeak_api.rewards.no_rewards import NoRewards
from squeak_api.scalars import Money
from tests.test_asgi import tempdir
from tests.test_db import (create_deposit, create_document, create_examiner,
                           create_lecture, create_order, create_upload,
                           setup_db)
from tests.utils.config import override_config

from .schematest import schema
from .utils.auth import context_with_permissions

MINIMAL_PDF = os.path.abspath(f"{__package__}/resources/minimal.pdf")
MEDIUM_PDF = os.path.abspath(f"{__package__}/resources/document.pdf")
TEXTFILE = os.path.abspath(f"{__package__}/resources/textfile")

TEST_FOLDER = "documents"

DOCUMENT_0 = uuid.uuid4()
DOCUMENT_1 = uuid.uuid4()
DOCUMENT_2 = uuid.uuid4()
DOCUMENT_3 = uuid.uuid4()
FACULTY_0 = uuid.uuid4()
FACULTY_1 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
LECTURE_2 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
EXAMINER_2 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()
DEPOSIT_1 = uuid.uuid4()
UPLOAD_0 = uuid.uuid4()
UPLOAD_1 = uuid.uuid4()
UPLOAD_2 = uuid.uuid4()
UPLOAD_3 = uuid.uuid4()
ORDER_0 = uuid.uuid4()

PAST_WEEK = datetime.datetime.now() - datetime.timedelta(days=7)

long_string = "".join(["x" for x in range(0, 1000)])

_upload_fields = """
    id
    tag
    state
    depositAvailable
    rewardAvailable
    rewardValue
    assignedUser {
        identifier
        displayName
    }
    deposit {
        id
    }
    document {
        id
        date
        semester
        languages
        public
        publishedOn
        downloadable
        type
        numPages
        faculty {
            id
        }
        examiners {
            id
        }
        lectures {
            id
        }
        metadata {
            key
            value {
                json
            }
        }
    }
"""


class GQLTestApplication(GraphQLWithContext):
    async def get_context(self, request, response) -> GQLContext:
        all_permissions = [p for p in Permission.__members__.values()]
        return context_with_permissions(all_permissions)


application = GQLTestApplication(schema)


class UploadTestFileHandler(DefaultFileHandler):
    def __init__(self, config):
        super().__init__({"file-path": "."})

    def _folder(self, id) -> str:
        return TEST_FOLDER

    def get_url(self, id, suffix=PROCESSED) -> str:
        return str(id)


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


class RewardAvailablePolicy(NoRewards):
    def reward_available(self, connection, upload_ids):
        return [True for _ in upload_ids]

    def reward_value(self, upload_id):
        return Money(Decimal(1))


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


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_uploads")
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
                create_lecture(LECTURE_2, "-", FACULTY_1, validated=False),
            ],
        )
        con.execute(
            examiners.insert(),
            [
                create_examiner(EXAMINER_0, "Prof. X"),
                create_examiner(EXAMINER_1, "Dr. Y"),
                create_examiner(EXAMINER_2, "-", validated=False),
            ],
        )
        con.execute(
            documents.insert(),
            [
                create_document(
                    DOCUMENT_0, "oral", data={}, published_on=None
                ),
                create_document(
                    DOCUMENT_1, "oral", data={}, published_on=None
                ),
                create_document(DOCUMENT_2),
                create_document(DOCUMENT_3, published_on=PAST_WEEK),
            ],
        )
        con.execute(
            deposits.insert(), [
                create_deposit(DEPOSIT_0, None, "test_tag"),
                create_deposit(DEPOSIT_1, None, "other_tag"),
            ],
        )
        con.execute(
            users.insert(),
            [{"identifier": "testuser", "role": "clerk", "display_name": "Testuser"}]
        )
        con.execute(
            uploads.insert(),
            [
                create_upload(
                    UPLOAD_0,
                    DOCUMENT_0,
                    user_identifier="u0",
                    state=UploadState.REJECTED,
                ),
                create_upload(
                    UPLOAD_1,
                    DOCUMENT_1,
                    user_identifier="u1",
                    state=UploadState.APPROVED,
                ),
                create_upload(
                    UPLOAD_2,
                    DOCUMENT_2,
                    state=UploadState.APPROVED,
                ),
                create_upload(
                    UPLOAD_3,
                    DOCUMENT_3,
                    state=UploadState.PENDING,
                ),
            ],
        )
        con.execute(
            orders.insert(),
            [create_order(ORDER_0)],
        )
        con.execute(
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_2, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_3, "lecture_id": LECTURE_0},
            ],
        )
        con.execute(
            document_examiner.insert(),
            [
                {"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_1, "examiner_id": EXAMINER_1},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_3, "examiner_id": EXAMINER_0},
            ],
        )
        con.execute(
            deposit_lecture.insert(),
            [
                {"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_0},
                {"deposit_id": DEPOSIT_1, "lecture_id": LECTURE_1},
            ],
        )
        con.execute(
            order_document.insert(),
            [{"order_id": ORDER_0, "document_id": DOCUMENT_0}],
        )
        con.commit()


@pytest.fixture()
def graphql_client():
    yield GraphQLTestClient(TestClient(application))


@contextmanager
def setup_config(setup_file: bool = False):
    with tempdir() as tmpdir:
        # write config
        with open(os.path.join(tmpdir, "config.cfg"), "w") as f, (
            resources.files(
                f"{__package__}.config"
            ).joinpath("test_uploads.cfg")
        ).open("r") as config:
            shutil.copyfileobj(config, f)
        cfg.initialize("squeak_api", "config.cfg")
        if setup_file:
            with open(MINIMAL_PDF, 'rb') as file:
                data = file.read()
                for doc in [DOCUMENT_0, DOCUMENT_1, DOCUMENT_2, DOCUMENT_3]:
                    cfg.files.file_handler.set_file(doc, data)
                    cfg.files.file_handler.set_file(doc, data, ORIGINAL)
        yield tmpdir


def _file_is_min_pdf(document_id=DOCUMENT_0):
    with open(MINIMAL_PDF, 'rb') as file:
        min_pdf = file.read()
        return cfg.files.file_handler.get_file(document_id).read() == min_pdf


def test_simple_request(graphql_client):
    with setup_config():
        query = """
            query {
                config {
                    siteName
                    documents {
                        allowedUploadTypes
                    }
                }
            }
        """
        result = graphql_client.query(query).data["config"]
        assert result["siteName"] == "Squeak"
        assert len(result["documents"]["allowedUploadTypes"]) == len(
            cfg.documents.allowed_upload_types
        )


def upload_query_by_tag(
    graphql_client,
    lectures,
    examiners,
    language="de",
    tag="abc",
    type="ORAL_EXAM",
    written_exam_data=None,
    filepath=MINIMAL_PDF,
    metadata=None,
    assert_no_errors=True,
):
    lecture_str = ", ".join([f'"{lec}"' for lec in lectures])
    examiner_str = ", ".join([f'"{ex}"' for ex in examiners])
    written_exam_data_str = ""
    if written_exam_data:
        written_exam_data_str = f"writtenExamData: {written_exam_data},"
    metadata_str = ""
    if metadata:
        metadata_str = f"metadata: {metadata},"

    query = f"""
        mutation($file: Upload!) {{
            createUploadForTag(tag: "{tag}", data: {{
                date: "2022-01-01",
                semester: "WS 2021",
                languages: ["{language}"],
                type: {type},
                lectureIds: [{lecture_str}],
                examinerIds: [{examiner_str}],
                {written_exam_data_str}
                {metadata_str}
            }}, file: $file) {{
                ... on DocumentUpload {{
                    {_upload_fields}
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
                ... on StringTooLargeError {{
                    errorCode
                    maximumNumChars
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    return graphql_client.query(
        query=query,
        variables={"file": None},
        files={"file": open(filepath, "rb")},
        assert_no_errors=assert_no_errors,
    )


def test_upload_basic(graphql_client):
    with setup_config():
        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0], tag=""
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "EMPTY_TAG"
        assert not _file_exists()

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0]
        )
        result = response.data["createUploadForTag"]
        assert result["tag"] == "abc"
        assert result["depositAvailable"] is True
        assert result["document"]["type"] == "ORAL_EXAM"
        assert result["document"]["public"] is False
        assert result["document"]["downloadable"] is False
        assert _file_exists(result["document"]["id"])
        assert _file_exists(result["document"]["id"], ORIGINAL)

        response = upload_query_by_tag(
            graphql_client,
            [LECTURE_0],
            [EXAMINER_0],
            type="WRITTEN_EXAM",
            assert_no_errors=False,
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "INVALID_DOCUMENT_DATA"

        response = upload_query_by_tag(
            graphql_client,
            [LECTURE_1],
            [EXAMINER_1],
            type="WRITTEN_TRANSCRIPT",
            written_exam_data="{solutionType: OFFICIAL}",
        )
        result = response.data["createUploadForTag"]
        assert result["tag"] == "abc"
        assert result["document"]["type"] == "WRITTEN_TRANSCRIPT"
        assert _file_exists(result["document"]["id"])
        assert _file_exists(result["document"]["id"], ORIGINAL)


def test_missing_id(graphql_client):
    with setup_config():
        response = upload_query_by_tag(graphql_client, [], [EXAMINER_0])
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "NO_LECTURE_PROVIDED"

        response = upload_query_by_tag(graphql_client, [LECTURE_0], [])
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "NO_EXAMINER_PROVIDED"
        assert not _file_exists()


def test_invalid_or_duplicate_id(graphql_client):
    new_id = uuid.uuid4()
    with setup_config():
        response = upload_query_by_tag(graphql_client, [new_id], [EXAMINER_0])
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.LECTURE.name

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0, LECTURE_0], [EXAMINER_0]
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "DUPLICATE_ID"

        response = upload_query_by_tag(graphql_client, [LECTURE_0], [new_id])
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.EXAMINER.name

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0, EXAMINER_0]
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "DUPLICATE_ID"

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0, new_id], [EXAMINER_0]
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.LECTURE.name

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0, new_id]
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.EXAMINER.name
        assert not _file_exists()


def test_invalid_language_or_type(graphql_client):
    with setup_config(), override_config({
        "documents.allowed_upload_types": [DocumentType.ORAL_REEXAM],
    }):
        response = upload_query_by_tag(
            graphql_client,
            [LECTURE_0],
            [EXAMINER_0],
            language="fr",
            type="ORAL_REEXAM",
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "INVALID_LANGUAGE"
        assert not _file_exists()

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0], type="ORAL_EXAM"
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "INVALID_TYPE_FOR_UPLOAD"
        assert not _file_exists()

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0], type="ORAL_REEXAM",
        )
        result = response.data["createUploadForTag"]
        assert result["document"]["type"] == "ORAL_REEXAM"


def test_invalid_file(graphql_client):
    with setup_config():
        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0], filepath=MEDIUM_PDF
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "FILE_TOO_LARGE"
        assert error["maximumFileSize"] == 100

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0], filepath=TEXTFILE
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "PDF_PROCESSING"
        assert not _file_exists()


def test_string_size_exceeded(graphql_client):
    with setup_config():
        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0], tag=long_string
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "STRING_TOO_LARGE"
        assert (
            error["maximumNumChars"] >= 100 and error["maximumNumChars"] < 1000
        )
        assert not _file_exists()


def test_io_error(graphql_client):
    with setup_config():
        with open(TEST_FOLDER, "w") as file:
            file.write("dummy file")
        response = upload_query_by_tag(
            graphql_client,
            [LECTURE_0],
            [EXAMINER_0],
            filepath=MINIMAL_PDF,
            assert_no_errors=False,
        )
        assert response.data is None
        assert "error during file handling" in response.errors[0]["message"]


def test_create_upload_metadata(graphql_client):
    defs = {DocumentType.ORAL_EXAM: [
        MetaDefinition("key1", False, parse_meta_type("str")),
    ]}

    with setup_config(), override_config({
        "documents.metadata_handler": MetadataTestHandler(defs),
        "documents.metadata_opt_out_allowed": False,
        "documents.metadata_require_description": False,
        "documents.metadata_value_max_size": 256,
    }):
        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "key1", value: {string: "testval"} }]',
        )
        result = response.data["createUploadForTag"]["document"]
        assert result["metadata"][0] == {
            "key": "key1",
            "value": {"json": '"testval"'},
        }
        assert _file_exists(result["id"], pages=2)

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0],
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "METADATA_MISSING_KEY"

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "key1", value: {boolean: false} }]',
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "METADATA_TYPE_ERROR"

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "keyX", value: {boolean: false} }]',
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "METADATA_INVALID_KEY"

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata=f'[{{key: "key1", value: {{string: "{long_string}"}} }}]',
        )
        error = response.data["createUploadForTag"]
        assert error["errorCode"] == "METADATA_TOO_LARGE"


def upload_query_by_deposit(
    graphql_client, lectures, examiners, deposit, filepath=MINIMAL_PDF
):
    lecture_str = ", ".join([f'"{lec}"' for lec in lectures])
    examiner_str = ", ".join([f'"{ex}"' for ex in examiners])

    query = f"""
        mutation($file: Upload!) {{
            createUploadForDeposit(depositId: "{deposit}", data: {{
                date: "2022-01-01",
                semester: "WS 2021",
                languages: ["de"],
                type: ORAL_EXAM,
                lectureIds: [{lecture_str}],
                examinerIds: [{examiner_str}]
            }}, file: $file) {{
                ... on DocumentUpload {{
                    {_upload_fields}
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
    return graphql_client.query(
        query=query,
        variables={"file": None},
        files={"file": open(filepath, "rb")},
    )


def test_by_deposit(graphql_client):
    with setup_config():
        response = upload_query_by_deposit(
            graphql_client, [LECTURE_0], [EXAMINER_0], uuid.uuid4()
        )
        error = response.data["createUploadForDeposit"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["dataKind"] == DataKind.DEPOSIT.name
        assert not _file_exists()

        response = upload_query_by_deposit(
            graphql_client, [LECTURE_0, LECTURE_0], [EXAMINER_0], DEPOSIT_0
        )
        error = response.data["createUploadForDeposit"]
        assert error["errorCode"] == "DUPLICATE_ID"
        assert not _file_exists()

        response = upload_query_by_deposit(
            graphql_client, [LECTURE_0], [EXAMINER_0], DEPOSIT_0
        )
        result = response.data["createUploadForDeposit"]
        assert result["tag"] == "test_tag"
        assert result["document"]["public"] is False
        assert result["document"]["downloadable"] is False
        assert _file_exists(result["document"]["id"])
        assert _file_exists(result["document"]["id"], ORIGINAL)

        response = upload_query_by_deposit(
            graphql_client, [LECTURE_0], [EXAMINER_0], DEPOSIT_0
        )
        error = response.data["createUploadForDeposit"]
        assert error["errorCode"] == "DEPOSIT_ALREADY_REFERENCED"


def _update_data_query(graphql_client, upload, data: str, filepath):
    query = f"""
        mutation($file: Upload) {{
            updateUploadData(uploadId: "{upload}",
                             data: {data},
                             file: $file) {{
                ... on DocumentUpload {{
                    {_upload_fields}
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
    if filepath is not None:
        files = {"file": open(filepath, "rb")}
    return graphql_client.query(
        query=query, variables={"file": None}, files=files
    )


def update_data_query(
    graphql_client,
    upload,
    lectures=None,
    examiners=None,
    filepath=None,
    date=None,
    semester=None,
    language=None,
    type=None,
    written_exam_data="null",
    metadata=None,
    delete_old=None,
):
    lecture_str = "null"
    if lectures is not None:
        lecture_str = f"""[{", ".join([f'"{lec}"' for lec in lectures])}]"""
    examiner_str = "null"
    if examiners is not None:
        examiner_str = f"""[{", ".join([f'"{ex}"' for ex in examiners])}]"""
    date_str = "null"
    if date:
        date_str = f'"{date}"'
    semester_str = "null"
    if semester:
        semester_str = f'"{semester}"'
    language_str = "null"
    if language:
        language_str = f'["{language}"]'
    metadata_str = "null"
    if metadata:
        metadata_str = metadata
    data = f"""
    {{
        date: {date_str},
        semester: {semester_str},
        languages: {language_str},
        type: {type or "null"},
        lectureIds: {lecture_str},
        examinerIds: {examiner_str},
        writtenExamData: {written_exam_data},
        metadata: {metadata_str},
        deleteOldMetadata: {str(bool(delete_old)).lower()},
    }}
    """
    return _update_data_query(graphql_client, upload, data, filepath)


def update_data_query_no_data(graphql_client, upload, filepath=None):
    query = f"""
        mutation($file: Upload) {{
            updateUploadData(uploadId: "{upload}", file: $file) {{
                ... on DocumentUpload {{
                    {_upload_fields}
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
    if filepath is not None:
        files = {"file": open(filepath, "rb")}
    return graphql_client.query(
        query=query, variables={"file": None}, files=files
    )


def test_update_data_basic(graphql_client):
    with setup_config(True), override_config({
        "files.max_size_public_upload": 1000000
    }):
        response = update_data_query_no_data(graphql_client, UPLOAD_0)
        result = response.data["updateUploadData"]
        document = result["document"]
        assert result["tag"] == "u0"
        assert result["state"] == "PENDING"
        assert document["id"] == str(DOCUMENT_0)
        assert _file_is_min_pdf()

        date = "2020-02-20"
        semester = "WS 2020"
        response = update_data_query(
            graphql_client,
            UPLOAD_0,
            [LECTURE_1],
            [EXAMINER_1],
            date=date,
            semester=semester,
            type="WRITTEN_MOCK",
            written_exam_data="{solutionType: NONE}",
        )
        result = response.data["updateUploadData"]
        document = result["document"]
        assert result["tag"] == "u0"
        assert document["id"] == str(DOCUMENT_0)
        assert document["date"] == date
        assert document["semester"] == semester
        assert document["type"] == "WRITTEN_MOCK"
        assert document["lectures"] == [{"id": str(LECTURE_1)}]
        assert document["examiners"] == [{"id": str(EXAMINER_1)}]
        assert _file_is_min_pdf()

        response = update_data_query(
            graphql_client,
            UPLOAD_0,
            [LECTURE_0],
            language="en",
            type="ORAL_EXAM",
            filepath=MEDIUM_PDF,
        )
        result = response.data["updateUploadData"]
        document = result["document"]
        assert result["tag"] == "u0"
        assert document["languages"] == ["en"]
        assert document["id"] == str(DOCUMENT_0)
        assert document["type"] == "ORAL_EXAM"
        assert document["lectures"] == [{"id": str(LECTURE_0)}]
        assert (
            _file_exists(document["id"])
            and _file_exists(document["id"], ORIGINAL)
            and not _file_is_min_pdf()
        )

        response = update_data_query(graphql_client, UPLOAD_0, filepath=None)
        result = response.data["updateUploadData"]
        document = result["document"]
        assert document["type"] == "ORAL_EXAM"
        assert document["lectures"] == [{"id": str(LECTURE_0)}]
        assert (
            _file_exists(document["id"])
            and _file_exists(document["id"], ORIGINAL)
            and not _file_is_min_pdf()
        )

        response = update_data_query_no_data(
            graphql_client, UPLOAD_1, filepath=MEDIUM_PDF
        )
        result = response.data["updateUploadData"]
        document = result["document"]
        assert result["tag"] == "u1"
        assert result["state"] == "PENDING"
        assert document["id"] == str(DOCUMENT_1)
        assert (
            _file_exists(document["id"])
            and _file_exists(document["id"], ORIGINAL)
            and not _file_is_min_pdf(DOCUMENT_1)
        )

        response = update_data_query(graphql_client, UPLOAD_0, language="fr")
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "INVALID_LANGUAGE"

        response = update_data_query(
            graphql_client,
            UPLOAD_0,
            written_exam_data="{solutionType: NONE}",
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "INVALID_DOCUMENT_DATA"

        with override_config({"documents.allowed_upload_types": []}):
            response = update_data_query(
                graphql_client, UPLOAD_0, type="ORAL_EXAM",
            )
            error = response.data["updateUploadData"]
            assert error["errorCode"] == "INVALID_TYPE_FOR_UPLOAD"


def test_update_data_missing_id(graphql_client):
    with setup_config(True):
        response = update_data_query(
            graphql_client, UPLOAD_0, [], [EXAMINER_0]
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "NO_LECTURE_PROVIDED"

        response = update_data_query(graphql_client, UPLOAD_0, [LECTURE_0], [])
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "NO_EXAMINER_PROVIDED"

        response = update_data_query(
            graphql_client, UPLOAD_0, [], [EXAMINER_0], filepath=MINIMAL_PDF
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "NO_LECTURE_PROVIDED"
        assert _file_is_min_pdf()

        response = update_data_query(
            graphql_client, UPLOAD_0, [LECTURE_0], [], filepath=MINIMAL_PDF
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "NO_EXAMINER_PROVIDED"
        assert _file_is_min_pdf()


def test_update_data_invalid_or_duplicate_id(graphql_client):
    new_id = uuid.uuid4()
    with setup_config(True):
        response = update_data_query(
            graphql_client, UPLOAD_0, [LECTURE_0, new_id], [EXAMINER_0]
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.LECTURE.name

        response = update_data_query(
            graphql_client, UPLOAD_0, [LECTURE_0, LECTURE_0], [EXAMINER_0]
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "DUPLICATE_ID"

        response = update_data_query(
            graphql_client, UPLOAD_0, [LECTURE_0], [new_id]
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.EXAMINER.name

        response = update_data_query(
            graphql_client, UPLOAD_0, [LECTURE_0], [EXAMINER_0, EXAMINER_0]
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "DUPLICATE_ID"

        response = update_data_query(
            graphql_client,
            UPLOAD_0,
            [LECTURE_0],
            [EXAMINER_0, new_id],
            filepath=MINIMAL_PDF,
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.EXAMINER.name

        response = update_data_query(
            graphql_client,
            UPLOAD_0,
            [new_id],
            [EXAMINER_0],
            filepath=MINIMAL_PDF,
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.LECTURE.name
        assert _file_is_min_pdf()

        response = update_data_query_no_data(graphql_client, new_id)
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.UPLOAD.name

        response = update_data_query(
            graphql_client, new_id, [LECTURE_0], [EXAMINER_0]
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.UPLOAD.name
        assert _file_is_min_pdf()


def test_update_data_invalid_file(graphql_client):
    with setup_config(True):
        response = update_data_query_no_data(
            graphql_client, UPLOAD_0, filepath=MEDIUM_PDF
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "FILE_TOO_LARGE"
        assert (
            error["maximumFileSize"]
            == cfg.files.max_size_public_upload // 1000
        )

        response = update_data_query(
            graphql_client,
            UPLOAD_0,
            [LECTURE_0],
            [EXAMINER_0],
            filepath=TEXTFILE,
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "PDF_PROCESSING"
        assert _file_is_min_pdf()


def test_update_data_already_published(graphql_client):
    with setup_config(True):
        response = update_data_query_no_data(graphql_client, UPLOAD_2)
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "UPLOAD_ALREADY_PUBLISHED"
        assert _file_is_min_pdf()


def test_update_data_metadata(graphql_client):
    defs = {DocumentType.ORAL_EXAM: [
        MetaDefinition("key", False, parse_meta_type("int")),
        MetaDefinition("str", True, parse_meta_type("str")),
    ]}

    with setup_config(True), override_config({
        "documents.metadata_handler": MetadataTestHandler(defs),
        "documents.metadata_opt_out_allowed": True,
        "documents.metadata_require_description": False,
        "documents.metadata_value_max_size": 256,
    }):
        response = update_data_query(
            graphql_client, UPLOAD_0,
            metadata='[{key: "key", value: {int: 1} }]',
        )
        result = response.data["updateUploadData"]["document"]
        assert result["numPages"] == 2
        assert _file_exists(DOCUMENT_0, ORIGINAL, pages=1)
        assert _file_exists(DOCUMENT_0, pages=2)

        response = update_data_query(
            graphql_client, UPLOAD_0, delete_old=True, lectures=[]
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "NO_LECTURE_PROVIDED"
        # test that file is correctly restored no. 1
        assert _file_exists(DOCUMENT_0, pages=2)

        response = update_data_query(
            graphql_client, UPLOAD_0, delete_old=True, lectures=[],
            filepath=MINIMAL_PDF,
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "NO_LECTURE_PROVIDED"
        # test that file is correctly restored no. 2
        assert _file_exists(DOCUMENT_0, ORIGINAL, pages=1)
        assert _file_exists(DOCUMENT_0, pages=2)

        response = update_data_query(
            graphql_client, UPLOAD_0, delete_old=True
        )
        result = response.data["updateUploadData"]["document"]
        assert result["numPages"] == 1
        assert _file_exists(DOCUMENT_0, ORIGINAL, pages=1)
        assert _file_exists(DOCUMENT_0, pages=1)

        response = update_data_query(
            graphql_client, UPLOAD_0,
            metadata=f'[{{key: "str", value: {{string: "{long_string}"}} }}]',
        )
        error = response.data["updateUploadData"]
        assert error["errorCode"] == "METADATA_TOO_LARGE"

        with override_config("documents.metadata_opt_out_allowed", False):
            response = update_data_query(
                graphql_client, UPLOAD_0, metadata='[]'
            )
            error = response.data["updateUploadData"]
            assert error["errorCode"] == "METADATA_MISSING_KEY"


def update_assignment_query(graphql_client, kind, upload, arg):
    query = f"""
        mutation {{
            updateUpload{kind}(
                uploadId: "{upload}", {arg}
            ) {{
                ... on DocumentUpload {{
                    {_upload_fields}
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
    return graphql_client.query(query=query, variables={"file": None})


def update_tag_query(graphql_client, upload, tag):
    return update_assignment_query(
        graphql_client, "Tag", upload, f"tag: {tag}"
    )


def update_deposit_query(graphql_client, upload, deposit):
    return update_assignment_query(
        graphql_client, "Deposit", upload, f'depositId: "{deposit}"'
    )


def test_update_tag(graphql_client):
    new_id = uuid.uuid4()
    with setup_config():
        response = update_tag_query(graphql_client, UPLOAD_0, "null")
        result = response.data["updateUploadTag"]
        assert result["tag"] is None
        assert result["deposit"] is None

        response = update_tag_query(graphql_client, UPLOAD_0, '"xyz"')
        result = response.data["updateUploadTag"]
        assert result["tag"] == "xyz"
        assert result["deposit"] is None

        response = update_tag_query(graphql_client, UPLOAD_0, '""')
        error = response.data["updateUploadTag"]
        assert error["errorCode"] == "EMPTY_TAG"

        response = update_tag_query(graphql_client, new_id, "null")
        error = response.data["updateUploadTag"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.UPLOAD.name

        response = update_tag_query(
            graphql_client, UPLOAD_0, f'"{long_string}"'
        )
        error = response.data["updateUploadTag"]
        assert error["errorCode"] == "STRING_TOO_LARGE"


def test_update_deposit(graphql_client):
    new_id = uuid.uuid4()
    with setup_config():
        response = update_deposit_query(graphql_client, new_id, DEPOSIT_1)
        error = response.data["updateUploadDeposit"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.UPLOAD.name

        response = update_deposit_query(graphql_client, UPLOAD_0, DEPOSIT_1)
        result = response.data["updateUploadDeposit"]
        assert result["tag"] == "other_tag"
        assert result["deposit"]["id"] == str(DEPOSIT_1)

        response = update_deposit_query(graphql_client, UPLOAD_1, DEPOSIT_1)
        error = response.data["updateUploadDeposit"]
        assert error["errorCode"] == "DEPOSIT_ALREADY_REFERENCED"

        response = update_deposit_query(graphql_client, UPLOAD_0, new_id)
        error = response.data["updateUploadDeposit"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.DEPOSIT.name


def update_state_query(
    graphql_client,
    upload_id,
    upload_data,
    public=None,
):
    state = "null"
    if upload_data.state is not None:
        state = upload_data.state.name
    deposit_available = "null"
    if upload_data.deposit_available is not None:
        deposit_available = str(upload_data.deposit_available).lower()
    reward_available = "null"
    if upload_data.reward_available is not None:
        reward_available = str(upload_data.reward_available).lower()
    upload_data_str = f"""
    {{
        state: {state},
        depositAvailable: {deposit_available},
        rewardAvailable: {reward_available},
    }}
    """
    public_str = "null"
    if public is not None:
        public_str = str(public).lower()

    query = f"""
        mutation {{
            updateUploadState(
                uploadId: "{upload_id}",
                uploadInput: {upload_data_str},
                public: {public_str},
            ) {{
                ... on DocumentUpload {{
                    {_upload_fields}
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
    return graphql_client.query(query=query)


def test_update_upload_state(graphql_client):
    with setup_config():
        response = update_state_query(
            graphql_client, UPLOAD_3, UploadStateInput()
        )
        result = response.data["updateUploadState"]

        response = update_state_query(
            graphql_client,
            UPLOAD_3,
            UploadStateInput(state=UploadState.APPROVED),
        )
        result = response.data["updateUploadState"]
        assert result["state"] == "APPROVED"
        assert result["depositAvailable"]
        assert result["rewardAvailable"]
        assert result["rewardValue"] == Money(Decimal(1)).serialize()
        assert result["document"]["public"]

        response = update_state_query(
            graphql_client,
            UPLOAD_3,
            UploadStateInput(
                state=UploadState.REJECTED,
                deposit_available=False,
                reward_available=False,
            ),
            True,
        )
        result = response.data["updateUploadState"]
        assert result["state"] == "REJECTED"
        assert not result["depositAvailable"]
        assert not result["rewardAvailable"]
        assert result["document"]["public"]
        # assert that date is not overwritten
        assert result["document"]["publishedOn"] == str(PAST_WEEK.date())

        response = update_state_query(
            graphql_client, UPLOAD_3, UploadStateInput(), False
        )
        result = response.data["updateUploadState"]
        assert not result["document"]["public"]

        response = update_state_query(
            graphql_client, UPLOAD_3, UploadStateInput(), True
        )
        result = response.data["updateUploadState"]
        assert result["document"]["public"]
        assert result["document"]["publishedOn"] == str(datetime.date.today())


def test_update_upload_state_invalid(graphql_client):
    new_id = uuid.uuid4()
    with setup_config():
        response = update_state_query(
            graphql_client, new_id, UploadStateInput()
        )
        error = response.data["updateUploadState"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.UPLOAD.name

        response = upload_query_by_tag(
            graphql_client, [LECTURE_2], [EXAMINER_0]
        )
        upload_id = response.data["createUploadForTag"]["id"]
        response = update_state_query(
            graphql_client, upload_id, UploadStateInput(), True
        )
        error = response.data["updateUploadState"]
        assert error["errorCode"] == "LECTURE_NOT_VALIDATED"

        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_2]
        )
        upload_id = response.data["createUploadForTag"]["id"]
        response = update_state_query(
            graphql_client, upload_id, UploadStateInput(), True
        )
        error = response.data["updateUploadState"]
        assert error["errorCode"] == "EXAMINER_NOT_VALIDATED"


def assign_user_query(graphql_client, upload_id, username):
    username_str = "null"
    if username is not None:
        username_str = f'"{username}"'

    query = f"""
        mutation {{
            assignUserToUpload(
                uploadId: "{upload_id}",
                identifier: {username_str},
            ) {{
                ... on DocumentUpload {{
                    {_upload_fields}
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
    return graphql_client.query(query=query)


def test_assign_user_to_upload(graphql_client):
    new_id = uuid.uuid4()
    with setup_config():
        response = assign_user_query(graphql_client, UPLOAD_1, "testuser")
        result = response.data["assignUserToUpload"]
        assert result["assignedUser"] == {
            "identifier": "testuser", "displayName": "Testuser"
        }

        response = assign_user_query(graphql_client, UPLOAD_2, "testuser")
        result = response.data["assignUserToUpload"]
        assert result["assignedUser"] == {
            "identifier": "testuser", "displayName": "Testuser"
        }

        response = assign_user_query(graphql_client, UPLOAD_1, None)
        result = response.data["assignUserToUpload"]
        assert result["assignedUser"] is None

        response = assign_user_query(graphql_client, new_id, "testuser")
        error = response.data["assignUserToUpload"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == DataKind.UPLOAD.name

        response = assign_user_query(graphql_client, UPLOAD_2, "invalid")
        error = response.data["assignUserToUpload"]
        assert error["errorCode"] == "INVALID_CREDENTIALS"


def _delete_upload_query(graphql_client, id):
    query = f"""
        mutation {{
            deleteUpload(uploadId: "{id}") {{
                ... on DocumentUpload {{
                    {_upload_fields}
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
    return graphql_client.query(query=query)


def test_delete_upload(graphql_client):
    with setup_config(True):
        response = upload_query_by_tag(
            graphql_client, [LECTURE_0], [EXAMINER_0]
        )
        result = response.data["createUploadForTag"]
        upload_id = result["id"]
        document_id = result["document"]["id"]

        response = _delete_upload_query(graphql_client, upload_id)
        result = response.data["deleteUpload"]
        assert result["id"] == upload_id
        assert not _file_exists(document_id)
        assert not _file_exists(document_id, ORIGINAL)

        response = _delete_upload_query(graphql_client, UPLOAD_0)
        error = response.data["deleteUpload"]
        assert error["errorCode"] == "DOCUMENT_STILL_REFERENCED"
        assert _file_is_min_pdf(DOCUMENT_0)

        response = _delete_upload_query(graphql_client, UPLOAD_3)
        error = response.data["deleteUpload"]
        assert error["errorCode"] == "UPLOAD_ALREADY_PUBLISHED"
        assert _file_is_min_pdf(DOCUMENT_3)


def _preview_query(
    graphql_client,
    lectures,
    examiners,
    languages="de",
    type="ORAL_EXAM",
    written_exam_data="null",
    filepath=MINIMAL_PDF,
    metadata=None,
    assert_no_errors=True,
):
    lecture_str = ", ".join([f'"{lec}"' for lec in lectures])
    examiner_str = ", ".join([f'"{ex}"' for ex in examiners])
    metadata_str = "null"
    if metadata:
        metadata_str = metadata

    query = f"""
        mutation($file: Upload!) {{
            createPreview(data: {{
                date: "2022-01-01",
                semester: "WS 2021",
                languages: ["{languages}"],
                type: {type},
                lectureIds: [{lecture_str}],
                examinerIds: [{examiner_str}],
                writtenExamData: {written_exam_data},
                metadata: {metadata_str},
            }}, file: $file) {{
                ... on Preview {{
                    file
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
    return graphql_client.query(
        query=query,
        variables={"file": None},
        files={"file": open(filepath, "rb")},
        assert_no_errors=assert_no_errors,
    )


def test_create_preview(graphql_client):
    defs = {DocumentType.ORAL_EXAM: [
        MetaDefinition("key1", False, parse_meta_type("str")),
    ]}

    new_id = uuid.uuid4()
    with setup_config(), override_config({
        "documents.metadata_handler": MetadataTestHandler(defs),
        "documents.metadata_opt_out_allowed": False,
        "documents.metadata_require_description": False,
        "documents.metadata_value_max_size": 256,
    }):
        response = _preview_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], type="ORAL_REEXAM"
        )
        result = response.data["createPreview"]
        assert _file_exists(UUID(result["file"]), suffix=PREVIEW, pages=1)

        response = _preview_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "key1", value: {string: "testval"} }]',
        )
        result = response.data["createPreview"]
        assert _file_exists(UUID(result["file"]), suffix=PREVIEW, pages=2)

        response = _preview_query(
            graphql_client, [], [EXAMINER_0], type="ORAL_REEXAM"
        )
        error = response.data["createPreview"]
        assert error["errorCode"] == "NO_LECTURE_PROVIDED"

        response = _preview_query(
            graphql_client, [LECTURE_0], [], type="ORAL_REEXAM"
        )
        error = response.data["createPreview"]
        assert error["errorCode"] == "NO_EXAMINER_PROVIDED"

        response = _preview_query(
            graphql_client, [LECTURE_0, LECTURE_0], [EXAMINER_0],
            type="ORAL_REEXAM"
        )
        error = response.data["createPreview"]
        assert error["errorCode"] == "DUPLICATE_ID"

        response = _preview_query(
            graphql_client, [new_id], [EXAMINER_0], type="ORAL_REEXAM"
        )
        error = response.data["createPreview"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == "LECTURE"

        response = _preview_query(
            graphql_client, [LECTURE_0], [EXAMINER_0, new_id],
            type="ORAL_REEXAM"
        )
        error = response.data["createPreview"]
        assert error["errorCode"] == "INVALID_ID"
        assert error["invalidId"] == str(new_id)
        assert error["dataKind"] == "EXAMINER"

        response = _preview_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], type="ORAL_REEXAM",
            filepath=MEDIUM_PDF
        )
        error = response.data["createPreview"]
        assert error["errorCode"] == "FILE_TOO_LARGE"

        response = _preview_query(
            graphql_client, [LECTURE_0], [EXAMINER_0], type="ORAL_REEXAM",
            filepath=TEXTFILE
        )
        error = response.data["createPreview"]
        assert error["errorCode"] == "PDF_PROCESSING"

        response = _preview_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
        )
        error = response.data["createPreview"]
        assert error["errorCode"] == "METADATA_MISSING_KEY"

        response = _preview_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "key1", value: {boolean: false} }]',
        )
        error = response.data["createPreview"]
        assert error["errorCode"] == "METADATA_TYPE_ERROR"

        response = _preview_query(
            graphql_client, [LECTURE_0], [EXAMINER_0],
            metadata='[{key: "keyX", value: {boolean: false} }]',
        )
        error = response.data["createPreview"]
        assert error["errorCode"] == "METADATA_INVALID_KEY"
