"""
Document and related types.
"""
from __future__ import annotations

import datetime
from abc import abstractmethod
from enum import Enum
from typing import TYPE_CHECKING, Any, List, Optional
from uuid import UUID

from strawberry.types import Info

from .database import document_examiner, document_lecture, documents, lectures
from .permission import Permission
from .scalars import (Cursor, DocumentId, ExaminerId, FacultyId, LectureId,
                      Semester, Url)
from .utils.db_filters import (FilterOperator, comparisonClause, createFilter,
                               inListClause, withPrecondition)
from .utils.gql_annotations import (gql_enum, gql_field, gql_input,
                                    gql_interface, gql_type)

# necessary to break cyclic dependency
if TYPE_CHECKING:
    from .context import GQLContext


@gql_interface
class Document:
    """
    Documents are the central data type of Squeak.

    A documents usually corresponds to an exam. An exam has an associated date,
    semester, faculty, examiner(s) and lecture (in some cases, an exam can
    even belong to multiple lectures). Apart from that, each document has
    additional associated data (see the respective field documentation).

    Note that as an interface Document is not instantiated itself,
    but only its subclasses.
    """
    # Implementation:
    # The non-scalar fields "faculty", "lectures" and "examiners" should only
    # be loaded if requested and are thus not contained in the class. Instead,
    # we can load them lazily using the id of the document.

    id: DocumentId

    @gql_field
    @abstractmethod
    def common_type(self) -> DocumentType:
        pass

    @gql_field
    async def faculty(self, info: Info[GQLContext, Any]) -> Faculty:
        return await info.context.faculty_of_document.load(self.id)

    @gql_field
    async def lectures(self, info: Info[GQLContext, Any]) -> List[Lecture]:
        return await info.context.lectures_of_document.load(self.id)

    @gql_field
    async def examiners(self, info: Info[GQLContext, Any]) -> List[Examiner]:
        return await info.context.examiners_of_document.load(self.id)

    date: datetime.date
    semester: Semester
    public_comment: Optional[str]

    @gql_field(perm=Permission.ACCESS_INTERNAL_DOCUMENT_DATA)
    def internal_comment(self) -> Optional[str]:
        return self._internal_comment

    @gql_field
    def file(self, info: Info[GQLContext, Any]) -> Optional[Url]:
        """
        Associated PDF file (might not exist yet).

        The file is also None if the document is not downloadable and
        the user doesn't have special permission to download it.
        """
        perm = Permission.ACCESS_INTERNAL_DOCUMENT_DATA
        if self._file_exists and (
            self.downloadable or info.context.user.has_permission(perm)
        ):
            # TODO: return actual link when implemented
            return Url("<placeholder for link>")
        else:
            return None

    num_pages: Optional[int] = gql_field(
        """Number of pages of associated file."""
    )

    published_on: Optional[datetime.date]

    @gql_field
    def public(self) -> bool:
        """
        If not public, the object is only accessible by
        users with the necessary permissions.
        """
        return not (self.published_on is None)

    downloadable: bool = gql_field(
        """Whether the file is publicly downloadable without permissions."""
    )

    rating: Rating = gql_field("""Rating for student-created documents.""")

    last_updated: datetime.datetime

    def __init__(
        self,
        id: DocumentId,
        date: datetime.date,
        semester: Semester,
        public_comment: Optional[str],
        internal_comment: Optional[str],
        file_exists: bool,
        num_pages: Optional[int],
        published_on: Optional[datetime.date],
        downloadable: bool,
        rating: Rating,
        last_updated: datetime.datetime,
    ):
        assert (
            isinstance(id, UUID)
            and isinstance(date, datetime.date)
            and isinstance(semester, Semester)
            and (not public_comment or isinstance(public_comment, str))
            and (not internal_comment or isinstance(internal_comment, str))
            and isinstance(file_exists, bool)
            and (not num_pages or isinstance(num_pages, int))
            and (not published_on or isinstance(published_on, datetime.date))
            and isinstance(downloadable, bool)
            and isinstance(rating, Rating)
            and isinstance(last_updated, datetime.datetime)
        )
        self.id = id
        self.date = date
        self.semester = semester
        self.public_comment = public_comment
        self._internal_comment = internal_comment
        self._file_exists = file_exists
        self.num_pages = num_pages
        self.published_on = published_on
        self.downloadable = downloadable
        self.rating = rating
        self.last_updated = last_updated

    def __eq__(self, other: Any) -> bool:
        if type(other) is type(self):
            return bool(self.id == other.id)
        return False


@gql_type
class DocumentCursor:
    results: List[Document]
    cursor: Optional[Cursor]

    def __init__(self, results: List[Document], cursor: Optional[Cursor]):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor


@gql_input
class DocumentFilter:
    """
    Defines a filter for documents.
    Exactly one of the fields must be present.

    Note that time/date ranges are inclusive.
    """

    id: Optional[DocumentId]
    faculty: Optional[FacultyId]
    exam_before: Optional[datetime.date]
    exam_after: Optional[datetime.date]
    semester_before: Optional[Semester]
    semester_after: Optional[Semester]
    published_before: Optional[datetime.date]
    published_after: Optional[datetime.date]
    document_type: Optional[List[DocumentType]]

    lectures: Optional[List[LectureId]]
    """Any document where one of its lectures is in this list."""

    examiners: Optional[List[ExaminerId]]
    """Any document where one of its examiners is in this list."""

    public: Optional[bool]
    """Whether the document is publicly visible."""

    downloadable: Optional[bool]
    """Whether the file is publicly downloadable without permissions."""

    # type-specific options
    written_exam_state: Optional[List[WrittenExamState]]
    """Applied to WrittenExams only."""

    written_solution_type: Optional[List[SolutionType]]
    """Applied to WrittenExams only."""

    oral_exam_state: Optional[List[OralExamState]]
    """Applied to OralExams only."""

    def __init__(
        self,
        id: Optional[DocumentId] = None,
        faculty: Optional[FacultyId] = None,
        exam_before: Optional[datetime.date] = None,
        exam_after: Optional[datetime.date] = None,
        semester_before: Optional[Semester] = None,
        semester_after: Optional[Semester] = None,
        published_before: Optional[datetime.date] = None,
        published_after: Optional[datetime.date] = None,
        document_type: Optional[List[DocumentType]] = None,
        lectures: Optional[List[LectureId]] = None,
        examiners: Optional[List[ExaminerId]] = None,
        public: Optional[bool] = None,
        downloadable: Optional[bool] = None,
        written_exam_state: Optional[List[WrittenExamState]] = None,
        written_solution_type: Optional[List[SolutionType]] = None,
        oral_exam_state: Optional[List[OralExamState]] = None,
    ):
        self.id = id
        self.faculty = faculty
        self.exam_before = exam_before
        self.exam_after = exam_after
        self.semester_before = semester_before
        self.semester_after = semester_after
        self.published_before = published_before
        self.published_after = published_after
        self.document_type = document_type
        self.lectures = lectures
        self.examiners = examiners
        self.public = public
        self.downloadable = downloadable
        self.written_exam_state = written_exam_state
        self.written_solution_type = written_solution_type
        self.oral_exam_state = oral_exam_state

    def transform(self) -> Any:
        is_written = documents.c.document_type.in_(["written", "written_mock"])
        is_oral = documents.c.document_type.in_(["oral", "oral_reexam"])
        return createFilter(
            comparisonClause(
                documents.c.document_id,
                self.id,
                FilterOperator.EQUAL,
            ),
            comparisonClause(
                lectures.c.faculty_id,
                self.faculty,
                FilterOperator.EQUAL,
            ),
            comparisonClause(
                documents.c.exam_date,
                self.exam_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparisonClause(
                documents.c.exam_date,
                self.exam_after,
                FilterOperator.GREATER_EQUAL,
            ),
            comparisonClause(
                documents.c.semester,
                self.semester_before,
                FilterOperator.LESS_EQUAL,
                Semester.to_db_str,
            ),
            comparisonClause(
                documents.c.semester,
                self.semester_after,
                FilterOperator.GREATER_EQUAL,
                Semester.to_db_str,
            ),
            comparisonClause(
                documents.c.published_on,
                self.published_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparisonClause(
                documents.c.published_on,
                self.published_after,
                FilterOperator.GREATER_EQUAL,
            ),
            inListClause(
                documents.c.document_type,
                self.document_type,
                DocumentType.to_db_str,
            ),
            inListClause(document_lecture.c.lecture_id, self.lectures),
            inListClause(document_examiner.c.examiner_id, self.examiners),
            comparisonClause(
                # map to boolean value (sqlalchemy overloads the != operator)
                documents.c.published_on != None,  # noqa: E711
                self.public,
                FilterOperator.EQUAL,
            ),
            comparisonClause(
                documents.c.downloadable,
                self.downloadable,
                FilterOperator.EQUAL,
            ),
            withPrecondition(
                is_written,
                inListClause(
                    documents.c.data["written_state"],
                    self.written_exam_state,
                    WrittenExamState.to_db_str,
                ),
            ),
            withPrecondition(
                is_written,
                inListClause(
                    documents.c.data["solution"],
                    self.written_solution_type,
                    SolutionType.to_db_str,
                ),
            ),
            withPrecondition(
                is_oral,
                inListClause(
                    documents.c.data["oral_state"],
                    self.oral_exam_state,
                    OralExamState.to_db_str,
                ),
            ),
        )


@gql_enum
class DocumentType(Enum):
    """Union of possible values of WrittenExamType and OralExamType."""

    WRITTEN_EXAM = "WRITTEN_EXAM"
    WRITTEN_MOCK = "WRITTEN_MOCK"
    ORAL_EXAM = "ORAL_EXAM"
    ORAL_REEXAM = "ORAL_REEXAM"

    @staticmethod
    def from_written_type(type: WrittenExamType) -> DocumentType:
        if type == WrittenExamType.EXAM:
            return DocumentType.WRITTEN_EXAM
        else:
            assert type == WrittenExamType.MOCK
            return DocumentType.WRITTEN_MOCK

    @staticmethod
    def from_oral_type(type: OralExamType) -> DocumentType:
        if type == OralExamType.EXAM:
            return DocumentType.ORAL_EXAM
        else:
            assert type == OralExamType.REEXAM
            return DocumentType.ORAL_REEXAM

    def to_db_str(self) -> str:
        if self == DocumentType.WRITTEN_EXAM:
            return "written"
        elif self == DocumentType.WRITTEN_MOCK:
            return "written_mock"
        elif self == DocumentType.ORAL_EXAM:
            return "oral"
        else:
            assert self == DocumentType.ORAL_REEXAM
            return "oral_reexam"


@gql_type
class Faculty:
    id: FacultyId
    display_name: str

    def __init__(
        self,
        id: FacultyId,
        display_name: str,
    ):
        assert isinstance(id, UUID) and isinstance(display_name, str)
        self.id = id
        self.display_name = display_name


@gql_type
class Lecture:
    """
    Lecture to which an exam belongs.

    A lecture can have multiple aliases (to simplify searching for it)
    and a comment that is shown publicly for this lecture.
    """

    id: LectureId
    display_name: str
    comment: Optional[str]

    @gql_field
    async def aliases(self, info: Info[GQLContext, Any]) -> List[str]:
        return await info.context.aliases_of_lecture.load(self.id)

    @gql_field
    async def faculty(self, info: Info[GQLContext, Any]) -> Faculty:
        return await info.context.faculty_of_lecture.load(self.id)

    def __init__(
        self,
        id: LectureId,
        display_name: str,
        comment: Optional[str],
    ):
        assert (
            isinstance(id, UUID)
            and isinstance(display_name, str)
            and (not comment or isinstance(comment, str))
        )
        self.id = id
        self.display_name = display_name
        self.comment = comment

    def __repr__(self) -> str:
        return f"<Lecture: id={self.id}, display_name={self.display_name}>"


@gql_type
class Examiner:
    id: ExaminerId
    display_name: str

    def __init__(
        self,
        id: ExaminerId,
        display_name: str,
    ):
        assert isinstance(id, UUID) and isinstance(display_name, str)
        self.id = id
        self.display_name = display_name


@gql_enum
class Rating(Enum):
    """
    A rating of a student-created document
    (e.g. for a transcript of an oral exam).
    """

    NEUTRAL = "NEUTRAL"

    EXCELLENT = "EXCELLENT"
    """Transcripts for oral exams that are very good."""

    NEEDS_IMPROVEMENT = "NEEDS_IMPROVEMENT"
    """Unofficial solutions for written exams that could be improved."""

    @staticmethod
    def from_db_str(val: str) -> Rating:
        if val == "neutral":
            return Rating.NEUTRAL
        elif val == "excellent":
            return Rating.EXCELLENT
        elif val == "needs_improvement":
            return Rating.NEEDS_IMPROVEMENT
        else:
            raise ValueError(f"Invalid value: {val}")


# WRITTEN EXAMS

@gql_type
class WrittenExam(Document):
    """
    An exam that is written by the students.

    As old exams are requested from the lecturers, we use the state
    to track the progress from request to publication. Further, there
    is not always an official solution of the exam available, which is
    represented by the "solution" field.
    """

    written_type: WrittenExamType
    solution: SolutionType
    state: WrittenExamState

    @gql_field
    def common_type(self) -> DocumentType:
        return DocumentType.from_written_type(self.written_type)

    def __init__(
        self,
        id: DocumentId,
        date: datetime.date,
        semester: Semester,
        public_comment: Optional[str],
        internal_comment: Optional[str],
        file_exists: bool,
        num_pages: Optional[int],
        published_on: Optional[datetime.date],
        downloadable: bool,
        rating: Rating,
        last_updated: datetime.datetime,
        written_type: WrittenExamType,
        solution: SolutionType,
        state: WrittenExamState,
    ):
        super().__init__(
            id,
            date,
            semester,
            public_comment,
            internal_comment,
            file_exists,
            num_pages,
            published_on,
            downloadable,
            rating,
            last_updated,
        )
        assert (
            isinstance(written_type, WrittenExamType)
            and isinstance(solution, SolutionType)
            and isinstance(state, WrittenExamState)
        )
        self.written_type = written_type
        self.solution = solution
        self.state = state

    def __repr__(self) -> str:
        return (
            "<WrittenExam: "
            f"id={self.id}, "
            f"date={self.date}, "
            f"semester={self.semester}, "
            f"file_exists={self._file_exists}, "
            f"written_type={self.written_type.name}, "
            f"state={self.state.name}, "
            ">"
        )

    # __eq__ is not inherited directly because of the strawberry.type
    # annotation (which creates a dataclass)
    def __eq__(self, other: Any) -> bool:
        return super().__eq__(other)


@gql_type
class WrittenExamCursor:
    results: List[WrittenExam]
    cursor: Optional[Cursor]


@gql_enum
class WrittenExamType(Enum):
    EXAM = "EXAM"
    MOCK = "MOCK"

    @staticmethod
    def from_db_str(val: str) -> WrittenExamType:
        if val == "written":
            return WrittenExamType.EXAM
        elif val == "written_mock":
            return WrittenExamType.MOCK
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == WrittenExamType.EXAM:
            return "written"
        else:
            assert self == WrittenExamType.MOCK
            return "written_mock"


@gql_enum
class SolutionType(Enum):
    OFFICIAL = "OFFICIAL"
    UNOFFICIAL = "UNOFFICIAL"
    NONE = "NONE"

    @staticmethod
    def from_db_str(val: str) -> SolutionType:
        if val == "official":
            return SolutionType.OFFICIAL
        elif val == "unofficial":
            return SolutionType.UNOFFICIAL
        elif val == "none":
            return SolutionType.NONE
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == SolutionType.OFFICIAL:
            return "official"
        elif self == SolutionType.UNOFFICIAL:
            return "unofficial"
        else:
            assert self == SolutionType.NONE
            return "none"


@gql_enum
class WrittenExamState(Enum):
    """States from requesting to publicing a written exam."""

    NEW = "NEW"
    """Exam will or has taken place."""

    REQUESTED = "REQUESTED"
    """Document was requested from the examiner."""

    TODO = "TODO"
    """
    The exam was received, but it is not layouted yet.
    The original might still be public anyway.
    """

    DONE = "DONE"
    """Exam is layouted and publicly available."""

    REJECTED = "REJECTED"
    """The examiner doesn't want to provide the exam."""

    @staticmethod
    def from_db_str(val: str) -> WrittenExamState:
        if val == "new":
            return WrittenExamState.NEW
        elif val == "requested":
            return WrittenExamState.REQUESTED
        elif val == "todo":
            return WrittenExamState.TODO
        elif val == "done":
            return WrittenExamState.DONE
        elif val == "rejected":
            return WrittenExamState.REJECTED
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == WrittenExamState.NEW:
            return "new"
        elif self == WrittenExamState.REQUESTED:
            return "requested"
        elif self == WrittenExamState.TODO:
            return "todo"
        elif self == WrittenExamState.DONE:
            return "done"
        else:
            assert self == WrittenExamState.REJECTED
            return "rejected"


# ORAL EXAMS

@gql_type
class OralExam(Document):
    """
    An oral exam.

    Transcripts of oral exams are written by students and thus the quality
    needs to be checked before accepting the transcript, which is represented
    by the "state" field.
    """

    @gql_field
    def common_type(self) -> DocumentType:
        return DocumentType.from_oral_type(self.oral_type)

    oral_type: OralExamType
    state: OralExamState

    def __init__(
        self,
        id: DocumentId,
        date: datetime.date,
        semester: Semester,
        public_comment: Optional[str],
        internal_comment: Optional[str],
        file_exists: bool,
        num_pages: Optional[int],
        published_on: Optional[datetime.date],
        downloadable: bool,
        rating: Rating,
        last_updated: datetime.datetime,
        oral_type: OralExamType,
        state: OralExamState,
    ):
        super().__init__(
            id,
            date,
            semester,
            public_comment,
            internal_comment,
            file_exists,
            num_pages,
            published_on,
            downloadable,
            rating,
            last_updated,
        )
        assert isinstance(oral_type, OralExamType) and isinstance(
            state, OralExamState
        )
        self.oral_type = oral_type
        self.state = state

    def __repr__(self) -> str:
        return (
            "<OralExam: "
            f"id={self.id}, "
            f"date={self.date}, "
            f"semester={self.semester}, "
            f"file_exists={self._file_exists}, "
            f"oral_type={self.oral_type.name}, "
            f"state={self.state.name}, "
            ">"
        )

    # __eq__ is not inherited directly because of the strawberry.type
    # annotation (which creates a dataclass)
    def __eq__(self, other: Any) -> bool:
        return super().__eq__(other)


@gql_type
class OralExamCursor:
    results: List[OralExam]
    cursor: Optional[Cursor]


@gql_enum
class OralExamType(Enum):
    EXAM = "EXAM"
    REEXAM = "REEXAM"

    @staticmethod
    def from_db_str(val: str) -> OralExamType:
        if val == "oral":
            return OralExamType.EXAM
        elif val == "oral_reexam":
            return OralExamType.REEXAM
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == OralExamType.EXAM:
            return "oral"
        else:
            assert self == OralExamType.REEXAM
            return "oral_reexam"


@gql_enum
class OralExamState(Enum):
    PENDING = "PENDING"
    """Document was uploaded by a student, but it is not checked yet."""

    APPROVED = "APPROVED"
    REJECTED = "REJECTED"

    @staticmethod
    def from_db_str(val: str) -> OralExamState:
        if val == "pending":
            return OralExamState.PENDING
        elif val == "approved":
            return OralExamState.APPROVED
        elif val == "rejected":
            return OralExamState.REJECTED
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == OralExamState.PENDING:
            return "pending"
        elif self == OralExamState.APPROVED:
            return "approved"
        else:
            assert self == OralExamState.REJECTED
            return "rejected"
