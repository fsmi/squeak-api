import datetime
import uuid
from contextlib import contextmanager
from decimal import Decimal

import pytest

from squeak_api import cfg, database
from squeak_api.database import (document_examiner, document_lecture,
                                 documents, examiners, faculties, lectures,
                                 uploads)
from squeak_api.document import DocumentType
from squeak_api.permission import Permission
from squeak_api.rewards.first_n_uploads import FirstNUploads
from squeak_api.scalars import Money
from tests.utils.config import override_config

from .schematest import schema
from .test_db import (create_document, create_examiner, create_lecture,
                      create_upload, setup_db)
from .utils.auth import context_with_permissions

FACULTY_0 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
DOCUMENT_0 = uuid.uuid4()
DOCUMENT_1 = uuid.uuid4()
DOCUMENT_2 = uuid.uuid4()
DOCUMENT_3 = uuid.uuid4()
DOCUMENT_4 = uuid.uuid4()
DOCUMENT_5 = uuid.uuid4()
DOCUMENT_6 = uuid.uuid4()
UPLOAD_0 = uuid.uuid4()
UPLOAD_1 = uuid.uuid4()
UPLOAD_2 = uuid.uuid4()
UPLOAD_3 = uuid.uuid4()


@contextmanager
def setup_config(num_rewarded, only_published=True):
    first_n_policy = FirstNUploads({
        "num-rewarded-documents": str(num_rewarded),
        "reward-value": '1.00',
        "grace-period-days": '2',
        "applicable-document-types": '["WRITTEN_EXAM", "ORAL_EXAM"]',
        "only-count-published": str(only_published),
    })
    with override_config({"rewards.reward_policy": first_n_policy}) as config:
        yield config


def _future(**kwargs: int) -> datetime.datetime:
    return datetime.datetime.now() + datetime.timedelta(**kwargs)


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_reward_policies")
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
                create_lecture(LECTURE_1, "Algo", FACULTY_0)
            ],
        )
        con.execute(
            examiners.insert(),
            [create_examiner(EXAMINER_0, "Worsch")],
        )
        con.execute(
            documents.insert(),
            [
                create_document(DOCUMENT_0, document_type="written"),
                create_document(
                    DOCUMENT_1, document_type="written", published_on=None
                ),
                create_document(
                    DOCUMENT_2,
                    document_type="written",
                    published_on=_future(days=-4),
                ),
                create_document(DOCUMENT_3, document_type="oral", data={}),
                create_document(DOCUMENT_4, document_type="oral", data={}),
                create_document(DOCUMENT_5, document_type="oral", data={}),
                create_document(DOCUMENT_6, document_type="oral", data={})
            ]
        )
        con.execute(
            uploads.insert(),
            [
                create_upload(UPLOAD_0, DOCUMENT_0),
                create_upload(UPLOAD_1, DOCUMENT_3, created=_future(days=-1)),
                create_upload(UPLOAD_2, DOCUMENT_1, created=_future(days=-3)),
                create_upload(UPLOAD_3, DOCUMENT_6, created=_future(days=-4)),
            ]
        )
        con.execute(
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_2, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_3, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_4, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_5, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_6, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_6, "lecture_id": LECTURE_1},
            ],
        )
        con.execute(
            document_examiner.insert(),
            [
                {"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_1, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_3, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_4, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_5, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_6, "examiner_id": EXAMINER_0},
            ],
        )
        con.commit()


def test_rewards_for_lectures():
    with setup_config(1), database.connect() as conn:
        reward_lists = cfg.rewards.reward_policy.rewards_for_lectures(
            conn, [LECTURE_0, LECTURE_1]
        )
        assert reward_lists == [
            [], [DocumentType.WRITTEN_EXAM]
        ]
    with setup_config(2, False), database.connect() as conn:
        reward_lists = cfg.rewards.reward_policy.rewards_for_lectures(
            conn, [LECTURE_0, LECTURE_1]
        )
        assert reward_lists == [
            [DocumentType.ORAL_EXAM], [DocumentType.WRITTEN_EXAM]
        ]
    with setup_config(2), database.connect() as conn:
        reward_lists = cfg.rewards.reward_policy.rewards_for_lectures(
            conn, [LECTURE_0, LECTURE_1]
        )
        assert reward_lists == [
            [DocumentType.ORAL_EXAM], [DocumentType.WRITTEN_EXAM]
        ]
    with setup_config(3, False), database.connect() as conn:
        reward_lists = cfg.rewards.reward_policy.rewards_for_lectures(
            conn, [LECTURE_0, LECTURE_1]
        )
        assert reward_lists == [
            [DocumentType.ORAL_EXAM], [DocumentType.WRITTEN_EXAM]
        ]
    with setup_config(3), database.connect() as conn:
        [list_0, list_1] = cfg.rewards.reward_policy.rewards_for_lectures(
            conn, [LECTURE_0, LECTURE_1]
        )
        assert set(list_0) == {
            DocumentType.ORAL_EXAM, DocumentType.WRITTEN_EXAM
        }
        assert set(list_1) == {DocumentType.WRITTEN_EXAM}
    with setup_config(4), database.connect() as conn:
        [list_0, list_1] = cfg.rewards.reward_policy.rewards_for_lectures(
            conn, [LECTURE_0, LECTURE_1]
        )
        assert set(list_0) == {
            DocumentType.ORAL_EXAM, DocumentType.WRITTEN_EXAM
        }
        assert set(list_1) == {DocumentType.WRITTEN_EXAM}


def test_reward_available():
    with setup_config(1, False), database.connect() as conn:
        reward_available = cfg.rewards.reward_policy.reward_available(
            conn, [UPLOAD_0, UPLOAD_1, UPLOAD_2, UPLOAD_3]
        )
        assert reward_available == [False, False, False, True]
    with setup_config(1), database.connect() as conn:
        reward_available = cfg.rewards.reward_policy.reward_available(
            conn, [UPLOAD_0, UPLOAD_1, UPLOAD_2, UPLOAD_3]
        )
        assert reward_available == [False, True, False, True]
    with setup_config(2, False), database.connect() as conn:
        reward_available = cfg.rewards.reward_policy.reward_available(
            conn, [UPLOAD_0, UPLOAD_1, UPLOAD_2, UPLOAD_3]
        )
        assert reward_available == [False, False, True, True]
    with setup_config(2), database.connect() as conn:
        reward_available = cfg.rewards.reward_policy.reward_available(
            conn, [UPLOAD_0, UPLOAD_1, UPLOAD_2, UPLOAD_3]
        )
        assert reward_available == [True, True, True, True]
    with setup_config(3, False), database.connect() as conn:
        reward_available = cfg.rewards.reward_policy.reward_available(
            conn, [UPLOAD_0, UPLOAD_1, UPLOAD_2, UPLOAD_3]
        )
        assert reward_available == [True, False, True, True]
    with setup_config(4, False), database.connect() as conn:
        reward_available = cfg.rewards.reward_policy.reward_available(
            conn, [UPLOAD_0, UPLOAD_1, UPLOAD_2, UPLOAD_3]
        )
        assert reward_available == [True, True, True, True]


def _upload_filter_query(
    filter: str,
    permission=Permission.QUERY_UPLOADS,
):
    query = f"""
        {{
            uploads(filters: [{filter}]) {{
                results {{ id }}
            }}
        }}
        """
    return schema.execute_sync(
        query,
        context_value=context_with_permissions(permission),
    ).data["uploads"]["results"]


@pytest.mark.asyncio
async def test_reward_filter():
    with setup_config(1, False):
        result = _upload_filter_query("{rewardAvailable: true}")
        assert result == [{"id": str(UPLOAD_3)}]
        result = _upload_filter_query("{rewardAvailable: false}")
        assert result == [
            {"id": str(UPLOAD_0)},
            {"id": str(UPLOAD_1)},
            {"id": str(UPLOAD_2)},
        ]
        # check that document filter does not interfere with the results
        result = _upload_filter_query(
            "{rewardAvailable: true}, {document: {public: false}}"
        )
        assert result == []
    with setup_config(1):
        result = _upload_filter_query("{rewardAvailable: true}")
        assert result == [
            {"id": str(UPLOAD_1)},
            {"id": str(UPLOAD_3)},
        ]
        result = _upload_filter_query("{rewardAvailable: false}")
        assert result == [
            {"id": str(UPLOAD_0)},
            {"id": str(UPLOAD_2)},
        ]
    with setup_config(2, False):
        result = _upload_filter_query("{rewardAvailable: true}")
        assert result == [
            {"id": str(UPLOAD_2)},
            {"id": str(UPLOAD_3)},
        ]
        result = _upload_filter_query("{rewardAvailable: false}")
        assert result == [
            {"id": str(UPLOAD_0)},
            {"id": str(UPLOAD_1)},
        ]
    with setup_config(2):
        result = _upload_filter_query("{rewardAvailable: true}")
        assert result == [
            {"id": str(UPLOAD_0)},
            {"id": str(UPLOAD_1)},
            {"id": str(UPLOAD_2)},
            {"id": str(UPLOAD_3)},
        ]
        result = _upload_filter_query("{rewardAvailable: false}")
        assert result == []


@pytest.mark.asyncio
async def test_reward_value():
    with setup_config(1), database.connect() as conn:
        value = cfg.rewards.reward_policy.reward_value(conn, UPLOAD_0)
        assert value == Money(Decimal(1))
