import copy
import uuid
from datetime import date, datetime
from enum import Enum

import pytest
import strawberry

from squeak_api import (Cursor, CursorKind, Deposit, DepositCursor, DocumentId,
                        Faculty, Lecture, LectureId, Money, OralExam,
                        OralExamCursor, OralExamState, OralExamType, Order,
                        OrderCursor, OrderState, Rating, Semester,
                        SemesterKind, SolutionType, Upload, UploadCursor, Url,
                        WrittenExam, WrittenExamCursor, WrittenExamState,
                        WrittenExamType)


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
    return str(value)


def test_serialize_semester():
    assert str(Semester(SemesterKind.WS, 2020)) == "WS 2020"
    assert str(Semester(SemesterKind.SS, 2011)) == "SS 2011"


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
        == "SemesterType(SemesterKind.WS, 2020)"
    )


def test_lecture_repr():
    id = LectureId(uuid.uuid1(0, 0))
    lecture = Lecture(id, "LA", Faculty(id, "Mathe"), [], None)
    assert repr(lecture) == f"<Lecture: id={id}, display_name=LA>"


def test_serialize_money():
    assert str(Money(0)) == "0"
    assert str(Money(10)) == "10"
    assert str(Money(-1)) == "-1"


# Money is an integer type with fixed unit
def test_parse_money():
    assert Money.parse("0") == Money(0)
    assert Money.parse("10") == Money(10)
    assert Money.parse("-1") == Money(-1)
    with pytest.raises(ValueError):
        Money.parse("abc")
    with pytest.raises(ValueError):
        Money.parse("")
    with pytest.raises(ValueError):
        Money.parse("1.0")
    with pytest.raises(ValueError):
        Money.parse("1,0")


def test_compare_money():
    assert Money(10) == Money(10)
    assert Money(9) < Money(10)
    assert Money(-1) < Money(10)
    assert Money(10) <= Money(10)
    assert not (Money(0) < Money(-1))
    assert Money(0) != 0
    with pytest.raises(TypeError):
        assert Money(0) < 0


def test_hash_money():
    assert hash(Money(10))


def test_money_repr():
    assert repr(Money(10)) == "MoneyType(10)"


def test_serialize_cursor():
    id = uuid.uuid1(0, 0)
    time = datetime.now()
    assert (
        str(Cursor(CursorKind.WRITTEN_EXAM, time, id))
        == f"written_exam;{time.isoformat()};{id}"
    )
    assert (
        str(Cursor(CursorKind.ORAL_EXAM, time, id))
        == f"oral_exam;{time.isoformat()};{id}"
    )


def test_parse_cursor():
    id = uuid.uuid1(0, 0)
    time = datetime.now()
    assert Cursor.parse(f"written_exam;{time.isoformat()};{id}") == Cursor(
        CursorKind.WRITTEN_EXAM, time, id
    )
    assert Cursor.parse(f"oral_exam;{time.isoformat()};{id}") == Cursor(
        CursorKind.ORAL_EXAM, time, id
    )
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


def test_compare_cursor():
    id = uuid.uuid1(0, 0)
    id2 = uuid.uuid1(1, 1)
    time = datetime.now()
    assert Cursor(CursorKind.ORAL_EXAM, time, id) == Cursor(
        CursorKind.ORAL_EXAM, time, id
    )
    assert Cursor(CursorKind.ORAL_EXAM, time, id) != Cursor(
        CursorKind.WRITTEN_EXAM, time, id
    )
    assert Cursor(CursorKind.ORAL_EXAM, time, id) != Cursor(
        CursorKind.ORAL_EXAM, time, id2
    )
    assert Cursor(CursorKind.ORAL_EXAM, time, id) != 0


def test_hash_cursor():
    id = uuid.uuid1(0, 0)
    time = datetime.now()
    assert hash(Cursor(CursorKind.ORAL_EXAM, time, id))


def test_cursor_repr():
    id = uuid.uuid1(0, 0)
    time = datetime.now()
    assert (
        repr(Cursor(CursorKind.ORAL_EXAM, time, id))
        == f"CursorType(CursorKind.ORAL_EXAM, {time}, {id})"
    )


@pytest.mark.parametrize(
    "public_comment,internal_comment,file,num_pages,published_on",
    [
        (None, None, None, None, None),
        (
            "p_comment",
            "i_comment",
            Url("https://uni-kasulle.de/"),
            42,
            date.fromisoformat("2010-10-10"),
        ),
        ("", "", None, -1, None),
    ],
)
def test_written_exam_response(
    public_comment, internal_comment, file, num_pages, published_on
):
    id = DocumentId(uuid.uuid1(0, 0))
    doc_date = date.fromisoformat("2000-01-01")
    doc_updated = datetime.now()
    public = not (published_on is None)
    written_exam = WrittenExam(
        id=id,
        date=doc_date,
        semester=Semester(SemesterKind.SS, 2021),
        public_comment=public_comment,
        internal_comment=internal_comment,
        file=file,
        num_pages=num_pages,
        published_on=published_on,
        downloadable=False,
        rating=Rating.NEUTRAL,
        last_updated=doc_updated,
        type=WrittenExamType.EXAM,
        solution=SolutionType.OFFICIAL,
        state=WrittenExamState.DONE,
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
                type
                solution
                state
            }
        }
        """
    expected_data = {
        "id":               to_data(written_exam.id),
        "date":             to_data(written_exam.date),
        "semester":         to_data(written_exam.semester),
        "publicComment":    to_data(written_exam.public_comment),
        "file":             to_data(written_exam.file),
        "numPages":         to_data(written_exam.num_pages),
        "publishedOn":      to_data(written_exam.published_on),
        "public":           to_data(public),
        "downloadable":     to_data(written_exam.downloadable),
        "rating":           to_data(written_exam.rating),
        "lastUpdated":      to_data(written_exam.last_updated),
        "type":             to_data(written_exam.type),
        "solution":         to_data(written_exam.solution),
        "state":            to_data(written_exam.state),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def written_exam(self) -> WrittenExam:
            return written_exam

    schema = strawberry.Schema(query=Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(query).data["writtenExam"]
    assert result == expected_data


@pytest.mark.parametrize(
    "public_comment,internal_comment,file,num_pages,published_on",
    [
        (None, None, None, None, None),
        (
            "p_comment",
            "i_comment",
            Url("https://uni-kasulle.de/"),
            42,
            date.fromisoformat("2010-10-10"),
        ),
        ("", "", None, -1, None),
    ],
)
def test_oral_exam_response(
    public_comment, internal_comment, file, num_pages, published_on
):
    id = DocumentId(uuid.uuid1(0, 0))
    doc_date = date.fromisoformat("2000-01-01")
    doc_updated = datetime.now()
    public = not (published_on is None)
    oral_exam = OralExam(
        id=id,
        date=doc_date,
        semester=Semester(SemesterKind.SS, 2021),
        public_comment=public_comment,
        internal_comment=internal_comment,
        file=file,
        num_pages=num_pages,
        published_on=published_on,
        downloadable=False,
        rating=Rating.NEUTRAL,
        last_updated=doc_updated,
        type=OralExamType.EXAM,
        state=OralExamState.PENDING,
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
                type
                state
            }
        }
        """
    expected_data = {
        "id":               to_data(oral_exam.id),
        "date":             to_data(oral_exam.date),
        "semester":         to_data(oral_exam.semester),
        "publicComment":    to_data(oral_exam.public_comment),
        "file":             to_data(oral_exam.file),
        "numPages":         to_data(oral_exam.num_pages),
        "publishedOn":      to_data(oral_exam.published_on),
        "public":           to_data(public),
        "downloadable":     to_data(oral_exam.downloadable),
        "rating":           to_data(oral_exam.rating),
        "lastUpdated":      to_data(oral_exam.last_updated),
        "type":             to_data(oral_exam.type),
        "state":            to_data(oral_exam.state),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def oral_exam(self) -> OralExam:
            return oral_exam

    schema = strawberry.Schema(query=Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(query).data["oralExam"]
    assert result == expected_data


# documents with equal id are considered equal
def test_oral_exam_eq():
    id = DocumentId(uuid.uuid1(0, 0))
    document = OralExam(
        id=id,
        date=date.fromisoformat("2000-01-01"),
        semester=Semester(SemesterKind.SS, 2021),
        public_comment=None,
        internal_comment=None,
        file=None,
        num_pages=None,
        published_on=None,
        downloadable=False,
        rating=Rating.NEUTRAL,
        last_updated=datetime.now(),
        type=OralExamType.EXAM,
        state=OralExamState.PENDING,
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
        public_comment=None,
        internal_comment=None,
        file=None,
        num_pages=None,
        published_on=None,
        downloadable=False,
        rating=Rating.NEUTRAL,
        last_updated=datetime.now(),
        type=WrittenExamType.EXAM,
        solution=SolutionType.OFFICIAL,
        state=WrittenExamState.DONE,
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
        public_comment=None,
        internal_comment=None,
        file=None,
        num_pages=None,
        published_on=None,
        downloadable=False,
        rating=Rating.NEUTRAL,
        last_updated=datetime.now(),
        type=OralExamType.EXAM,
        state=OralExamState.PENDING,
    )
    assert repr(document) == (
        f"<OralExam: id={id}, date=2000-01-01, semester=SS 2021, "
        "file=None, type=EXAM, state=PENDING, >"
    )


def test_written_exam_repr():
    id = DocumentId(uuid.uuid1(0, 0))
    document = WrittenExam(
        id=id,
        date=date.fromisoformat("2000-01-01"),
        semester=Semester(SemesterKind.SS, 2021),
        public_comment=None,
        internal_comment=None,
        file=None,
        num_pages=None,
        published_on=None,
        downloadable=False,
        rating=Rating.NEUTRAL,
        last_updated=datetime.now(),
        type=WrittenExamType.EXAM,
        solution=SolutionType.OFFICIAL,
        state=WrittenExamState.DONE,
    )
    assert repr(document) == (
        f"<WrittenExam: id={id}, date=2000-01-01, semester=SS 2021, "
        "file=None, type=EXAM, state=DONE, >"
    )


@pytest.mark.parametrize(
    "tag,price",
    [
        ("abc", 100),
        ("123", -1),
    ],
)
def test_order(tag, price):
    order = Order(
        uuid.uuid1(0, 0),
        tag,
        OrderState.PENDING,
        datetime.now(),
        Money(price),
    )
    query = """
        {
            order {
                id
                tag
                state
                created
                price
            }
        }
        """
    expected_data = {
        "id":       to_data(order.id),
        "tag":      to_data(order.tag),
        "state":    to_data(order.state),
        "created":  to_data(order.created),
        "price":    to_data(order.price),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def order(self) -> Order:
            return order

    schema = strawberry.Schema(query=Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(query).data["order"]
    assert result == expected_data


@pytest.mark.parametrize(
    "tag,amount",
    [
        ("abc", 100),
        ("123", -1),
    ],
)
def test_deposit(tag, amount):
    deposit = Deposit(
        uuid.uuid1(0, 0),
        tag,
        datetime.now(),
        Money(amount),
    )
    query = """
        {
            deposit {
                id
                tag
                timestamp
                amount
            }
        }
        """
    expected_data = {
        "id":         to_data(deposit.id),
        "tag":        to_data(deposit.tag),
        "timestamp":  to_data(deposit.timestamp),
        "amount":     to_data(deposit.amount),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def deposit(self) -> Deposit:
            return deposit

    schema = strawberry.Schema(query=Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(query).data["deposit"]
    assert result == expected_data


@pytest.mark.parametrize(
    "tag",
    [("abc"), ("123"), (None)],
)
def test_upload(tag):
    id = DocumentId(uuid.uuid1(0, 0))
    document = WrittenExam(
        id=id,
        date=date.fromisoformat("2000-01-01"),
        semester=Semester(SemesterKind.SS, 2021),
        public_comment=None,
        internal_comment=None,
        file=None,
        num_pages=None,
        published_on=None,
        downloadable=False,
        rating=Rating.NEUTRAL,
        last_updated=datetime.now(),
        type=WrittenExamType.EXAM,
        solution=SolutionType.OFFICIAL,
        state=WrittenExamState.DONE,
    )
    upload = Upload(uuid.uuid1(1, 1), tag, datetime.now(), document)
    query = """
        {
            upload {
                id
                tag
                timestamp
                document {
                    id
                }
            }
        }
        """
    expected_data = {
        "id":         to_data(upload.id),
        "tag":        to_data(upload.tag),
        "timestamp":  to_data(upload.timestamp),
        "document": {"id": to_data(upload.document.id)},
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def upload(self) -> Upload:
            return upload

    schema = strawberry.Schema(query=Query, types=[WrittenExam])

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(query).data["upload"]
    assert result == expected_data


@pytest.mark.parametrize(
    "field_name,cursor_kind,use_none",
    [
        ("writtenExamCursor", CursorKind.WRITTEN_EXAM, False),
        ("writtenExamCursor", CursorKind.WRITTEN_EXAM, True),
        ("oralExamCursor", CursorKind.ORAL_EXAM, False),
        ("oralExamCursor", CursorKind.ORAL_EXAM, True),
        ("orderCursor", CursorKind.ORDER, False),
        ("orderCursor", CursorKind.ORDER, True),
        ("depositCursor", CursorKind.DEPOSIT, False),
        ("depositCursor", CursorKind.DEPOSIT, True),
        ("uploadCursor", CursorKind.UPLOAD, False),
        ("uploadCursor", CursorKind.UPLOAD, True),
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
            }
        }
        """
    )
    expected_data = {
        "results": [],
        "cursor": to_data(cursor),
    }

    @strawberry.type
    class Query:
        @strawberry.field
        def written_exam_cursor(self) -> WrittenExamCursor:
            return WrittenExamCursor([], cursor)

        @strawberry.field
        def oral_exam_cursor(self) -> OralExamCursor:
            return OralExamCursor([], cursor)

        @strawberry.field
        def order_cursor(self) -> OrderCursor:
            return OrderCursor([], cursor)

        @strawberry.field
        def deposit_cursor(self) -> DepositCursor:
            return DepositCursor([], cursor)

        @strawberry.field
        def upload_cursor(self) -> UploadCursor:
            return UploadCursor([], cursor)

    schema = strawberry.Schema(query=Query)

    # compare only the inner dict, so pytest can show a useful diff
    result = schema.execute_sync(query).data[field_name]
    assert result == expected_data
