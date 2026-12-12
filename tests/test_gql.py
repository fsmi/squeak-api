import copy
import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

import pytest
import strawberry
from strawberry.schema.config import StrawberryConfig

from squeak_api import (Cursor, CursorKind, Deposit, DepositCursor, DocumentId,
                        DocumentUpload, Language, Lecture, LectureId, Money,
                        OralExam, OralExamType, Order, OrderCursor, OrderState,
                        Rating, Semester, SemesterKind, SolutionType,
                        UploadCursor, UploadState, WrittenExam,
                        WrittenExamType)
from squeak_api.auth import User, UserRoles
from squeak_api.document import DocumentCursor, DocumentType
from squeak_api.order import ExamRequest, ExamRequestCursor, RequestState
from squeak_api.permission import Permission
from squeak_api.scalars import scalar_map

from .utils.auth import context_with_permissions
from .utils.config import override_config


# Different kinds of values are "serialized" in different ways by
# the strawberry executor. Here, all cases are defined in one place.
def to_data(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value
    if isinstance(value, Enum):
        return value.name
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Money):
        return value.serialize()
    return str(value)


def _define_schema(query: type):
    return strawberry.Schema(
        query,
        types=[WrittenExam, OralExam],
        config=StrawberryConfig(scalar_map=scalar_map),
    )


def test_serialize_semester():
    assert str(Semester(SemesterKind.WS, 2020)) == "WS 2020"
    assert str(Semester(SemesterKind.SS, 2011)) == "SS 2011"
    assert str(Semester(SemesterKind.SS, 111)) == "SS 0111"


def test_parse_semester():
    assert Semester.parse("WS 2020") == Semester(SemesterKind.WS, 2020)
    assert Semester.parse("WS2020") == Semester(SemesterKind.WS, 2020)
    assert Semester.parse("SS 21") == Semester(SemesterKind.SS, 2021)
    with pytest.raises(ValueError):
        Semester.parse("abc")
    with pytest.raises(ValueError):
        Semester.parse("WW 2020")
    with pytest.raises(ValueError):
        Semester.parse("WWS 2020")
    with pytest.raises(ValueError):
        Semester.parse("WS 1")
    with pytest.raises(ValueError):
        Semester.parse("WS 333")
    with pytest.raises(ValueError):
        Semester.parse("WS 55555")


def test_compare_semester():
    assert Semester.parse("WS 20") == Semester.parse("WS 2020")
    assert Semester.parse("WS 20") < Semester.parse("SS 21")
    assert Semester.parse("SS 21") < Semester.parse("WS 21")
    assert Semester.parse("SS 21") <= Semester.parse("SS 21")
    assert not (Semester.parse("SS 21") < Semester.parse("SS 21"))
    assert Semester.parse("SS 21") != 0
    with pytest.raises(TypeError):
        assert Semester.parse("SS 21") < 0


def test_hash_semester():
    assert hash(Semester(SemesterKind.WS, 2020))


def test_semester_repr():
    assert (
        repr(Semester(SemesterKind.WS, 2020))
        == "Semester(SemesterKind.WS, 2020)"
    )


def test_compare_language():
    assert Language("en") == Language("en")
    assert Language("en") != Language("de")


def test_hash_language():
    assert hash(Language("en"))


def test_language_repr():
    assert repr(Language("en")) == "Language(\"en\")"


def test_lecture_repr():
    id = LectureId(uuid.uuid1(0, 0))
    lecture = Lecture(id, "LA", True, None)
    assert (
        repr(lecture)
        == f"<Lecture: id={id}, display_name=LA, validated=True>"
    )


def test_serialize_money():
    assert Money(Decimal(0)).serialize() == 0
    assert Money(Decimal(10)).serialize() == 1000000
    assert Money(Decimal(-1)).serialize() == -100000
    assert Money(Decimal("0.015")).serialize() == 1500


# Money is an integer type with fixed unit
def test_parse_money():
    assert Money.parse(0) == Money(Decimal(0))
    assert Money.parse(1000000) == Money(Decimal(10))
    assert Money.parse(-100000) == Money(Decimal(-1))
    assert Money.parse(1500) == Money(Decimal("0.015"))


def test_format_money():
    with override_config({
        "pricing.currency.symbol": "€",
    }):
        assert Money(Decimal(0)).formatted() == "0.00 €"
        assert Money(Decimal("1.1")).formatted() == "1.10 €"
        assert Money(Decimal("14.56")).formatted() == "14.56 €"
        assert Money(Decimal("-3.02")).formatted() == "-3.02 €"
        assert Money(Decimal("7.77")).formatted(include_symbol=False) == "7.77"
        assert Money(Decimal("7.77")).formatted(
            separator=",", include_symbol=False
        ) == "7,77"

    with override_config({
        "pricing.currency.symbol": "€",
        "pricing.currency.minor_digits": 1,
    }):
        assert Money(Decimal("14.5")).formatted() == "14.5 €"


def test_compare_money():
    assert Money(Decimal(10)) == Money(Decimal("10"))
    assert Money(Decimal(9)) < Money(Decimal(10))
    assert Money(Decimal(-1)) < Money(Decimal(10))
    assert Money(Decimal(10)) <= Money(Decimal(10))
    assert not (Money(Decimal(0)) < Money(Decimal(-1)))
    assert Money(Decimal(0)) != 0
    with pytest.raises(TypeError):
        assert Money(Decimal(0)) < 0


def test_money_ops():
    assert Money(Decimal(1)) + Money(Decimal(2)) == Money(Decimal(3))
    assert Money(Decimal(1)) - Money(Decimal(2)) == Money(Decimal(-1))
    with pytest.raises(TypeError):
        assert Money(Decimal(1)) + "1"
    with pytest.raises(TypeError):
        assert Money(Decimal(1)) - "1"


def test_hash_money():
    assert hash(Money(Decimal(10)))


def test_money_repr():
    assert repr(Money(Decimal(10))) == "Money(Decimal('10'))"


def test_serialize_cursor():
    id = uuid.uuid1(0, 0)
    time = datetime.now()
    assert (
        str(Cursor(CursorKind.DOCUMENT, time, id))
        == f"document;{time.isoformat()};{id}"
    )
    assert (
        str(Cursor(CursorKind.ORDER, time, id))
        == f"order;{time.isoformat()};{id}"
    )
    cursor = Cursor(CursorKind.ORDER, time, id)
    cursor.child = Cursor(CursorKind.UPLOAD, time, id)
    cursor.child.child = Cursor(CursorKind.REQUEST, time, id)
    suffix = f";{time.isoformat()};{id}"
    assert str(cursor) == f"order{suffix}!upload{suffix}!request{suffix}"
    cursor.child = Cursor(None, None, None)
    cursor.child.child = Cursor(CursorKind.REQUEST, time, id)
    assert str(cursor) == f"order{suffix}!null!request{suffix}"


def test_parse_cursor():
    id = uuid.uuid1(0, 0)
    time = datetime.now()
    assert Cursor.parse(f"document;{time.isoformat()};{id}") == Cursor(
        CursorKind.DOCUMENT, time, id
    )
    assert Cursor.parse(f"order;{time.isoformat()};{id}") == Cursor(
        CursorKind.ORDER, time, id
    )
    expected = Cursor(CursorKind.UPLOAD, time, id)
    expected.child = Cursor(CursorKind.REQUEST, time, id)
    input = f"upload;{time.isoformat()};{id}!request;{time.isoformat()};{id}"
    assert Cursor.parse(input) == expected
    expected.child = Cursor(None, None, None)
    assert Cursor.parse(f"upload;{time.isoformat()};{id}!null") == expected

    with pytest.raises(ValueError):
        Cursor.parse("abc")
    with pytest.raises(ValueError):
        Cursor.parse("a;2020;123")
    with pytest.raises(ValueError):
        Cursor.parse(f"abc;{time.isoformat()};{id}")
    with pytest.raises(ValueError):
        Cursor.parse(f"written_exam;{time.isoformat()};123")
    with pytest.raises(ValueError):
        Cursor.parse("written_exam")
    with pytest.raises(ValueError):
        Cursor.parse(f"written_exam;{time.isoformat()};{id};")
    with pytest.raises(ValueError):
        Cursor.parse(f"written_exam;{time.isoformat()};{id}!")
    with pytest.raises(ValueError):
        Cursor.parse("null")
    with pytest.raises(ValueError):
        Cursor.parse("null!null")
    with pytest.raises(ValueError):
        input = f"upload;{time.isoformat()};{id}"
        input = "!".join([input, input, input])
        input = "!".join([input, input, input])
        Cursor.parse(input)


def test_compare_cursor():
    id = uuid.uuid1(0, 0)
    id2 = uuid.uuid1(1, 1)
    time = datetime.now()
    assert Cursor(CursorKind.DOCUMENT, time, id) == Cursor(
        CursorKind.DOCUMENT, time, id
    )
    assert Cursor(CursorKind.DOCUMENT, time, id) != Cursor(
        CursorKind.ORDER, time, id
    )
    assert Cursor(CursorKind.DOCUMENT, time, id) != Cursor(
        CursorKind.DOCUMENT, time, id2
    )
    assert Cursor(CursorKind.DOCUMENT, time, id) != 0
    cursor_1 = Cursor(CursorKind.DOCUMENT, time, id)
    cursor_2 = Cursor(CursorKind.DOCUMENT, time, id)
    cursor_1.child = cursor_2
    assert cursor_1 != cursor_2


def test_hash_cursor():
    id = uuid.uuid1(0, 0)
    time = datetime.now()
    assert hash(Cursor(CursorKind.DOCUMENT, time, id))


def test_cursor_repr():
    id = uuid.uuid1(0, 0)
    time = datetime.now()
    assert (
        repr(Cursor(CursorKind.DOCUMENT, time, id))
        == f"Cursor(CursorKind.DOCUMENT, {time}, {id}, None)"
    )


def test_cursor_chaining():
    id = uuid.uuid1(0, 0)
    time = datetime.now()
    cursor_1 = Cursor(CursorKind.DOCUMENT, time, id)
    cursor_2 = Cursor(CursorKind.ORDER, time, id)
    chained = Cursor(CursorKind.DOCUMENT, time, id)
    chained.child = cursor_2

    assert cursor_1.to_list() == [cursor_1]
    assert Cursor.from_list([cursor_1]) == cursor_1
    assert chained.to_list() == [cursor_1, cursor_2]
    assert Cursor.from_list([cursor_1, cursor_2]) == chained

    chained.child = Cursor(None, None, None)
    assert chained.to_list() == [cursor_1, None]
    assert Cursor.from_list([cursor_1, None]) == chained

    chained = Cursor(None, None, None)
    chained.child = cursor_2
    assert chained.to_list() == [None, cursor_2]
    assert Cursor.from_list([None, cursor_2]) == chained


def test_document_type_conversion():
    assert (
        DocumentType.from_written_type(WrittenExamType.EXAM)
        == DocumentType.WRITTEN_EXAM
    )
    assert (
        DocumentType.from_written_type(WrittenExamType.TRANSCRIPT)
        == DocumentType.WRITTEN_TRANSCRIPT
    )
    assert (
        DocumentType.from_written_type(WrittenExamType.MOCK)
        == DocumentType.WRITTEN_MOCK
    )
    assert (
        DocumentType.from_oral_type(OralExamType.EXAM)
        == DocumentType.ORAL_EXAM
    )
    assert (
        DocumentType.from_oral_type(OralExamType.REEXAM)
        == DocumentType.ORAL_REEXAM
    )


@pytest.mark.parametrize(
    "p_comment,i_comment,file_exists,num_pages,published_on,downloadable",
    [
        (None, None, False, None, None, False),
        (
            "p_comment",
            "i_comment",
            True,
            42,
            date.fromisoformat("2010-10-10"),
            False,
        ),
        ("", "", True, -1, None, True),
    ],
)
def test_written_exam_response(
    p_comment, i_comment, file_exists, num_pages, published_on, downloadable
):
    id = DocumentId(uuid.uuid1(0, 0))
    doc_date = date.fromisoformat("2000-01-01")
    doc_updated = datetime.now()
    public = not (published_on is None)
    written_exam = WrittenExam(
        id=id,
        date=doc_date,
        semester=Semester(SemesterKind.SS, 2021),
        languages=[Language("de")],
        public_comment=p_comment,
        internal_comment=i_comment,
        file_exists=file_exists,
        num_pages=num_pages,
        published_on=published_on,
        downloadable=downloadable,
        rating=Rating.NEUTRAL,
        last_updated=doc_updated,
        metadata=[],
        written_type=WrittenExamType.EXAM,
        solution=SolutionType.OFFICIAL,
    )
    query = """
        {
            writtenExam {
                id
                date
                semester
                publicComment
                file
                numPages
                publishedOn
                public
                downloadable
                rating
                lastUpdated
                writtenType
                type
                solution
            }
        }
        """

    expected_data = {
        "id":               to_data(written_exam.id),
        "date":             to_data(written_exam.date),
        "semester":         to_data(written_exam.semester),
        "publicComment":    to_data(written_exam.public_comment),
        "numPages":         to_data(written_exam.num_pages),
        "publishedOn":      to_data(written_exam.published_on),
        "public":           to_data(public),
        "downloadable":     to_data(written_exam.downloadable),
        "rating":           to_data(written_exam.rating),
        "lastUpdated":      to_data(written_exam.last_updated),
        "writtenType":      to_data(written_exam.written_type),
        "type":             to_data(
            DocumentType.from_written_type(written_exam.written_type)
        ),
        "solution":         to_data(written_exam.solution),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def written_exam(self) -> WrittenExam:
            return written_exam

    schema = _define_schema(Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(
        query, context_value=context_with_permissions([])
    ).data["writtenExam"]
    assert (result["file"] is not None) == (file_exists and downloadable)
    del result["file"]
    assert result == expected_data

    query = "{ writtenExam { file originalFile internalComment } }"
    expected_data = {
        "internalComment":  to_data(written_exam._internal_comment),
    }
    result = schema.execute_sync(
        query, context_value=context_with_permissions(
            Permission.ACCESS_INTERNAL_DOCUMENT_DATA
        ),
    ).data["writtenExam"]
    assert (result["file"] is not None) == file_exists
    del result["file"]
    assert (result["originalFile"] is not None) == file_exists
    del result["originalFile"]
    assert result == expected_data

    response = schema.execute_sync(
        query,
        context_value=context_with_permissions([]),
    )
    assert response.data["writtenExam"]["internalComment"] is None
    assert str(response.errors[0]).startswith("Access denied")


@pytest.mark.parametrize(
    "p_comment,i_comment,file_exists,num_pages,published_on,downloadable",
    [
        (None, None, False, None, None, False),
        (
            "p_comment",
            "i_comment",
            True,
            42,
            date.fromisoformat("2010-10-10"),
            False,
        ),
        ("", "", True, -1, None, True),
    ],
)
def test_oral_exam_response(
    p_comment, i_comment, file_exists, num_pages, published_on, downloadable
):
    id = DocumentId(uuid.uuid1(0, 0))
    doc_date = date.fromisoformat("2000-01-01")
    doc_updated = datetime.now()
    public = not (published_on is None)
    oral_exam = OralExam(
        id=id,
        date=doc_date,
        semester=Semester(SemesterKind.SS, 2021),
        languages=[Language("de")],
        public_comment=p_comment,
        internal_comment=i_comment,
        file_exists=file_exists,
        num_pages=num_pages,
        published_on=published_on,
        downloadable=downloadable,
        rating=Rating.NEUTRAL,
        last_updated=doc_updated,
        metadata=[],
        oral_type=OralExamType.EXAM,
    )
    query = """
        {
            oralExam {
                id
                date
                semester
                publicComment
                file
                numPages
                publishedOn
                public
                downloadable
                rating
                lastUpdated
                oralType
                type
            }
        }
        """

    expected_data = {
        "id":               to_data(oral_exam.id),
        "date":             to_data(oral_exam.date),
        "semester":         to_data(oral_exam.semester),
        "publicComment":    to_data(oral_exam.public_comment),
        "numPages":         to_data(oral_exam.num_pages),
        "publishedOn":      to_data(oral_exam.published_on),
        "public":           to_data(public),
        "downloadable":     to_data(oral_exam.downloadable),
        "rating":           to_data(oral_exam.rating),
        "lastUpdated":      to_data(oral_exam.last_updated),
        "oralType":         to_data(oral_exam.oral_type),
        "type":             to_data(
            DocumentType.from_oral_type(oral_exam.oral_type)
        ),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def oral_exam(self) -> OralExam:
            return oral_exam

    schema = _define_schema(Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(
        query, context_value=context_with_permissions([])
    ).data["oralExam"]
    assert (result["file"] is not None) == (file_exists and downloadable)
    del result["file"]
    assert result == expected_data

    query = "{ oralExam { file originalFile internalComment } }"
    expected_data = {
        "internalComment":  to_data(oral_exam._internal_comment),
    }
    result = schema.execute_sync(
        query, context_value=context_with_permissions(
            Permission.ACCESS_INTERNAL_DOCUMENT_DATA
        ),
    ).data["oralExam"]
    assert (result["file"] is not None) == file_exists
    del result["file"]
    assert (result["originalFile"] is not None) == file_exists
    del result["originalFile"]
    assert result == expected_data

    response = schema.execute_sync(
        query,
        context_value=context_with_permissions([]),
    )
    assert response.data["oralExam"]["internalComment"] is None
    assert str(response.errors[0]).startswith("Access denied")


# documents with equal id are considered equal
def test_oral_exam_eq():
    id = DocumentId(uuid.uuid1(0, 0))
    document = OralExam(
        id=id,
        date=date.fromisoformat("2000-01-01"),
        semester=Semester(SemesterKind.SS, 2021),
        languages=[Language("de")],
        public_comment=None,
        internal_comment=None,
        file_exists=False,
        num_pages=None,
        published_on=None,
        downloadable=False,
        rating=Rating.NEUTRAL,
        last_updated=datetime.now(),
        metadata=[],
        oral_type=OralExamType.EXAM,
    )
    document2 = copy.deepcopy(document)
    document2.public_comment = "A comment."
    document3 = copy.deepcopy(document)
    document3.id = DocumentId(uuid.uuid1(1, 1))

    assert document == document
    assert document == document2
    assert document != document3
    assert document != 0


# documents with equal id are considered equal
def test_written_exam_eq():
    id = DocumentId(uuid.uuid1(0, 0))
    document = WrittenExam(
        id=id,
        date=date.fromisoformat("2000-01-01"),
        semester=Semester(SemesterKind.SS, 2021),
        languages=[Language("de")],
        public_comment=None,
        internal_comment=None,
        file_exists=False,
        num_pages=None,
        published_on=None,
        downloadable=False,
        rating=Rating.NEUTRAL,
        last_updated=datetime.now(),
        metadata=[],
        written_type=WrittenExamType.EXAM,
        solution=SolutionType.OFFICIAL,
    )
    document2 = copy.deepcopy(document)
    document2.public_comment = "A comment."
    document3 = copy.deepcopy(document)
    document3.id = DocumentId(uuid.uuid1(1, 1))

    assert document == document
    assert document == document2
    assert document != document3
    assert document != 0


def test_oral_exam_repr():
    id = DocumentId(uuid.uuid1(0, 0))
    document = OralExam(
        id=id,
        date=date.fromisoformat("2000-01-01"),
        semester=Semester(SemesterKind.SS, 2021),
        languages=[Language("de")],
        public_comment=None,
        internal_comment=None,
        file_exists=False,
        num_pages=None,
        published_on=None,
        downloadable=False,
        rating=Rating.NEUTRAL,
        last_updated=datetime.now(),
        metadata=[],
        oral_type=OralExamType.EXAM,
    )
    assert repr(document) == (
        f"<OralExam: id={id}, date=2000-01-01, semester=SS 2021, "
        "file_exists=False, oral_type=EXAM, >"
    )


def test_written_exam_repr():
    id = DocumentId(uuid.uuid1(0, 0))
    document = WrittenExam(
        id=id,
        date=date.fromisoformat("2000-01-01"),
        semester=Semester(SemesterKind.SS, 2021),
        languages=[Language("de")],
        public_comment=None,
        internal_comment=None,
        file_exists=False,
        num_pages=None,
        published_on=None,
        downloadable=False,
        rating=Rating.NEUTRAL,
        last_updated=datetime.now(),
        metadata=[],
        written_type=WrittenExamType.EXAM,
        solution=SolutionType.OFFICIAL,
    )
    assert repr(document) == (
        f"<WrittenExam: id={id}, date=2000-01-01, semester=SS 2021, "
        "file_exists=False, written_type=EXAM, >"
    )


def test_order():
    order = Order(
        uuid.uuid1(0, 0),
        "abc",
        OrderState.PENDING,
        datetime.now(),
        datetime.now(),
    )
    query = """
        {
            order {
                id
                tag
                state
                created
                lastUpdated
            }
        }
        """
    expected_data = {
        "id":           to_data(order.id),
        "tag":          to_data(order.tag),
        "state":        to_data(order.state),
        "created":      to_data(order.created),
        "lastUpdated":  to_data(order.last_updated),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def order(self) -> Order:
            return order

    schema = _define_schema(Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(query).data["order"]
    assert result == expected_data


@pytest.mark.parametrize(
    "tag,value,comment",
    [
        ("abc", 100, None),
        ("123", -1, "test"),
    ],
)
def test_deposit(tag, value, comment):
    deposit = Deposit(
        uuid.uuid1(0, 0),
        tag,
        datetime.now(),
        Money(Decimal(value)),
        comment,
    )
    query = """
        {
            deposit {
                id
                tag
                created
                value
                comment
            }
        }
        """
    expected_data = {
        "id":         to_data(deposit.id),
        "tag":        to_data(deposit.tag),
        "created":    to_data(deposit.created),
        "value":      Money(Decimal(value)).serialize(),
        "comment":    to_data(deposit.comment),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def deposit(self) -> Deposit:
            return deposit

    schema = _define_schema(Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(query).data["deposit"]
    assert result == expected_data


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tag",
    [("abc"), ("123"), (None)],
)
async def test_upload(tag):
    upload = DocumentUpload(
        uuid.uuid1(1, 1), tag, UploadState.PENDING,
        datetime.now(), True, False, None,
    )
    query = """
        {
            upload {
                id
                tag
                state
                created
                depositAvailable
                rewardAvailable
            }
        }
        """
    expected_data = {
        "id":               to_data(upload.id),
        "tag":              to_data(upload.tag),
        "state":            to_data(upload.state),
        "created":          to_data(upload.created),
        "depositAvailable": to_data(upload.deposit_available),
        "rewardAvailable":  to_data(False),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def upload(self) -> DocumentUpload:
            return upload

    schema = _define_schema(Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = (await schema.execute(query)).data["upload"]
    assert result == expected_data


def test_exam_request():
    request = ExamRequest(
        uuid.uuid1(2, 2), RequestState.TODO, datetime.now(), None, False
    )
    query = """
        {
            request {
                id
                state
                created
            }
        }
        """
    expected_data = {
        "id":         to_data(request.id),
        "state":      to_data(request.state),
        "created":    to_data(request.created),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def request(self) -> ExamRequest:
            return request

    schema = _define_schema(Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(query).data["request"]
    assert result == expected_data


def test_user():
    user = User(
        id=uuid.uuid4(),
        identifier="john",
        role=UserRoles.CLERK,
        display_name="XYZ",
    )
    query = """
        {
            user {
                identifier
                displayName
            }
        }
        """
    expected_data = {
        "identifier":     to_data(user.identifier),
        "displayName":  to_data(user.display_name),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def user(self) -> User:
            return user

    schema = _define_schema(Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(query).data["user"]
    assert result == expected_data


@pytest.mark.parametrize(
    "field_name,cursor_kind,use_none",
    [
        ("documentCursor", CursorKind.DOCUMENT, False),
        ("documentCursor", CursorKind.DOCUMENT, True),
        ("orderCursor", CursorKind.ORDER, False),
        ("orderCursor", CursorKind.ORDER, True),
        ("depositCursor", CursorKind.DEPOSIT, False),
        ("depositCursor", CursorKind.DEPOSIT, True),
        ("uploadCursor", CursorKind.UPLOAD, False),
        ("uploadCursor", CursorKind.UPLOAD, True),
        ("requestCursor", CursorKind.REQUEST, False),
        ("requestCursor", CursorKind.REQUEST, True),
    ],
)
def test_cursor_types(field_name, cursor_kind, use_none):
    if use_none:
        cursor = None
    else:
        cursor = Cursor(cursor_kind, datetime.now(), uuid.uuid1(0, 0))
    query = (
        "{"
        + field_name
        + """
            {
                results {
                    id
                }
                cursor
                totalAvailable
            }
        }
        """
    )
    expected_data = {
        "results": [],
        "cursor": to_data(cursor),
        "totalAvailable": 0,
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def document_cursor(self) -> DocumentCursor:
            return DocumentCursor([], cursor, 0)

        @strawberry.field
        def order_cursor(self) -> OrderCursor:
            return OrderCursor([], cursor, 0)

        @strawberry.field
        def deposit_cursor(self) -> DepositCursor:
            return DepositCursor([], cursor, 0)

        @strawberry.field
        def upload_cursor(self) -> UploadCursor:
            return UploadCursor([], cursor, 0)

        @strawberry.field
        def request_cursor(self) -> ExamRequestCursor:
            return ExamRequestCursor([], cursor, 0)

    schema = _define_schema(Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(query).data[field_name]
    assert result == expected_data
