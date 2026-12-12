import datetime
import json
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional

import pytest

from squeak_api import (Cursor, CursorKind, Money, OrderState, UploadState,
                        database)
from squeak_api.config import RoundingMode
from squeak_api.database import (deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, exam_requests,
                                 examiners, faculties, lectures,
                                 order_document, orders, uploads, users)
from squeak_api.document import DocumentType
from squeak_api.metadata import MetaDefinition
from squeak_api.metadata_handling.no_metadata import NoMetadata
from squeak_api.metadata_typing import parse_meta_type
from squeak_api.order import RequestState
from squeak_api.permission import Permission
from squeak_api.utils.db_filters import (FilterOperator, comparison_clause,
                                         create_filter, matching_clause)

from .schematest import schema
from .test_db import (create_deposit, create_document, create_examiner,
                      create_lecture, create_order, create_request,
                      create_upload, setup_db)
from .test_gql import to_data
from .utils.auth import context_with_permissions
from .utils.config import override_config

FACULTY_0 = uuid.uuid4()
FACULTY_1 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
LECTURE_2 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
EXAMINER_2 = uuid.uuid4()
DOCUMENT_0 = uuid.uuid4()
DOCUMENT_1 = uuid.uuid4()
DOCUMENT_2 = uuid.uuid4()
DOCUMENT_3 = uuid.uuid4()
DOCUMENT_4 = uuid.uuid4()
DOCUMENT_5 = uuid.uuid4()
DOCUMENT_6 = uuid.uuid4()
ORDER_0 = uuid.uuid4()
ORDER_1 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()
DEPOSIT_1 = uuid.uuid4()
DEPOSIT_2 = uuid.uuid4()
DEPOSIT_3 = uuid.uuid4()
UPLOAD_0 = uuid.uuid4()
UPLOAD_1 = uuid.uuid4()
UPLOAD_2 = uuid.uuid4()
REQUEST_0 = uuid.uuid4()
REQUEST_1 = uuid.uuid4()
REQUEST_2 = uuid.uuid4()

long_string = "".join(["x" for x in range(0, 1000)])


def _future(**kwargs: int) -> datetime.datetime:
    return datetime.datetime.now() + datetime.timedelta(**kwargs)


def _restrict(
    input: List[Optional[Dict[str, Any]]], keys: List[str]
) -> List[Optional[Dict[str, Any]]]:
    """
    Returns new dicts containing only entries with one of the specified keys.
    """

    def mapping(dict):
        if dict is not None:
            return {k: dict[k] for k in keys if k in dict}
        return None

    return list(map(mapping, input))


def _permission_denied(result) -> bool:
    return (
        result.errors is not None
        and str(result.errors[0]).startswith("Access denied.")
    )


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_query")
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
                create_lecture(LECTURE_1, "LA", FACULTY_1, comment="xyz"),
                create_lecture(
                    LECTURE_2, "HM III", FACULTY_0, validated=False
                ),
            ],
        )
        con.execute(
            examiners.insert(),
            [
                create_examiner(EXAMINER_0, "Prof. X", institute="IT"),
                create_examiner(EXAMINER_1, "Y", prename="Dr."),
                create_examiner(EXAMINER_2, "Mr. X", validated=False),
            ],
        )
        con.execute(
            documents.insert(),
            [
                create_document(
                    DOCUMENT_0,
                    exam_date=_future(days=3),
                    semester="2021WS",
                    num_pages=1,
                    public_comment="_\"%\\_"
                ),
                create_document(
                    DOCUMENT_1,
                    exam_date=_future(days=2),
                    semester="2021WS",
                    document_type="oral",
                    rating="excellent",
                    published_on=None,
                    num_pages=5,
                    data={
                        "_meta_bool": json.dumps(True),
                        "_meta_int": json.dumps(-1),
                        "_meta_float": json.dumps(2.5),
                        "_meta_str": json.dumps("b\\c'd"),
                        "_meta_date": json.dumps(
                            _future(days=0).date().isoformat()
                        ),
                        "_meta_semester": json.dumps("SS 2022"),
                        "_meta_list": json.dumps([["a", True], ["b", False]]),
                    },
                ),
                create_document(
                    DOCUMENT_2,
                    exam_date=_future(days=1),
                    semester="2021SS",
                    document_type="written_mock",
                    published_on=_future(days=2),
                    downloadable=True,
                    num_pages=4,
                    data={"solution": "official"},
                ),
                create_document(
                    DOCUMENT_3,
                    exam_date=_future(days=0),
                    semester="2019WS",
                    document_type="oral_reexam",
                    published_on=None,
                    downloadable=True,
                    num_pages=7,
                    data={},
                ),
                create_document(
                    DOCUMENT_4,
                    exam_date=_future(days=-1),
                    semester="2020SS",
                    languages=["en"],
                    downloadable=True,
                    num_pages=1,
                    data={"solution": "unofficial"},
                ),
                create_document(
                    DOCUMENT_5,
                    exam_date=_future(days=-2),
                    semester="2022WS",
                    document_type="oral",
                    downloadable=True,
                    num_pages=6,
                    data={
                        "_meta_bool": json.dumps(False),
                        "_meta_int": json.dumps(1),
                        "_meta_float": json.dumps(11.0),
                    },
                ),
                create_document(
                    DOCUMENT_6,
                    exam_date=_future(days=-3),
                    semester="2020SS",
                    languages=["en", "de"],
                    num_pages=1,
                ),
            ],
        )
        con.execute(
            orders.insert(),
            [
                create_order(
                    ORDER_0,
                    "a",
                    created=_future(days=1),
                    last_updated=_future(days=1)
                ),
                create_order(
                    ORDER_1,
                    state=OrderState.PRINTED,
                    created=_future(days=0)
                ),
            ],
        )
        con.execute(
            deposits.insert(),
            [
                create_deposit(
                    DEPOSIT_0, None, "c", 100, created=_future(days=2)
                ),
                create_deposit(
                    DEPOSIT_1,
                    None,
                    "d",
                    200,
                    created=_future(days=1),
                    comment="test_comment",
                ),
                create_deposit(DEPOSIT_2, None, "test%_special_chars"),
                create_deposit(DEPOSIT_3, None, deleted=_future()),
            ],
        )
        con.execute(
            users.insert(),
            [
                {
                    "identifier": "user1",
                    "role": "clerk",
                    "display_name": "User 1",
                    "last_login": _future(days=-1),
                },
                {
                    "identifier": "user2",
                    "role": "clerk",
                    "display_name": "User 2",
                    "last_login": datetime.datetime.now(),
                },
                {
                    "identifier": "user3",
                    "role": "clerk",
                    "display_name": "User 3",
                    "last_login": _future(days=-1, hours=-1),
                },
                {
                    "identifier": "user4",
                    "role": "clerk",
                    "display_name": "User 4",
                    "last_login": _future(days=-2),
                },
            ],
        )
        con.execute(
            uploads.insert(),
            [
                # anonymous
                create_upload(UPLOAD_0, DOCUMENT_0, created=_future(days=2)),
                # references deposit
                create_upload(
                    UPLOAD_1,
                    DOCUMENT_1,
                    state=UploadState.REJECTED,
                    created=_future(days=1),
                    deposit_id=DEPOSIT_0,
                    reward_available=False,
                    assigned_user="user1",
                ),
                # explicit tag/user_identifier
                create_upload(
                    UPLOAD_2,
                    DOCUMENT_2,
                    state=UploadState.APPROVED,
                    user_identifier="abc",
                    deposit_available=False,
                    assigned_user="user2",
                ),
            ],
        )
        con.execute(
            exam_requests.insert(),
            [
                create_request(
                    REQUEST_0,
                    DOCUMENT_3,
                    created=_future(days=2, hours=1)
                ),
                create_request(
                    REQUEST_1,
                    DOCUMENT_5,
                    state=RequestState.TODO,
                    created=_future(days=1, hours=-1),
                    assigned_user="user1",
                ),
                create_request(
                    REQUEST_2,
                    DOCUMENT_4,
                    state=RequestState.REJECTED,
                    created=_future(hours=1),
                    assigned_user="user3",
                ),
            ],
        )
        con.execute(
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_2, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_3, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_4, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_5, "lecture_id": LECTURE_1},
                {"document_id": DOCUMENT_6, "lecture_id": LECTURE_0},
            ],
        )
        con.execute(
            document_examiner.insert(),
            [
                {"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_1, "examiner_id": EXAMINER_1},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_1},
                {"document_id": DOCUMENT_3, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_4, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_5, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_6, "examiner_id": EXAMINER_0},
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
                {"deposit_id": DEPOSIT_0, "lecture_id": LECTURE_1},
                {"deposit_id": DEPOSIT_1, "lecture_id": LECTURE_1},
                {"deposit_id": DEPOSIT_2, "lecture_id": LECTURE_0},
                {"deposit_id": DEPOSIT_3, "lecture_id": LECTURE_0},
            ],
        )
        con.commit()


def test_faculties():
    query = """
        {
            faculties {
                id
                displayName
            }
        }
        """

    result = schema.execute_sync(query).data["faculties"]
    assert len(result) == 2
    assert {"id": str(FACULTY_0)} in _restrict(result, ["id"])
    assert {"id": str(FACULTY_1)} in _restrict(result, ["id"])


def test_lectures():
    query = """
        {
            lectures {
                id
                displayName
                comment
            }
        }
        """

    result = schema.execute_sync(
        query, context_value=context_with_permissions([])
    ).data["lectures"]

    assert len(result) == 2
    assert {"id": str(LECTURE_0), "comment": None} in _restrict(
        result, ["id", "comment"]
    )
    assert {"id": str(LECTURE_1), "comment": "xyz"} in _restrict(
        result, ["id", "comment"]
    )

    query = """{ lectures(validated: null) { id } }"""
    result = schema.execute_sync(query).data["lectures"]
    assert len(result) == 3
    assert (
        {"id": str(LECTURE_0)} in result
        and {"id": str(LECTURE_1)} in result
        and {"id": str(LECTURE_2)} in result
    )

    query = """{ lectures(validated: false) { id } }"""
    result = schema.execute_sync(query).data["lectures"]
    assert result == [{"id": str(LECTURE_2)}]


def test_examiners():
    query = """
        {
            examiners {
                id
                name
                displayName
                prename
                institute
            }
        }
        """

    result = schema.execute_sync(
        query, context_value=context_with_permissions([])
    ).data["examiners"]

    assert len(result) == 2
    assert {
        "id": str(EXAMINER_0),
        "prename": None,
        "displayName": "Prof. X (IT)",
    } in _restrict(result, ["id", "prename", "displayName"])
    assert {
        "id": str(EXAMINER_1),
        "institute": None,
        "displayName": "Dr. Y",
    } in _restrict(result, ["id", "institute", "displayName"])

    query = """{ examiners(validated: null) { id } }"""
    result = schema.execute_sync(query).data["examiners"]
    assert len(result) == 3
    assert (
        {"id": str(EXAMINER_0)} in result
        and {"id": str(EXAMINER_1)} in result
        and {"id": str(EXAMINER_2)} in result
    )

    query = """{ examiners(validated: false) { id } }"""
    result = schema.execute_sync(query).data["examiners"]
    assert result == [{"id": str(EXAMINER_2)}]


def _price_query(
    documents: List[uuid.UUID],
    num_oral_exam_deposits: int = 0,
    donation: int = 0,
    permissions=[Permission.QUERY_PRICE],
):
    document_str = ", ".join([f'"{d}"' for d in documents])
    query = f"""
        {{
            price(documentIds: [{document_str}],
                  numOralExamDeposits: {num_oral_exam_deposits},
                  donation: {donation}) {{
                ... on Prices {{
                    exams
                    deposits
                    donation
                    total
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
        """
    context = context_with_permissions(permissions)
    return schema.execute_sync(query, context_value=context)


def test_price():
    with override_config(
        {
            "pricing.currency.minor_digits": 2,
            "pricing.price.per_order": Money(Decimal("0.5")),
            "pricing.price.per_document": Money(Decimal("0.1")),
            "pricing.price.per_page": Money(Decimal("0.01")),
            "pricing.price.per_oral_exam_deposit": Money(Decimal("5")),
            "pricing.price.rounding_mode": RoundingMode.AWAY_FROM_ZERO,
            "pricing.price.rounding_target": Money(Decimal("0.1")),
        }
    ):
        # without any documents the flat order price does not apply.
        result = _price_query([]).data["price"]
        assert result["total"] == Money(Decimal("0")).serialize()
        assert result["deposits"] == Money(Decimal("0")).serialize()
        assert result["donation"] == Money(Decimal("0")).serialize()
        result = _price_query([DOCUMENT_1], 1).data["price"]
        assert result["exams"] == Money(Decimal("0.7")).serialize()
        assert result["total"] == Money(Decimal("5.7")).serialize()
        assert result["deposits"] == Money(Decimal("5.0")).serialize()
        result = _price_query(
            [DOCUMENT_0, DOCUMENT_2, DOCUMENT_3], 2, donation=10000
        ).data["price"]
        assert result["exams"] == Money(Decimal("1")).serialize()
        assert result["total"] == Money(Decimal("11.1")).serialize()
        assert result["donation"] == Money(Decimal("0.1")).serialize()

        result = _price_query([], permissions=[])
        assert _permission_denied(result)
        result = _price_query([uuid.uuid4()]).data["price"]
        assert result["errorCode"] == "INVALID_ID"
        result = _price_query([DOCUMENT_0, DOCUMENT_0]).data["price"]
        assert result["errorCode"] == "DUPLICATE_ID"

        with override_config(
            "pricing.price.per_document", Money(Decimal("0.011"))
        ):
            result = _price_query([DOCUMENT_0]).data["price"]
            assert result["total"] == Money(Decimal("0.6")).serialize()


def _users_query(
    filter: str,
    count: Optional[int] = None,
    permissions=[Permission.ACCESS_USER_DATA],
):
    count_str = "null"
    if count is not None:
        count_str = str(count)
    query = f"""
        {{
            users(filters: [{filter}], count: {count_str}) {{
                identifier
                displayName
            }}
        }}
        """
    context = context_with_permissions(permissions)
    return schema.execute_sync(query, context_value=context)


def test_users():
    result = _users_query('').data["users"]
    assert result == [
        {"identifier": "user2", "displayName": "User 2"},
        {"identifier": "user1", "displayName": "User 1"},
        {"identifier": "user3", "displayName": "User 3"},
        {"identifier": "user4", "displayName": "User 4"},
    ]

    result = _users_query(
        '{hasAnAssignedTaskOfType: [UPLOAD]}'
    ).data["users"]
    assert result == [
        {"identifier": "user2", "displayName": "User 2"},
        {"identifier": "user1", "displayName": "User 1"},
    ]

    result = _users_query(
        '{hasAnAssignedTaskOfType: [EXAM_REQUEST]}'
    ).data["users"]
    assert result == [
        {"identifier": "user1", "displayName": "User 1"},
        {"identifier": "user3", "displayName": "User 3"},
    ]

    result = _users_query('{hasAnAssignedTask: false}').data["users"]
    assert result == [{"identifier": "user4", "displayName": "User 4"}]

    result = _users_query('{identifier: "1"}').data["users"]
    assert result == [{"identifier": "user1", "displayName": "User 1"}]

    result = _users_query(
        '{displayName: "User"}, {hasAnAssignedTask: true}'
    ).data["users"]
    assert result == [
        {"identifier": "user2", "displayName": "User 2"},
        {"identifier": "user1", "displayName": "User 1"},
        {"identifier": "user3", "displayName": "User 3"},
    ]

    result = _users_query(
        '{hasAnAssignedTaskOfType: [EXAM_REQUEST], identifier: "r4"}'
    ).data["users"]
    assert result == [
        {"identifier": "user1", "displayName": "User 1"},
        {"identifier": "user3", "displayName": "User 3"},
        {"identifier": "user4", "displayName": "User 4"},
    ]

    # test count
    result = _users_query('{hasAnAssignedTask: true}', count=1).data["users"]
    assert result == [{"identifier": "user2", "displayName": "User 2"}]

    result = _users_query('', count=-1).data["users"]
    assert result == []

    # test permissions
    response = _users_query('', permissions=[])
    assert _permission_denied(response)


def test_documents_by_id():
    query = f"""
        {{
            documentsById(ids: ["{str(DOCUMENT_0)}",
                "{str(uuid.uuid4())}",
                "{str(DOCUMENT_1)}"]) {{
                id
                semester
                publicComment
                numPages
                publishedOn
                public
                downloadable
                rating
                lastUpdated
                type
                file
            }}
        }}
        """

    result = schema.execute_sync(query, context_value=context_with_permissions(
        Permission.QUERY_DOCUMENTS_BY_ID
    )).data["documentsById"]

    assert _restrict(result, ["id", "type"]) == [
        {
            "id": to_data(DOCUMENT_0),
            "type": to_data(DocumentType.WRITTEN_EXAM),
        },
        None,
        {
            "id": to_data(DOCUMENT_1),
            "type": to_data(DocumentType.ORAL_EXAM),
        },
    ]

    result = schema.execute_sync(
        query, context_value=context_with_permissions([])
    )
    assert _permission_denied(result)

    query = """
        {
            documentsById(ids: ["invalid"]) {
                id
            }
        }
        """

    result = schema.execute_sync(query, context_value=context_with_permissions(
        Permission.QUERY_DOCUMENTS_BY_ID
    ))
    assert result.data is None
    assert len(result.errors) > 0


def _document_filter_query(
    filter: str,
    count: int = 10,
    cursor="null",
    permissions=[
        Permission.QUERY_DOCUMENTS,
        Permission.QUERY_NON_PUBLIC_DOCUMENTS,
        Permission.ACCESS_DOCUMENT_METADATA,
    ],
):
    query = f"""
        {{
            documents(cursor: {cursor}, filters: [{filter}], count: {count}) {{
                results {{
                    id
                    semester
                    publicComment
                    numPages
                    publishedOn
                    public
                    downloadable
                    rating
                    lastUpdated
                    type
                    file
                }}
                cursor
                totalAvailable
            }}
        }}
        """
    context = context_with_permissions(permissions)
    return schema.execute_sync(query, context_value=context)


def test_documents():
    future = _future(days=5).date()

    result = _document_filter_query(f'{{examBefore: "{future.isoformat()}"}}')
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_1)},
        {"id": to_data(DOCUMENT_2)},
        {"id": to_data(DOCUMENT_3)},
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_5)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None
    assert d_cursor["totalAvailable"] == 7

    result = _document_filter_query(f'{{examAfter: "{future.isoformat()}"}}')
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == []
    assert d_cursor["cursor"] is None
    assert d_cursor["totalAvailable"] == 0

    result = _document_filter_query('{semesterBefore: "SS21"}')
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_2)},
        {"id": to_data(DOCUMENT_3)},
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None
    assert d_cursor["totalAvailable"] == 4

    result = _document_filter_query('{semesterAfter: "SS21"}')
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_1)},
        {"id": to_data(DOCUMENT_2)},
        {"id": to_data(DOCUMENT_5)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query('{languages: ["en"]}')
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query(f'{{id: "{DOCUMENT_0}"}}')
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)}
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query(f'{{faculty: "{FACULTY_0}"}}')
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_2)},
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query(f'{{lectureIds: ["{LECTURE_1}"]}}')
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_1)},
        {"id": to_data(DOCUMENT_3)},
        {"id": to_data(DOCUMENT_5)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query('{rating: [EXCELLENT]}')
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_1)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query(
        f'{{lectureIds: ["{LECTURE_0}", "{LECTURE_1}"]}}'
    )
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_1)},
        {"id": to_data(DOCUMENT_2)},
        {"id": to_data(DOCUMENT_3)},
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_5)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query(f'{{examinerIds: ["{EXAMINER_1}"]}}')
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_1)},
        {"id": to_data(DOCUMENT_2)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query(
        f'{{publishedBefore: "{future.isoformat()}"}}'
    )
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_2)},
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_5)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query("{public: true}")
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_2)},
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_5)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query("{public: false}")
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_1)},
        {"id": to_data(DOCUMENT_3)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query("{downloadable: false}")
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_1)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query(
        "{documentType: [WRITTEN_EXAM, ORAL_REEXAM]}"
    )
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_3)},
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query("{writtenSolutionType: [NONE]}")
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_1)},
        {"id": to_data(DOCUMENT_3)},
        {"id": to_data(DOCUMENT_5)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query(
        "{documentType: [WRITTEN_EXAM, WRITTEN_MOCK]},"
        "{downloadable: false}"
    )
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query("{uploadState: [APPROVED]}")
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_2)},
        {"id": to_data(DOCUMENT_3)},
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_5)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query("{requestState: [TODO]}")
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_1)},
        {"id": to_data(DOCUMENT_2)},
        {"id": to_data(DOCUMENT_5)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    # permission
    result = _document_filter_query(
        f'{{examBefore: "{future.isoformat()}"}}', permissions=[]
    )
    assert _permission_denied(result)

    result = _document_filter_query(
        f'{{examBefore: "{future.isoformat()}"}}',
        permissions=[Permission.QUERY_DOCUMENTS],
    )
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_2)},
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_5)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    result = _document_filter_query(
        f'{{id: "{DOCUMENT_1}", documentType: [WRITTEN_EXAM]}}'
    )
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_1)},
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None

    # error cases
    result = _document_filter_query("{}")
    assert result.data is None
    assert len(result.errors) > 0

    # pagination
    result = _document_filter_query("", count=-1)
    # both returning an empty result or an error is acceptable behavior
    # when a negative count is provided, but no internal error should occur
    assert result.data is None or result.data["documents"]["results"] == []
    assert (
        not result.errors or
        not str(result.errors[0]).startswith("Internal error")
    )

    result = _document_filter_query("", count=2)
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_0)},
        {"id": to_data(DOCUMENT_1)},
    ]
    assert d_cursor["cursor"] is not None
    assert d_cursor["totalAvailable"] == 7
    cursor = Cursor.parse(d_cursor["cursor"])
    result = _document_filter_query("", cursor=f'"{cursor}"')
    d_cursor = result.data["documents"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DOCUMENT_2)},
        {"id": to_data(DOCUMENT_3)},
        {"id": to_data(DOCUMENT_4)},
        {"id": to_data(DOCUMENT_5)},
        {"id": to_data(DOCUMENT_6)},
    ]
    assert d_cursor["cursor"] is None
    assert d_cursor["totalAvailable"] == 5

    # invalid cursor
    cursor.kind = CursorKind.DEPOSIT
    result = _document_filter_query("", cursor=f'"{cursor}"')
    assert result.data is None
    assert len(result.errors) > 0


def test_documents_metadata():
    defs = {DocumentType.ORAL_EXAM: [
        MetaDefinition("bool", False, parse_meta_type("bool")),
        MetaDefinition("int", False, parse_meta_type("int")),
        MetaDefinition("float", False, parse_meta_type("float")),
        MetaDefinition("str", True, parse_meta_type("str")),
        MetaDefinition("date", True, parse_meta_type("date")),
        MetaDefinition("semester", True, parse_meta_type("Semester")),
        MetaDefinition("list", True, parse_meta_type("List[Tuple[str,bool]]")),
        MetaDefinition("list2", True, parse_meta_type("List[str]")),
    ]}

    class MetadataTestHandler(NoMetadata):
        def parameter_definitions(self):
            return defs

    with override_config({
        "documents.metadata_handler": MetadataTestHandler(defs),
        "documents.metadata_prefix": "_meta_",
        "documents.metadata_require_description": False,
    }):
        result = _document_filter_query('{metadataHasKey: "date"}')
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
        ]
        result = _document_filter_query('{metadataMissesKey: "bool"}')
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_0)},
            {"id": to_data(DOCUMENT_2)},
            {"id": to_data(DOCUMENT_3)},
            {"id": to_data(DOCUMENT_4)},
            {"id": to_data(DOCUMENT_6)},
        ]
        result = _document_filter_query('{metadataMissesKey: "x"}')
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_0)},
            {"id": to_data(DOCUMENT_1)},
            {"id": to_data(DOCUMENT_2)},
            {"id": to_data(DOCUMENT_3)},
            {"id": to_data(DOCUMENT_4)},
            {"id": to_data(DOCUMENT_5)},
            {"id": to_data(DOCUMENT_6)},
        ]
        result = _document_filter_query(
            '{documentType: [ORAL_REEXAM], metadataHasKey: "semester"}'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
            {"id": to_data(DOCUMENT_3)},
        ]

        result = _document_filter_query(
            '{metadataEqual: {key: "bool", value: {boolean: true}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_0)},
            {"id": to_data(DOCUMENT_1)},
            {"id": to_data(DOCUMENT_2)},
            {"id": to_data(DOCUMENT_3)},
            {"id": to_data(DOCUMENT_4)},
            {"id": to_data(DOCUMENT_6)},
        ]
        result = _document_filter_query(
            "{documentType: [ORAL_EXAM, ORAL_REEXAM]},"
            '{metadataEqual: {key: "bool", value: {boolean: false}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_3)},
            {"id": to_data(DOCUMENT_5)},
        ]

        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataEqual: {key: "int", value: {int: -1}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
        ]
        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataGreaterEqual: {key: "int", value: {int: 0}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_5)},
        ]
        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataLessEqual: {key: "int", value: {int: 1}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
            {"id": to_data(DOCUMENT_5)},
        ]

        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataEqual: {key: "float", value: {float: 2.5}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
        ]
        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataGreaterEqual: {key: "float", value: {float: 12.0}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == []
        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataLessEqual: {key: "float", value: {float: 2.5}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
        ]

        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataEqual: {key: "str", value: {string: "b\\\\c\'d"}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
        ]
        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataGreaterEqual: {key: "str", value: {string: "a"}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
        ]
        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataLessEqual: {key: "str", value: {string: "a"}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == []

        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataEqual: {key: "date", value: {date: "'
            f"{_future(days=0).date().isoformat()}"
            '"}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
        ]
        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataGreaterEqual: {key: "date", value: {date: "'
            f"{_future(days=-1).date().isoformat()}"
            '"}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
        ]

        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataEqual: {key: "semester", value: {semester: "SS 2022"}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
        ]
        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataEqual: {key: "semester", value: {semester: "WS 2022"}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == []

        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataEqual: {key: "list", value: {list:'
            '[ {list: [{string: "a"}, {boolean: true}]}, '
            '{list: [{string: "b"}, {boolean: false}]} ]'
            '}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
        ]
        result = _document_filter_query(
            "{documentType: [ORAL_EXAM]},"
            '{metadataEqual: {key: "list", value: {list:'
            '[ {list: [{string: "a"}, {boolean: true}]} ]'
            '}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == []

        result = _document_filter_query(
            "{documentType: [ORAL_EXAM, ORAL_REEXAM]},"
            '{metadataEqual: {key: "list2", value: {list:'
            '[ {string: "x"} ]'
            '}} }'
        )
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_3)},
        ]

        # error cases
        result = _document_filter_query(
            '{metadataEqual: {key: "invalid", value: {string: "x"}} }'
        )
        assert result.data is None
        assert (
            len(result.errors) > 0
            and "Invalid metadata key" in result.errors[0].message
        )
        result = _document_filter_query(
            '{metadataEqual: {key: "bool", value: {string: "x"}} }'
        )
        assert result.data is None
        assert (
            len(result.errors) > 0
            and "Metadata type error" in result.errors[0].message
        )
        result = _document_filter_query(
            '{metadataGreaterEqual: {key: "bool", value: {boolean: true}} }'
        )
        assert result.data is None
        assert (
            len(result.errors) > 0
            and "Metadata does not support comparison"
            in result.errors[0].message
        )
        result = _document_filter_query(
            '{metadataGreaterEqual: {key: "semester",'
            'value: {semester: "SS 2022"}} }'
        )
        assert result.data is None
        assert (
            len(result.errors) > 0
            and "Metadata does not support comparison"
            in result.errors[0].message
        )
        result = _document_filter_query(
            '{metadataGreaterEqual: {key: "list2",'
            'value: {list: [{string: "x"}] }} }'
        )
        assert result.data is None
        assert (
            len(result.errors) > 0
            and "Metadata does not support comparison"
            in result.errors[0].message
        )

        # text search
        result = _document_filter_query('{textSearch: "\\\"%\\\\"}')
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_0)},
        ]
        result = _document_filter_query('{textSearch: "b\\\\c"}')
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
        ]
        result = _document_filter_query('{textSearch: "2022"}')
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_1)},
            {"id": to_data(DOCUMENT_5)},
        ]
        result = _document_filter_query('{textSearch: "2021"}')
        d_cursor = result.data["documents"]
        assert _restrict(d_cursor["results"], ["id"]) == [
            {"id": to_data(DOCUMENT_0)},
            {"id": to_data(DOCUMENT_1)},
            {"id": to_data(DOCUMENT_2)},
        ]

        # permissions
        result = _document_filter_query(
            '{metadataHasKey: "x"}',
            permissions=[Permission.QUERY_DOCUMENTS]
        )
        assert _permission_denied(result)

        result = _document_filter_query(
            '{metadataMissesKey: "x"}',
            permissions=[Permission.QUERY_DOCUMENTS]
        )
        assert _permission_denied(result)

        result = _document_filter_query(
            '{metadataEqual: {key: "semester",'
            'value: {semester: "WS 2022"}} }',
            permissions=[Permission.QUERY_DOCUMENTS]
        )
        assert _permission_denied(result)

        result = _document_filter_query(
            '{metadataEqual: {key: "x", value: {string: ""}} }',
            permissions=[Permission.QUERY_DOCUMENTS]
        )
        assert _permission_denied(result)

        result = _document_filter_query(
            '{metadataGreaterEqual: {key: "str",'
            'value: {string: "a"}} }',
            permissions=[Permission.QUERY_DOCUMENTS]
        )
        assert _permission_denied(result)

        result = _document_filter_query(
            '{metadataLessEqual: {key: "semester",'
            'value: {semester: "WS 2022"}} }',
            permissions=[Permission.QUERY_DOCUMENTS]
        )
        assert _permission_denied(result)

        result = _document_filter_query(
            '{textSearch:  "abc"}',
            permissions=[Permission.QUERY_DOCUMENTS]
        )
        assert _permission_denied(result)


def test_orders_by_id():
    query = f"""
        {{
            ordersById(ids: ["{str(ORDER_0)}",
                "{str(uuid.uuid4())}",
                "{str(ORDER_1)}"]) {{
                id
                tag
                state
                created
            }}
        }}
        """

    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(Permission.QUERY_ORDERS_BY_ID),
    ).data["ordersById"]

    assert _restrict(result, ["id", "tag", "state"]) == [
        {
            "id": to_data(ORDER_0),
            "tag": to_data("a"),
            "state": to_data(OrderState.PENDING),
        },
        None,
        {
            "id": to_data(ORDER_1),
            "tag": to_data(None),
            "state": to_data(OrderState.PRINTED),
        },
    ]

    result = schema.execute_sync(
        query, context_value=context_with_permissions([])
    )
    assert _permission_denied(result)

    query = """
        {
            ordersById(ids: ["invalid"]) {
                id
            }
        }
        """

    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(Permission.QUERY_ORDERS_BY_ID),
    )
    assert result.data is None
    assert len(result.errors) > 0


def _order_filter_query(
    filter: str,
    count: int = 10,
    cursor="null",
    permission=Permission.QUERY_ORDERS,
):
    query = f"""
        {{
            orders(cursor: {cursor}, filters: [{filter}], count: {count}) {{
                results {{
                    id
                    tag
                    state
                    created
                }}
                cursor
                totalAvailable
            }}
        }}
        """
    return schema.execute_sync(
        query,
        context_value=context_with_permissions(permission)
    )


def test_orders():
    future = _future(days=5)

    result = _order_filter_query(f'{{createdBefore: "{future.isoformat()}"}}')
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [
        {"id": to_data(ORDER_0)},
        {"id": to_data(ORDER_1)},
    ]
    assert o_cursor["cursor"] is None
    assert o_cursor["totalAvailable"] == 2

    result = _order_filter_query(f'{{createdAfter: "{future.isoformat()}"}}')
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == []
    assert o_cursor["cursor"] is None
    assert o_cursor["totalAvailable"] == 0

    result = _order_filter_query(
        f'{{updatedAfter: "{_future(hours=8).isoformat()}"}}'
    )
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [{"id": to_data(ORDER_0)}]
    assert o_cursor["cursor"] is None
    assert o_cursor["totalAvailable"] == 1

    result = _order_filter_query('{tag: ""}')
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [{"id": to_data(ORDER_0)}]
    assert o_cursor["cursor"] is None
    assert o_cursor["totalAvailable"] == 1

    result = _order_filter_query(f'{{tag: "{long_string}"}}')
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == []
    assert o_cursor["cursor"] is None

    result = _order_filter_query('{tag: ""}, {tag: "a"}')
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [{"id": to_data(ORDER_0)}]
    assert o_cursor["cursor"] is None

    result = _order_filter_query("{tagIsPresent: true}")
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [{"id": to_data(ORDER_0)}]
    assert o_cursor["cursor"] is None

    result = _order_filter_query("{state: [PENDING]}")
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [{"id": to_data(ORDER_0)}]
    assert o_cursor["cursor"] is None

    result = _order_filter_query("{state: [PENDING, PRINTED]}")
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [
        {"id": to_data(ORDER_0)},
        {"id": to_data(ORDER_1)},
    ]
    assert o_cursor["cursor"] is None

    result = _order_filter_query(
        f'{{lectureIds: ["{LECTURE_1}", "{LECTURE_0}"]}}'
    )
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [
        {"id": to_data(ORDER_0)},
        {"id": to_data(ORDER_1)},
    ]
    assert o_cursor["cursor"] is None

    result = _order_filter_query(
        f'{{examinerIds: ["{EXAMINER_0}", "{EXAMINER_1}"]}}'
    )
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [
        {"id": to_data(ORDER_0)},
        {"id": to_data(ORDER_1)},
    ]
    assert o_cursor["cursor"] is None

    result = _order_filter_query(
        f'{{state: [PENDING], examinerIds: ["{EXAMINER_0}"]}}'
    )
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [
        {"id": to_data(ORDER_0)},
        {"id": to_data(ORDER_1)},
    ]
    assert o_cursor["cursor"] is None

    # permission
    result = _order_filter_query('{tag: ""}', permission=[])
    assert _permission_denied(result)

    # error cases
    result = _order_filter_query("{}")
    assert result.data is None
    assert len(result.errors) > 0

    # pagination
    result = _order_filter_query("", count=-1)
    # both returning an empty result or an error is acceptable behavior
    # when a negative count is provided, but no internal error should occur
    assert result.data is None or result.data["orders"]["results"] == []
    assert (
        not result.errors or
        not str(result.errors[0]).startswith("Internal error")
    )

    result = _order_filter_query("", count=1)
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [{"id": to_data(ORDER_0)}]
    assert o_cursor["cursor"] is not None
    assert o_cursor["totalAvailable"] == 2
    cursor = Cursor.parse(o_cursor["cursor"])
    result = _order_filter_query("", cursor=f'"{cursor}"')
    o_cursor = result.data["orders"]
    assert _restrict(o_cursor["results"], ["id"]) == [{"id": to_data(ORDER_1)}]
    assert o_cursor["cursor"] is None
    assert o_cursor["totalAvailable"] == 1

    # invalid cursor
    cursor.kind = CursorKind.DEPOSIT
    result = _order_filter_query("", cursor=f'"{cursor}"')
    assert result.data is None
    assert len(result.errors) > 0


def test_deposits_by_id():
    query = f"""
        {{
            depositsById(ids: ["{str(DEPOSIT_0)}",
                "{str(uuid.uuid4())}",
                "{str(DEPOSIT_1)}",
                "{str(DEPOSIT_3)}"]) {{
                id
                tag
                value
                created
                comment
            }}
        }}
        """

    with override_config({'pricing.currency.minor_digits': 2}):
        result = schema.execute_sync(
            query,
            context_value=context_with_permissions(
                Permission.QUERY_DEPOSITS_BY_ID
            ),
        ).data["depositsById"]

    assert _restrict(result, ["id", "tag", "value", "comment"]) == [
        {
            "id": to_data(DEPOSIT_0),
            "tag": to_data("c"),
            "value": Money(Decimal(1)).serialize(),
            "comment": None,
        },
        None,
        {
            "id": to_data(DEPOSIT_1),
            "tag": to_data("d"),
            "value": Money(Decimal(2)).serialize(),
            "comment": to_data("test_comment"),
        },
        None,
    ]

    result = schema.execute_sync(
        query, context_value=context_with_permissions([])
    )
    assert _permission_denied(result)

    query = """
        {
            depositsById(ids: ["invalid"]) {
                id
            }
        }
        """

    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(
            Permission.QUERY_DEPOSITS_BY_ID
        ),
    )
    assert result.data is None
    assert len(result.errors) > 0


def _deposit_filter_query(
    filter: str,
    count: int = 10,
    cursor="null",
    permission=Permission.QUERY_DEPOSITS,
):
    query = f"""
        {{
            deposits(cursor: {cursor}, filters: [{filter}], count: {count}) {{
                results {{
                    id
                    tag
                    value
                    created
                }}
                cursor
                totalAvailable
            }}
        }}
        """
    return schema.execute_sync(
        query,
        context_value=context_with_permissions(permission)
    )


def test_deposits():
    future = _future(days=5)

    result = _deposit_filter_query(
        f'{{createdBefore: "{future.isoformat()}"}}'
    )
    d_cursor = result.data["deposits"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DEPOSIT_0)},
        {"id": to_data(DEPOSIT_1)},
        {"id": to_data(DEPOSIT_2)},
    ]
    assert d_cursor["cursor"] is None
    assert d_cursor["totalAvailable"] == 3

    result = _deposit_filter_query(f'{{createdAfter: "{future.isoformat()}"}}')
    d_cursor = result.data["deposits"]
    assert _restrict(d_cursor["results"], ["id"]) == []
    assert d_cursor["cursor"] is None
    assert d_cursor["totalAvailable"] == 0

    result = _deposit_filter_query('{tag: "c"}')
    d_cursor = result.data["deposits"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DEPOSIT_0)},
        {"id": to_data(DEPOSIT_2)},
    ]
    assert d_cursor["cursor"] is None
    assert d_cursor["totalAvailable"] == 2

    result = _deposit_filter_query(f'{{tag: "{long_string}"}}')
    d_cursor = result.data["deposits"]
    assert _restrict(d_cursor["results"], ["id"]) == []
    assert d_cursor["cursor"] is None

    result = _deposit_filter_query('{tag: "c"}, {tag: "t"}')
    d_cursor = result.data["deposits"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DEPOSIT_2)}
    ]
    assert d_cursor["cursor"] is None

    result = _deposit_filter_query(f'{{lectureIds: ["{LECTURE_1}"]}}')
    d_cursor = result.data["deposits"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DEPOSIT_0)},
        {"id": to_data(DEPOSIT_1)},
    ]
    assert d_cursor["cursor"] is None

    result = _deposit_filter_query(
        f'{{lectureIds: ["{LECTURE_1}", "{LECTURE_0}"]}}'
    )
    d_cursor = result.data["deposits"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DEPOSIT_0)},
        {"id": to_data(DEPOSIT_1)},
        {"id": to_data(DEPOSIT_2)},
    ]
    assert d_cursor["cursor"] is None

    result = _deposit_filter_query(
        f'{{createdAfter: "{future.isoformat()}", tag: "c"}}'
    )
    d_cursor = result.data["deposits"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DEPOSIT_0)},
        {"id": to_data(DEPOSIT_2)},
    ]
    assert d_cursor["cursor"] is None

    # permission
    result = _deposit_filter_query('{tag: "c"}', permission=[])
    assert _permission_denied(result)

    # error cases
    result = _deposit_filter_query("{}")
    assert result.data is None
    assert len(result.errors) > 0

    # pagination
    result = _deposit_filter_query("", count=-1)
    # both returning an empty result or an error is acceptable behavior
    # when a negative count is provided, but no internal error should occur
    assert result.data is None or result.data["deposits"]["results"] == []
    assert (
        not result.errors or
        not str(result.errors[0]).startswith("Internal error")
    )

    result = _deposit_filter_query("", count=1)
    d_cursor = result.data["deposits"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DEPOSIT_0)}
    ]
    assert d_cursor["cursor"] is not None
    assert d_cursor["totalAvailable"] == 3
    cursor = Cursor.parse(d_cursor["cursor"])
    result = _deposit_filter_query("", cursor=f'"{cursor}"')
    d_cursor = result.data["deposits"]
    assert _restrict(d_cursor["results"], ["id"]) == [
        {"id": to_data(DEPOSIT_1)},
        {"id": to_data(DEPOSIT_2)},
    ]
    assert d_cursor["cursor"] is None
    assert d_cursor["totalAvailable"] == 2

    # invalid cursor
    cursor.kind = CursorKind.ORDER
    result = _deposit_filter_query("", cursor=f'"{cursor}"')
    assert result.data is None
    assert len(result.errors) > 0


def test_uploads_by_id():
    query = f"""
        {{
            uploadsById(ids: ["{str(UPLOAD_0)}",
                "{str(uuid.uuid4())}",
                "{str(UPLOAD_2)}",
                "{str(UPLOAD_1)}"]) {{
                id
                tag
                created
            }}
        }}
        """

    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(Permission.QUERY_UPLOADS_BY_ID),
    ).data["uploadsById"]

    assert _restrict(result, ["id", "tag"]) == [
        {"id": to_data(UPLOAD_0), "tag": to_data(None)},
        None,
        {"id": to_data(UPLOAD_2), "tag": to_data("abc")},
        {"id": to_data(UPLOAD_1), "tag": to_data("c")},
    ]

    result = schema.execute_sync(
        query, context_value=context_with_permissions([]),
    )
    assert _permission_denied(result)

    query = """
        {
            uploadsById(ids: ["invalid"]) {
                id
            }
        }
        """

    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(Permission.QUERY_UPLOADS_BY_ID),
    )
    assert result.data is None
    assert len(result.errors) > 0


def _upload_filter_query(
    filter: str,
    count: int = 10,
    cursor="null",
    permission=Permission.QUERY_UPLOADS,
):
    query = f"""
        {{
            uploads(cursor: {cursor}, filters: [{filter}], count: {count}) {{
                results {{
                    id
                    tag
                    state
                    created
                }}
                cursor
                totalAvailable
            }}
        }}
        """
    return schema.execute_sync(
        query,
        context_value=context_with_permissions(permission),
    )


def test_uploads():
    future = _future(days=5)

    result = _upload_filter_query(f'{{createdBefore: "{future.isoformat()}"}}')
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_0)},
        {"id": to_data(UPLOAD_1)},
        {"id": to_data(UPLOAD_2)},
    ]
    assert u_cursor["cursor"] is None
    assert u_cursor["totalAvailable"] == 3

    result = _upload_filter_query(f'{{createdAfter: "{future.isoformat()}"}}')
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == []
    assert u_cursor["cursor"] is None
    assert u_cursor["totalAvailable"] == 0

    result = _upload_filter_query('{tag: ""}')
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        # even empty pattern does exclude null-tag
        {"id": to_data(UPLOAD_1)},
        {"id": to_data(UPLOAD_2)},
    ]
    assert u_cursor["cursor"] is None
    assert u_cursor["totalAvailable"] == 2

    result = _upload_filter_query('{tag: "c"}, {tag: "a"}')
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_2)}
    ]
    assert u_cursor["cursor"] is None

    result = _upload_filter_query(f'{{tag: "{long_string}"}}')
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == []
    assert u_cursor["cursor"] is None

    result = _upload_filter_query("{tagIsPresent: false}")
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_0)}
    ]
    assert u_cursor["cursor"] is None

    result = _upload_filter_query("{state: [PENDING, APPROVED]}")
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_0)},
        {"id": to_data(UPLOAD_2)}
    ]
    assert u_cursor["cursor"] is None

    result = _upload_filter_query(
        "{document: {uploadState: [PENDING, APPROVED]}}"
    )
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_0)},
        {"id": to_data(UPLOAD_2)}
    ]
    assert u_cursor["cursor"] is None

    result = _upload_filter_query("{document: {requestState: [TODO]}}")
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_0)},
        {"id": to_data(UPLOAD_1)},
        {"id": to_data(UPLOAD_2)}
    ]
    assert u_cursor["cursor"] is None

    result = _upload_filter_query("{depositAvailable: false}")
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_2)}
    ]
    assert u_cursor["cursor"] is None

    result = _upload_filter_query("{rewardAvailable: false}")
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_1)},
    ]
    assert u_cursor["cursor"] is None

    result = _upload_filter_query("{rewardAvailable: true}")
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_0)},
        {"id": to_data(UPLOAD_2)},
    ]
    assert u_cursor["cursor"] is None

    # check OR semantics
    result = _upload_filter_query(
        "{rewardAvailable: false, depositAvailable: false}"
    )
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_1)},
        {"id": to_data(UPLOAD_2)},
    ]
    assert u_cursor["cursor"] is None

    # check AND semantics
    result = _upload_filter_query(
        '{tag: ""},'
        '{rewardAvailable: true, document: {requestState: [TODO]}}'
    )
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_1)},
        {"id": to_data(UPLOAD_2)},
    ]
    assert u_cursor["cursor"] is None

    result = _upload_filter_query(f'{{document: {{id: "{DOCUMENT_1}"}}}}')
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_1)}
    ]
    assert u_cursor["cursor"] is None

    result = _upload_filter_query(
        f'{{state: [PENDING], document: {{id: "{DOCUMENT_1}"}}}}'
    )
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_0)},
        {"id": to_data(UPLOAD_1)}
    ]
    assert u_cursor["cursor"] is None

    user_perms = [Permission.QUERY_UPLOADS, Permission.ACCESS_USER_DATA]
    result = _upload_filter_query(
        '{assignedUser: ["user1"]}', permission=user_perms
    )
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_1)}
    ]
    assert u_cursor["cursor"] is None

    result = _upload_filter_query(
        '{assignedUser: [null, "user2"]}', permission=user_perms
    )
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_0)},
        {"id": to_data(UPLOAD_2)},
    ]
    assert u_cursor["cursor"] is None

    # permission
    result = _upload_filter_query('{tag: ""}', permission=[])
    assert _permission_denied(result)

    result = _upload_filter_query(
        '{assignedUser: ["null"]}', permission=Permission.QUERY_UPLOADS
    )
    assert _permission_denied(result)

    # error cases
    result = _upload_filter_query("{}")
    assert result.data is None
    assert len(result.errors) > 0

    result = _upload_filter_query('{tag: "", document: { }}')
    assert result.data is None
    assert len(result.errors) > 0

    # pagination
    result = _upload_filter_query("", count=-1)
    # both returning an empty result or an error is acceptable behavior
    # when a negative count is provided, but no internal error should occur
    assert result.data is None or result.data["uploads"]["results"] == []
    assert (
        not result.errors or
        not str(result.errors[0]).startswith("Internal error")
    )

    result = _upload_filter_query("", count=1)
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_0)}
    ]
    assert u_cursor["cursor"] is not None
    assert u_cursor["totalAvailable"] == 3
    cursor = Cursor.parse(u_cursor["cursor"])
    result = _upload_filter_query("", cursor=f'"{cursor}"')
    u_cursor = result.data["uploads"]
    assert _restrict(u_cursor["results"], ["id"]) == [
        {"id": to_data(UPLOAD_1)},
        {"id": to_data(UPLOAD_2)},
    ]
    assert u_cursor["cursor"] is None
    assert u_cursor["totalAvailable"] == 2

    # invalid cursor
    cursor.kind = CursorKind.ORDER
    result = _upload_filter_query("", cursor=f'"{cursor}"')
    assert result.data is None
    assert len(result.errors) > 0


def test_exam_requests_by_id():
    query = f"""
        {{
            examRequestsById(ids: ["{str(REQUEST_1)}",
                "{str(uuid.uuid4())}",
                "{str(REQUEST_2)}",
                "{str(REQUEST_0)}"]) {{
                id
                state
                created
            }}
        }}
        """

    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(
            Permission.QUERY_REQUESTS_BY_ID
        ),
    ).data["examRequestsById"]

    assert _restrict(result, ["id", "state"]) == [
        {"id": to_data(REQUEST_1), "state": to_data(RequestState.TODO)},
        None,
        {"id": to_data(REQUEST_2), "state": to_data(RequestState.REJECTED)},
        {"id": to_data(REQUEST_0), "state": to_data(RequestState.NEW)},
    ]

    result = schema.execute_sync(
        query, context_value=context_with_permissions([])
    )
    assert _permission_denied(result)

    query = """
        {
            examRequestsById(ids: ["invalid"]) {
                id
            }
        }
        """

    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(
            Permission.QUERY_REQUESTS_BY_ID
        ),
    )
    assert result.data is None
    assert len(result.errors) > 0


def _request_filter_query(
    filter: str,
    count: int = 10,
    cursor="null",
    permission=Permission.QUERY_REQUESTS,
):
    query = f"""
        {{
            examRequests(cursor: {cursor}, filters: [{filter}],
                         count: {count}) {{
                results {{
                    id
                    state
                    created
                }}
                cursor
                totalAvailable
            }}
        }}
        """
    return schema.execute_sync(
        query,
        context_value=context_with_permissions(permission),
    )


def test_exam_requests():
    future = _future(days=5)

    result = _request_filter_query(
        f'{{createdBefore: "{future.isoformat()}"}}'
    )
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == [
        {"id": to_data(REQUEST_0)},
        {"id": to_data(REQUEST_1)},
        {"id": to_data(REQUEST_2)},
    ]
    assert r_cursor["cursor"] is None
    assert r_cursor["totalAvailable"] == 3

    result = _request_filter_query(f'{{createdAfter: "{future.isoformat()}"}}')
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == []
    assert r_cursor["cursor"] is None
    assert r_cursor["totalAvailable"] == 0

    result = _request_filter_query(
        f'{{state: [TODO]}}, {{createdBefore: "{future.isoformat()}"}}'
    )
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == [
        {"id": to_data(REQUEST_1)}
    ]
    assert r_cursor["cursor"] is None
    assert r_cursor["totalAvailable"] == 1

    result = _request_filter_query("{state: [NEW, REJECTED]}")
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == [
        {"id": to_data(REQUEST_0)},
        {"id": to_data(REQUEST_2)},
    ]
    assert r_cursor["cursor"] is None

    result = _request_filter_query(
        "{document: {requestState: [NEW, REJECTED]}}"
    )
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == [
        {"id": to_data(REQUEST_0)},
        {"id": to_data(REQUEST_2)},
    ]
    assert r_cursor["cursor"] is None

    result = _request_filter_query("{document: {uploadState: [PENDING]}}")
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == [
        {"id": to_data(REQUEST_0)},
        {"id": to_data(REQUEST_1)},
        {"id": to_data(REQUEST_2)}
    ]
    assert r_cursor["cursor"] is None

    result = _request_filter_query(f'{{document: {{id: "{DOCUMENT_4}"}}}}')
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == [
        {"id": to_data(REQUEST_2)}
    ]
    assert r_cursor["cursor"] is None

    result = _request_filter_query(
        f'{{document: {{id: "{DOCUMENT_4}", public: true}}}}'
    )
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == [
        {"id": to_data(REQUEST_1)},
        {"id": to_data(REQUEST_2)}
    ]
    assert r_cursor["cursor"] is None

    user_perms = [Permission.QUERY_REQUESTS, Permission.ACCESS_USER_DATA]
    result = _request_filter_query(
        '{assignedUser: ["user1"]}', permission=user_perms
    )
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == [
        {"id": to_data(REQUEST_1)}
    ]
    assert r_cursor["cursor"] is None

    result = _request_filter_query(
        '{assignedUser: [null, "user3"]}', permission=user_perms
    )
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == [
        {"id": to_data(REQUEST_0)},
        {"id": to_data(REQUEST_2)},
    ]
    assert r_cursor["cursor"] is None

    # permission
    result = _request_filter_query("{ }", permission=[])
    assert _permission_denied(result)

    result = _request_filter_query(
        '{assignedUser: [null]}', permission=Permission.QUERY_REQUESTS
    )
    assert _permission_denied(result)

    # error cases
    result = _request_filter_query("{}")
    assert result.data is None
    assert len(result.errors) > 0

    # pagination
    result = _request_filter_query("", count=-1)
    # both returning an empty result or an error is acceptable behavior
    # when a negative count is provided, but no internal error should occur
    assert result.data is None or result.data["examRequests"]["results"] == []
    assert (
        not result.errors or
        not str(result.errors[0]).startswith("Internal error")
    )

    result = _request_filter_query("", count=1)
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == [
        {"id": to_data(REQUEST_0)}
    ]
    assert r_cursor["cursor"] is not None
    assert r_cursor["totalAvailable"] == 3
    cursor = Cursor.parse(r_cursor["cursor"])
    result = _request_filter_query("", cursor=f'"{cursor}"')
    r_cursor = result.data["examRequests"]
    assert _restrict(r_cursor["results"], ["id"]) == [
        {"id": to_data(REQUEST_1)},
        {"id": to_data(REQUEST_2)},
    ]
    assert r_cursor["cursor"] is None
    assert r_cursor["totalAvailable"] == 2

    # invalid cursor
    cursor.kind = CursorKind.ORDER
    result = _request_filter_query("", cursor=f'"{cursor}"')
    assert result.data is None
    assert len(result.errors) > 0


def _task_filter_query(
    filter: str,
    count: int = 10,
    cursor="null",
    permission=[Permission.QUERY_TASKS, Permission.ACCESS_USER_DATA],
):
    query = f"""
        {{
            tasks(cursor: {cursor}, filters: [{filter}], count: {count}) {{
                results {{
                    ... on DocumentUpload {{
                        u_id: id
                    }}
                    ... on ExamRequest {{
                        r_id: id
                    }}
                    taskType
                    created
                    isFinished
                }}
                cursor
                totalAvailable
            }}
        }}
        """
    return schema.execute_sync(
        query,
        context_value=context_with_permissions(permission),
    )


def test_tasks():
    result = _task_filter_query('')
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"r_id": to_data(REQUEST_0)},
        {"u_id": to_data(UPLOAD_0)},
        {"u_id": to_data(UPLOAD_1)},
        {"r_id": to_data(REQUEST_1)},
        {"r_id": to_data(REQUEST_2)},
        {"u_id": to_data(UPLOAD_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 6

    result = _task_filter_query(
        f'{{createdBefore: "{_future(days=1, hours=5).isoformat()}"}}'
    )
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"u_id": to_data(UPLOAD_1)},
        {"r_id": to_data(REQUEST_1)},
        {"r_id": to_data(REQUEST_2)},
        {"u_id": to_data(UPLOAD_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 4

    result = _task_filter_query(
        f'{{createdAfter: "{_future(days=1, hours=5).isoformat()}"}}'
    )
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"r_id": to_data(REQUEST_0)},
        {"u_id": to_data(UPLOAD_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 2

    result = _task_filter_query('{taskType: [UPLOAD]}')
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"u_id": to_data(UPLOAD_0)},
        {"u_id": to_data(UPLOAD_1)},
        {"u_id": to_data(UPLOAD_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 3

    result = _task_filter_query('{taskType: [UPLOAD], isFinished: true}')
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"u_id": to_data(UPLOAD_0)},
        {"u_id": to_data(UPLOAD_1)},
        {"r_id": to_data(REQUEST_2)},
        {"u_id": to_data(UPLOAD_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 4

    result = _task_filter_query('{taskType: [EXAM_REQUEST]}')
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"r_id": to_data(REQUEST_0)},
        {"r_id": to_data(REQUEST_1)},
        {"r_id": to_data(REQUEST_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 3

    result = _task_filter_query(
        '{taskType: [EXAM_REQUEST], isFinished: false}'
    )
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"r_id": to_data(REQUEST_0)},
        {"u_id": to_data(UPLOAD_0)},
        {"r_id": to_data(REQUEST_1)},
        {"r_id": to_data(REQUEST_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 4

    result = _task_filter_query('{taskType: []}')
    t_cursor = result.data["tasks"]
    assert t_cursor["results"] == []
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 0

    result = _task_filter_query('{isFinished: true}')
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"u_id": to_data(UPLOAD_1)},
        {"r_id": to_data(REQUEST_2)},
        {"u_id": to_data(UPLOAD_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 3

    result = _task_filter_query('{isFinished: false}')
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"r_id": to_data(REQUEST_0)},
        {"u_id": to_data(UPLOAD_0)},
        {"r_id": to_data(REQUEST_1)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 3

    result = _task_filter_query('{assignedUser: ["user1"]}')
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"u_id": to_data(UPLOAD_1)},
        {"r_id": to_data(REQUEST_1)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 2

    result = _task_filter_query('{assignedUser: [null, "user2"]}')
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"r_id": to_data(REQUEST_0)},
        {"u_id": to_data(UPLOAD_0)},
        {"u_id": to_data(UPLOAD_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 3

    # permission
    result = _task_filter_query("{ }", permission=[])
    assert _permission_denied(result)

    result = _task_filter_query(
        '{assignedUser: [null]}', permission=Permission.QUERY_TASKS
    )
    assert _permission_denied(result)

    # error cases
    result = _task_filter_query("{}")
    assert result.data is None
    assert len(result.errors) > 0

    # pagination
    result = _task_filter_query("", count=-1)
    # both returning an empty result or an error is acceptable behavior
    # when a negative count is provided, but no internal error should occur
    assert result.data is None or result.data["tasks"]["results"] == []
    assert (
        not result.errors or
        not str(result.errors[0]).startswith("Internal error")
    )

    result = _task_filter_query("", count=1)
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"r_id": to_data(REQUEST_0)}
    ]
    assert t_cursor["cursor"] is not None
    assert t_cursor["totalAvailable"] == 6
    cursor = Cursor.parse(t_cursor["cursor"])
    result = _task_filter_query("", cursor=f'"{cursor}"', count=2)
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"u_id": to_data(UPLOAD_0)},
        {"u_id": to_data(UPLOAD_1)},
    ]
    assert t_cursor["cursor"] is not None
    assert t_cursor["totalAvailable"] == 5
    cursor = Cursor.parse(t_cursor["cursor"])
    result = _task_filter_query("", cursor=f'"{cursor}"')
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"r_id": to_data(REQUEST_1)},
        {"r_id": to_data(REQUEST_2)},
        {"u_id": to_data(UPLOAD_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 3

    result = _task_filter_query("{taskType: [EXAM_REQUEST]}", count=2)
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"r_id": to_data(REQUEST_0)},
        {"r_id": to_data(REQUEST_1)},
    ]
    assert t_cursor["cursor"] is not None
    assert t_cursor["totalAvailable"] == 3
    cursor = Cursor.parse(t_cursor["cursor"])
    result = _task_filter_query(
        "{taskType: [EXAM_REQUEST]}", cursor=f'"{cursor}"'
    )
    t_cursor = result.data["tasks"]
    assert _restrict(t_cursor["results"], ["u_id", "r_id"]) == [
        {"r_id": to_data(REQUEST_2)}
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 1

    # invalid cursor
    cursor.kind = CursorKind.ORDER
    cursor.child.kind = CursorKind.ORDER
    result = _task_filter_query("", cursor=f'"{cursor}"')
    assert result.data is None
    assert len(result.errors) > 0


def _deposit_query_for_filter(filter: Any):
    list = []
    stmt = deposits.select().where(filter)
    with database.connect() as con:
        result = con.execute(stmt)
        for row in result:
            list.append(row.deposit_id)
    return list


def test_comparison_clause():
    filter = create_filter(
        comparison_clause(
            deposits.c.deposit_id, DEPOSIT_0, FilterOperator.EQUAL
        )
    )
    assert _deposit_query_for_filter(filter) == [DEPOSIT_0]
    filter = create_filter(
        comparison_clause(deposits.c.value, 500, FilterOperator.GREATER_EQUAL)
    )
    assert _deposit_query_for_filter(filter) == [DEPOSIT_2]
    filter = create_filter(
        comparison_clause(deposits.c.value, 150, FilterOperator.LESS_EQUAL)
    )
    assert _deposit_query_for_filter(filter) == [DEPOSIT_0]
    with pytest.raises(ValueError):
        comparison_clause(deposits.c.value, 150, 0)


def test_matching_clause():
    filter = create_filter(matching_clause(deposits.c.user_identifier, "abc"))
    assert len(_deposit_query_for_filter(filter)) == 0
    filter = create_filter(matching_clause(deposits.c.user_identifier, ""))
    assert len(_deposit_query_for_filter(filter)) == 3
    filter = create_filter(matching_clause(deposits.c.user_identifier, "c"))
    assert _deposit_query_for_filter(filter) == [DEPOSIT_0, DEPOSIT_2]
    filter = create_filter(matching_clause(deposits.c.user_identifier, "%"))
    assert _deposit_query_for_filter(filter) == [DEPOSIT_2]
    filter = create_filter(matching_clause(deposits.c.user_identifier, "_"))
    assert _deposit_query_for_filter(filter) == [DEPOSIT_2]


def _is_masked(error):
    return str(error).startswith("Internal error")


@pytest.mark.asyncio
async def test_error_masking():
    context = context_with_permissions([])
    # invalid query
    query = "{ invalid { id } }"
    result = schema.execute_sync(query, context_value=context)
    assert not _is_masked(result.errors[0])

    # invalid query
    query = "{ lectures { } }"
    result = schema.execute_sync(query, context_value=context)
    assert not _is_masked(result.errors[0])

    # invalid query
    query = "{ documents(cursor: null, filters: [0]) { id } }"
    result = schema.execute_sync(query, context_value=context)
    assert not _is_masked(result.errors[0])

    # missing permission
    query = "{ documents(cursor: null, filters: []) { results { id } } }"
    result = schema.execute_sync(query, context_value=context)
    assert not _is_masked(result.errors[0])

    # invalid filter
    query = "{ documents(cursor: null, filters: [{}]) { results { id } } }"
    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(Permission.QUERY_DOCUMENTS),
    )
    assert not _is_masked(result.errors[0])

    # invalid filter
    query = (
        "{ documents(cursor: null, filters: ["
        "{documentType: [ORAL_EXAM], "
        "oralExamState: [APPROVED]}])"
        "{ results { id } } } "
    )
    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(Permission.QUERY_DOCUMENTS),
    )
    assert not _is_masked(result.errors[0])

    # invalid cursor kind
    cursor = Cursor(CursorKind.ORDER, _future(days=1), DOCUMENT_0)
    query = (
        f'{{ documents(cursor: "{cursor}", filters: [])'
        '{ results { id } } }'
    )
    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(Permission.QUERY_DOCUMENTS),
    )
    assert not _is_masked(result.errors[0])

    # syntactically invalid cursor
    query = '{ documents(cursor: "abc", filters: []) { results { id } } }'
    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(Permission.QUERY_DOCUMENTS),
    )
    assert not _is_masked(result.errors[0])

    # syntactically invalid semester
    query = (
        '{ documents(cursor: null, filters: [{ semesterBefore: "WS012"}])'
        '{ results { id } } }'
    )
    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(Permission.QUERY_DOCUMENTS),
    )
    assert not _is_masked(result.errors[0])

    # missing context 1
    query = '{ documents(cursor: null, filters: []) { results { id } } }'
    result = schema.execute_sync(query)
    assert _is_masked(result.errors[0])

    # missing context 2
    query = '{ lectures { id, aliases } }'
    result = await schema.execute(query)
    assert _is_masked(result.errors[0])
