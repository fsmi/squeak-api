"""
Document and related types.
"""
from __future__ import annotations

import datetime
from enum import Enum
from typing import Any, List, Optional

import strawberry

from .scalars import (Cursor, DocumentId, DocumentIdType, ExaminerId,
                      FacultyId, LectureId, Semester, SemesterType, Url,
                      UrlType)


@strawberry.interface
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

    @strawberry.field
    def faculty(self) -> Faculty:
        raise NotImplementedError  # TODO

    @strawberry.field
    def lectures(self) -> List[Lecture]:
        raise NotImplementedError  # TODO

    @strawberry.field
    def examiners(self) -> List[Examiner]:
        raise NotImplementedError  # TODO

    date: datetime.date
    semester: Semester
    public_comment: Optional[str]
    # TODO: internal_comment (only with permission)

    file: Optional[Url]
    """
    Associated PDF file (might not exist yet).

    The file is also None if the document is not downloadable and
    the user doesn't have special permission to download it.
    """

    num_pages: Optional[int]
    """Number of pages of associated file."""

    published_on: Optional[datetime.date]

    @strawberry.field
    def public(self) -> bool:
        """
        If not public, the object is only accessible by
        users with the necessary permissions.
        """
        return not (self.published_on is None)

    downloadable: bool
    """Whether the file is publicly downloadable without permissions."""

    rating: Rating
    """Rating for student-created documents."""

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


@strawberry.type
class Faculty:
    id: FacultyId
    display_name: str


@strawberry.type
class Lecture:
    """
    Lecture to which an exam belongs.

    A lecture can have multiple aliases (to simplify searching for it)
    and a comment that is shown publicly for this lecture.
    """

    id: LectureId
    display_name: str
    faculty: Faculty
    aliases: List[str]
    comment: Optional[str]

    def __repr__(self) -> str:
        return (
            f"<Lecture: id={self.id}, display_name={self.display_name}>"
        )


@strawberry.type
class Examiner:
    id: ExaminerId
    display_name: str


@strawberry.enum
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


# WRITTEN EXAMS

@strawberry.type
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


@strawberry.type
class WrittenExamCursor:
    results: List[WrittenExam]
    cursor: Optional[Cursor]


@strawberry.enum
class WrittenExamType(Enum):
    EXAM = "EXAM"
    MOCK = "MOCK"


@strawberry.enum
class SolutionType(Enum):
    OFFICIAL = "OFFICIAL"
    UNOFFICIAL = "UNOFFICIAL"
    NONE = "NONE"


@strawberry.enum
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


# ORAL EXAMS

@strawberry.type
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


@strawberry.type
class OralExamCursor:
    results: List[OralExam]
    cursor: Optional[Cursor]


@strawberry.enum
class OralExamType(Enum):
    EXAM = "EXAM"
    REEXAM = "REEXAM"


@strawberry.enum
class OralExamState(Enum):
    PENDING = "PENDING"
    """Document was uploaded by a student, but it is not checked yet."""

    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
