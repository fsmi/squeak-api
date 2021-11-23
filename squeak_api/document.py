"""
Document and related types.
"""
from __future__ import annotations

import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, List, Optional

from strawberry.types import Info

from .scalars import (Cursor, DocumentId, DocumentIdType, ExaminerId,
                      ExaminerIdType, FacultyId, FacultyIdType, LectureId,
                      LectureIdType, Semester, SemesterType, Url, UrlType)
from .utils.gql_annotations import (gql_doc, gql_enum, gql_field,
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

    Implementation:
    The non-scalar fields "faculty", "lectures" and "examiners" should only be
    loaded if requested and are thus not contained in the class. Instead,
    we can load them lazily using the id of the document.
    """

    id: DocumentId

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
    # TODO: internal_comment (only with permission)

    file: Optional[Url] = gql_doc(
        """
        Associated PDF file (might not exist yet).

        The file is also None if the document is not downloadable and
        the user doesn't have special permission to download it.
        """
    )

    num_pages: Optional[int] = gql_doc(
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

    downloadable: bool = gql_doc(
        """Whether the file is publicly downloadable without permissions."""
    )

    rating: Rating = gql_doc("""Rating for student-created documents.""")

    last_updated: datetime.datetime

    def __init__(
        self,
        id: DocumentIdType,
        date: datetime.date,
        semester: SemesterType,
        public_comment: Optional[str],
        internal_comment: Optional[str],
        file: Optional[UrlType],
        num_pages: Optional[int],
        published_on: Optional[datetime.date],
        downloadable: bool,
        rating: Rating,
        last_updated: datetime.datetime,
    ):
        self.id = id
        self.date = date
        self.semester = semester
        self.public_comment = public_comment
        self.internal_comment = internal_comment
        self.file = file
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
class Faculty:
    id: FacultyId
    display_name: str

    def __init__(
        self,
        id: FacultyIdType,
        display_name: str,
    ):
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
        id: LectureIdType,
        display_name: str,
        comment: Optional[str],
    ):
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
        id: ExaminerIdType,
        display_name: str,
    ):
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

    type: WrittenExamType
    solution: SolutionType
    state: WrittenExamState

    def __init__(
        self,
        id: DocumentIdType,
        date: datetime.date,
        semester: SemesterType,
        public_comment: Optional[str],
        internal_comment: Optional[str],
        file: Optional[UrlType],
        num_pages: Optional[int],
        published_on: Optional[datetime.date],
        downloadable: bool,
        rating: Rating,
        last_updated: datetime.datetime,
        type: WrittenExamType,
        solution: SolutionType,
        state: WrittenExamState,
    ):
        super().__init__(
            id,
            date,
            semester,
            public_comment,
            internal_comment,
            file,
            num_pages,
            published_on,
            downloadable,
            rating,
            last_updated,
        )
        self.type = type
        self.solution = solution
        self.state = state

    def __repr__(self) -> str:
        return (
            "<WrittenExam: "
            f"id={self.id}, "
            f"date={self.date}, "
            f"semester={self.semester}, "
            f"file={self.file}, "
            f"type={self.type.name}, "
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


# ORAL EXAMS

@gql_type
class OralExam(Document):
    """
    An oral exam.

    Transcripts of oral exams are written by students and thus the quality
    needs to be checked before accepting the transcript, which is represented
    by the "state" field.
    """

    type: OralExamType
    state: OralExamState

    def __init__(
        self,
        id: DocumentIdType,
        date: datetime.date,
        semester: SemesterType,
        public_comment: Optional[str],
        internal_comment: Optional[str],
        file: Optional[UrlType],
        num_pages: Optional[int],
        published_on: Optional[datetime.date],
        downloadable: bool,
        rating: Rating,
        last_updated: datetime.datetime,
        type: OralExamType,
        state: OralExamState,
    ):
        super().__init__(
            id,
            date,
            semester,
            public_comment,
            internal_comment,
            file,
            num_pages,
            published_on,
            downloadable,
            rating,
            last_updated,
        )
        self.type = type
        self.state = state

    def __repr__(self) -> str:
        return (
            "<OralExam: "
            f"id={self.id}, "
            f"date={self.date}, "
            f"semester={self.semester}, "
            f"file={self.file}, "
            f"type={self.type.name}, "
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
