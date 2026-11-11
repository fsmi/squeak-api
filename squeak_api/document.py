"""
Document and related types.
"""
from __future__ import annotations

import asyncio
import datetime
from abc import abstractmethod
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from uuid import UUID

from strawberry.types import Info

from .files import ORIGINAL, PROCESSED
from .metadata import (Metadata, MetadataInputPair, MetadataPair,
                       metadata_from_db)
from .permission import Permission
from .scalars import (Cursor, DocumentId, ExaminerId, FacultyId, Language,
                      LectureId, Semester, Url)
from .utils.general import get_file_url, none_if_empty
from .utils.gql_annotations import (gql_enum, gql_enum_value, gql_field,
                                    gql_input, gql_interface, gql_type)
from .utils.ip_subnet import is_ip_in_any_subnet_or_default

# necessary to break cyclic dependency
if TYPE_CHECKING:
    from .context import GQLContext
else:
    GQLContext = Any


@gql_input
class StringUpdateInput:
    """
    Input for either replacing or deleting an optional string. If `value` is
    null, the string is deleted.
    """

    value: Optional[str]

    def __init__(self, value: Optional[str] = None):
        self.value = value

    def to_db(self) -> str:
        return self.value or ""


@gql_interface
class Document:
    """
    Documents are the central data type of Squeak.

    A documents usually corresponds to an exam. An exam has an associated date,
    semester, faculty, examiner(s) and lecture (in some cases, an exam can
    even belong to multiple lectures). Apart from that, each document has
    additional associated data (see the respective field documentation).

    Documents are associated to a file which must be a valid PDF file.
    For public documents, it is required that a file is present and that all
    examiners and lectures are validated.
    """

    id: DocumentId

    @gql_field(name="type")
    def type_gql(self) -> DocumentType:
        return self.type()

    @abstractmethod
    def type(self) -> DocumentType:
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
    language: Language
    public_comment: Optional[str]

    @gql_field(perm=Permission.ACCESS_INTERNAL_DOCUMENT_DATA)
    def internal_comment(self) -> Optional[str]:
        return self._internal_comment

    @gql_field
    def file(self, info: Info[GQLContext, Any]) -> Optional[Url]:
        """
        Link to associated PDF file (might not exist yet).

        The file is also null if the document is not downloadable and
        the user doesn't have special permissions to download it.

        Note that when accessing the link, the client must include the same
        authentication header as for GQL endpoints in order to gain access to
        non-downloadable files.
        """
        from . import cfg
        perm = Permission.ACCESS_INTERNAL_DOCUMENT_DATA
        client_ip = info.context.request.client.host
        import logging
        logger = logging.getLogger(__name__)
        logger.error(cfg.files.download_ip_whitelist)
        if self._file_exists and (
            (self.downloadable and
                is_ip_in_any_subnet_or_default(client_ip, cfg.files.download_ip_whitelist, True)
            ) or info.context.actor.has_permissions(perm)
        ):
            return get_file_url(self.id, PROCESSED)
        else:
            return None

    @gql_field(perm=Permission.ACCESS_INTERNAL_DOCUMENT_DATA)
    def original_file(self) -> Optional[Url]:
        """
        Link to the original PDF file (i.e., before processing).

        Note that when accessing the link, the client must include the same
        authentication header as for GQL endpoints.
        """
        if self._file_exists:
            return get_file_url(self.id, ORIGINAL)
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

    last_updated: datetime.datetime = gql_field(
        """
        Timestamp of last change to the associated file
        (or the creation of the document, if no file exists).
        """
    )

    @gql_field(perm=Permission.ACCESS_DOCUMENT_METADATA, name="metadata")
    def metadata_gql(self) -> List[MetadataPair]:
        """
        Metadata of the document. Corresponds to the metadata definition for
        this document type in config.documents.

        Note: It is possible that legacy documents have no metadata at all.
        """
        from . import cfg

        metadata_def = cfg.documents.metadata_definition(self.type())
        return [
            MetadataPair(key, val, metadata_def[key].type.gql_format())
            for key, val in self.metadata.items()
        ]

    @gql_field
    async def validated(self, info: Info[GQLContext, Any]) -> bool:
        """
        True if all associated lectures and examiners are validated. A
        document must be validated before it can be published.
        """

        lectures = await info.context.lectures_of_document.load(self.id)
        if not all(map(lambda lec: lec.validated, lectures)):
            return False

        examiners = await info.context.examiners_of_document.load(self.id)
        return all(map(lambda ex: ex.validated, examiners))

    def __init__(
        self,
        id: DocumentId,
        date: datetime.date,
        semester: Semester,
        language: Language,
        public_comment: Optional[str],
        internal_comment: Optional[str],
        file_exists: bool,
        num_pages: Optional[int],
        published_on: Optional[datetime.date],
        downloadable: bool,
        rating: Rating,
        last_updated: datetime.datetime,
        metadata: Dict[str, Metadata],
    ):
        assert (
            isinstance(id, UUID)
            and isinstance(date, datetime.date)
            and isinstance(semester, Semester)
            and isinstance(language, Language)
            and (not public_comment or isinstance(public_comment, str))
            and (not internal_comment or isinstance(internal_comment, str))
            and isinstance(file_exists, bool)
            and (not num_pages or isinstance(num_pages, int))
            and (not published_on or isinstance(published_on, datetime.date))
            and isinstance(downloadable, bool)
            and isinstance(rating, Rating)
            and isinstance(last_updated, datetime.datetime)
            and (not metadata or isinstance(metadata, Dict))
        )
        self.id = id
        self.date = date
        self.semester = semester
        self.language = language
        self.public_comment = public_comment
        self._internal_comment = internal_comment
        self._file_exists = file_exists
        self.num_pages = num_pages
        self.published_on = published_on
        self.downloadable = downloadable
        self.rating = rating
        self.last_updated = last_updated
        self.metadata = metadata

    def __eq__(self, other: Any) -> bool:
        if type(other) is type(self):
            return bool(self.id == other.id)
        return False

    async def load_eagerly(self, context: GQLContext) -> None:
        """
        Loads all data that is otherwise lazily resolved. This allows to return
        the document even if it was deleted from the database.
        """
        # Implementation note: This works by (ab)using the caching that is
        # included in the data loaders. We request the data now, which inserts
        # it into the cache. Thus when it is requested a second time while
        # resolving the fields of the deleted object, the data will be returned
        # from the cache and no more database accesses are needed.

        lectures, examiners = await asyncio.gather(
            context.lectures_of_document.load(self.id),
            context.examiners_of_document.load(self.id),
        )
        # with asyncio.gather the loads can be batched by the data loaders
        await asyncio.gather(
            *[lec.load_eagerly(context) for lec in lectures],
            *[ex.load_eagerly(context) for ex in examiners],
        )

    @staticmethod
    def from_db(row: Any) -> Document:
        return document_from_db_values(
            row.document_id, row.exam_date, row.semester, row.language,
            row.public_comment, row.internal_comment, row.document_type,
            row.file_exists, row.num_pages, row.published_on, row.downloadable,
            row.rating, row.last_updated, row.data
        )


def document_from_db_values(
    id: UUID,
    date: datetime.date,
    semester: str,
    language: str,
    public_comment: str,
    internal_comment: str,
    document_type: str,
    file_exists: bool,
    num_pages: int,
    published_on: Optional[datetime.datetime],
    downloadable: bool,
    rating: str,
    last_updated: datetime.datetime,
    data: Dict[str, str],
) -> Document:
    semester_val = Semester.from_db_str(semester)
    public_comment_val = none_if_empty(public_comment)
    internal_comment_val = none_if_empty(internal_comment)
    num_pages_val = None
    if num_pages > 0:
        num_pages_val = num_pages
    published_on_val = None
    if published_on:
        published_on_val = published_on.date()
    rating_val = Rating.from_db_str(rating)
    type = DocumentType.from_db_str(document_type)
    metadata = metadata_from_db(id, type, data)

    if type.is_written():
        return WrittenExam(
            DocumentId(id),
            date,
            semester_val,
            Language(language),
            public_comment_val,
            internal_comment_val,
            file_exists,
            num_pages_val,
            published_on_val,
            downloadable,
            rating_val,
            last_updated,
            metadata,
            WrittenExamType.from_db_str(document_type),
            SolutionType.from_db_str(data["solution"]),
        )
    else:
        assert type in [DocumentType.ORAL_EXAM, DocumentType.ORAL_REEXAM]
        return OralExam(
            DocumentId(id),
            date,
            semester_val,
            Language(language),
            public_comment_val,
            internal_comment_val,
            file_exists,
            num_pages_val,
            published_on_val,
            downloadable,
            rating_val,
            last_updated,
            metadata,
            OralExamType.from_db_str(document_type),
        )


@gql_type
class DocumentCursor:
    results: List[Document]
    cursor: Optional[Cursor]
    total_available: int = gql_field(
        """Number of available results (starting with the first result)."""
    )

    def __init__(
        self,
        results: List[Document],
        cursor: Optional[Cursor],
        total_available: int,
    ):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor
        self.total_available = total_available


@gql_input
class RestrictedDocumentInput:
    """
    Input for creating documents with restricted permissions.
    The writtenExamData field must be present if and only if the type is a
    written exam.
    """

    date: datetime.date
    semester: Semester
    language: Language
    type: DocumentType
    lecture_ids: List[LectureId]
    examiner_ids: List[ExaminerId]
    metadata: Optional[List[MetadataInputPair]]

    written_exam_data: Optional[WrittenExamData]

    def to_db(self) -> Dict[str, Any]:
        data = {}
        if self.written_exam_data is not None:
            data = {
                "solution": self.written_exam_data.solution_type.to_db_str()
            }
        return {
            "exam_date": self.date,
            "semester": self.semester.to_db_str(),
            "language": self.language.tag,
            "document_type": self.type.to_db_str(),
            "published_on": None,
            "data": data,
        }

    def __init__(
        self,
        date: datetime.date,
        semester: Semester,
        language: Language,
        type: DocumentType,
        lecture_ids: List[LectureId],
        examiner_ids: List[ExaminerId],
        metadata: Optional[List[MetadataInputPair]] = None,
        written_exam_data: Optional[WrittenExamData] = None,
    ) -> None:
        self.date = date
        self.semester = semester
        self.language = language
        self.type = type
        self.lecture_ids = lecture_ids
        self.examiner_ids = examiner_ids
        self.metadata = metadata
        self.written_exam_data = written_exam_data


@gql_input
class RestrictedDocumentUpdateInput:
    """
    Input for updating documents with restricted permissions.
    Values that are null are not updated. The writtenExamData field can be
    used if and only if the type of the document is a written exam.
    """

    date: Optional[datetime.date]
    semester: Optional[Semester]
    language: Optional[Language]
    type: Optional[DocumentType]
    lecture_ids: Optional[List[LectureId]]
    examiner_ids: Optional[List[ExaminerId]]
    metadata: Optional[List[MetadataInputPair]]
    delete_old_metadata: Optional[bool] = gql_field(
        """
        If true, any already existing metadata is deleted when applying the
        update. Otherwise, only specified keys are updated (default: false).
        """
    )

    written_exam_data: Optional[WrittenExamData]

    def to_db(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        if self.date is not None:
            result["exam_date"] = self.date
        if self.semester is not None:
            result["semester"] = self.semester.to_db_str()
        if self.language is not None:
            result["language"] = self.language.tag
        if self.type is not None:
            result["document_type"] = self.type.to_db_str()
        if self.written_exam_data is not None:
            result["data"] = {
                "solution": self.written_exam_data.solution_type.to_db_str()
            }
        elif self.type is not None and not self.type.is_written():
            # delete any written exam data when the type is changed
            result["data"] = {}
        return result

    def __init__(
        self,
        date: Optional[datetime.date] = None,
        semester: Optional[Semester] = None,
        language: Optional[Language] = None,
        type: Optional[DocumentType] = None,
        lecture_ids: Optional[List[LectureId]] = None,
        examiner_ids: Optional[List[ExaminerId]] = None,
        metadata: Optional[List[MetadataInputPair]] = None,
        delete_old_metadata: Optional[bool] = None,
        written_exam_data: Optional[WrittenExamData] = None,
    ) -> None:
        self.date = date
        self.semester = semester
        self.language = language
        self.type = type
        self.lecture_ids = lecture_ids
        self.examiner_ids = examiner_ids
        self.metadata = metadata
        self.delete_old_metadata = delete_old_metadata
        self.written_exam_data = written_exam_data


@gql_input
class DocumentInput:
    """
    Input for creating documents.
    The writtenExamData field must be present if and only if the type is a
    written exam.
    """

    date: datetime.date
    semester: Semester
    language: Language
    public_comment: Optional[str]
    internal_comment: Optional[str]
    type: DocumentType
    public: bool
    downloadable: bool
    rating: Rating
    lecture_ids: List[LectureId]
    examiner_ids: List[ExaminerId]
    metadata: Optional[List[MetadataInputPair]]

    written_exam_data: Optional[WrittenExamData]

    def to_db(self) -> Dict[str, Any]:
        published_on = None
        if self.public:
            published_on = datetime.datetime.now()
        data = {}
        if self.written_exam_data is not None:
            data = {
                "solution": self.written_exam_data.solution_type.to_db_str()
            }
        return {
            "exam_date": self.date,
            "semester": self.semester.to_db_str(),
            "language": self.language.tag,
            "public_comment": self.public_comment or "",
            "internal_comment": self.internal_comment or "",
            "document_type": self.type.to_db_str(),
            "published_on": published_on,
            "downloadable": self.downloadable,
            "rating": self.rating.to_db_str(),
            "data": data,
        }

    def __init__(
        self,
        date: datetime.date,
        semester: Semester,
        language: Language,
        type: DocumentType,
        public: bool,
        downloadable: bool,
        rating: Rating,
        lecture_ids: List[LectureId],
        examiner_ids: List[ExaminerId],
        public_comment: Optional[str] = None,
        internal_comment: Optional[str] = None,
        metadata: Optional[List[MetadataInputPair]] = None,
        written_exam_data: Optional[WrittenExamData] = None,
    ) -> None:
        self.date = date
        self.semester = semester
        self.language = language
        self.public_comment = public_comment
        self.internal_comment = internal_comment
        self.type = type
        self.public = public
        self.downloadable = downloadable
        self.rating = rating
        self.lecture_ids = lecture_ids
        self.examiner_ids = examiner_ids
        self.metadata = metadata
        self.written_exam_data = written_exam_data


@gql_input
class DocumentUpdateInput:
    """
    Input for updating documents.
    Values that are null are not updated. The writtenExamData field can be
    used if and only if the type of the document is a written exam.
    """

    date: Optional[datetime.date]
    semester: Optional[Semester]
    language: Optional[Language]
    public_comment: Optional[StringUpdateInput]
    internal_comment: Optional[StringUpdateInput]
    type: Optional[DocumentType]
    public: Optional[bool]
    downloadable: Optional[bool]
    rating: Optional[Rating]
    lecture_ids: Optional[List[LectureId]]
    examiner_ids: Optional[List[ExaminerId]]
    metadata: Optional[List[MetadataInputPair]]
    delete_old_metadata: Optional[bool] = gql_field(
        """
        If true, any already existing metadata is deleted when applying the
        update. Otherwise, only specified keys are updated (default: false).
        """
    )

    written_exam_data: Optional[WrittenExamData]

    def to_db(self) -> Dict[str, Any]:
        """
        Attention: Does not set a value for `published_on`, which must be
        handled separately in the endpoint.
        """

        result: Dict[str, Any] = {}
        if self.date is not None:
            result["exam_date"] = self.date
        if self.semester is not None:
            result["semester"] = self.semester.to_db_str()
        if self.language is not None:
            result["language"] = self.language.tag
        if self.public_comment is not None:
            result["public_comment"] = self.public_comment.to_db()
        if self.internal_comment is not None:
            result["internal_comment"] = self.internal_comment.to_db()
        if self.type is not None:
            result["document_type"] = self.type.to_db_str()
        if self.downloadable is not None:
            result["downloadable"] = self.downloadable
        if self.rating is not None:
            result["rating"] = self.rating.to_db_str()
        if self.written_exam_data is not None:
            result["data"] = {
                "solution": self.written_exam_data.solution_type.to_db_str()
            }
        elif self.type is not None and not self.type.is_written():
            # delete any written exam data when the type is changed
            result["data"] = {}
        return result

    def __init__(
        self,
        date: Optional[datetime.date] = None,
        semester: Optional[Semester] = None,
        language: Optional[Language] = None,
        public_comment: Optional[StringUpdateInput] = None,
        internal_comment: Optional[StringUpdateInput] = None,
        type: Optional[DocumentType] = None,
        public: Optional[bool] = None,
        downloadable: Optional[bool] = None,
        rating: Optional[Rating] = None,
        lecture_ids: Optional[List[LectureId]] = None,
        examiner_ids: Optional[List[ExaminerId]] = None,
        metadata: Optional[List[MetadataInputPair]] = None,
        delete_old_metadata: Optional[bool] = None,
        written_exam_data: Optional[WrittenExamData] = None,
    ) -> None:
        self.date = date
        self.semester = semester
        self.language = language
        self.public_comment = public_comment
        self.internal_comment = internal_comment
        self.type = type
        self.public = public
        self.downloadable = downloadable
        self.rating = rating
        self.lecture_ids = lecture_ids
        self.examiner_ids = examiner_ids
        self.metadata = metadata
        self.delete_old_metadata = delete_old_metadata
        self.written_exam_data = written_exam_data


@gql_input
class WrittenExamData:
    """
    Provides input data that is specific to written exams
    (in addition to general document data).
    """
    # Note: We use a separate type instead of including "solutionType"
    # directly in the input so that we have the possibility to add fields
    # later on.

    solution_type: SolutionType


@gql_enum
class DocumentType(Enum):
    """Union of possible values of WrittenExamType and OralExamType."""

    WRITTEN_EXAM = "WRITTEN_EXAM"
    WRITTEN_TRANSCRIPT = "WRITTEN_TRANSCRIPT"
    WRITTEN_MOCK = "WRITTEN_MOCK"
    ORAL_EXAM = "ORAL_EXAM"
    ORAL_REEXAM = "ORAL_REEXAM"

    def is_written(self) -> bool:
        return (
            self == DocumentType.WRITTEN_EXAM
            or self == DocumentType.WRITTEN_TRANSCRIPT
            or self == DocumentType.WRITTEN_MOCK
        )

    @staticmethod
    def from_written_type(type: WrittenExamType) -> DocumentType:
        if type == WrittenExamType.EXAM:
            return DocumentType.WRITTEN_EXAM
        elif type == WrittenExamType.TRANSCRIPT:
            return DocumentType.WRITTEN_TRANSCRIPT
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

    @staticmethod
    def from_db_str(val: str) -> DocumentType:
        if val == "written":
            return DocumentType.WRITTEN_EXAM
        elif val == "written_transcript":
            return DocumentType.WRITTEN_TRANSCRIPT
        elif val == "written_mock":
            return DocumentType.WRITTEN_MOCK
        elif val == "oral":
            return DocumentType.ORAL_EXAM
        elif val == "oral_reexam":
            return DocumentType.ORAL_REEXAM
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == DocumentType.WRITTEN_EXAM:
            return "written"
        elif self == DocumentType.WRITTEN_TRANSCRIPT:
            return "written_transcript"
        elif self == DocumentType.WRITTEN_MOCK:
            return "written_mock"
        elif self == DocumentType.ORAL_EXAM:
            return "oral"
        else:
            assert self == DocumentType.ORAL_REEXAM
            return "oral_reexam"


@gql_type
class Preview:
    file: Url

    def __init__(self, file: Url):
        self.file = file


@gql_type
class RewardCategory:
    """
    Specifies a category of exams (for a specific lecture)
    where rewards for uploads are available.
    """

    def __init__(
        self,
        document_type: Optional[DocumentType],
        language: Optional[Language],
    ):
        assert not document_type or isinstance(document_type, DocumentType)
        assert not language or isinstance(language, Language)
        self.document_type = document_type
        self.language = language

    def type(self) -> DocumentType:
        assert self.document_type is not None
        return self.document_type

    def __eq__(self, other: Any) -> bool:
        if type(other) is type(self):
            return bool(
                self.document_type == other.document_type
                and self.language == other.language
            )
        return False

    def __hash__(self) -> int:
        return hash((self.document_type, self.language))

    document_type: Optional[DocumentType]
    language: Optional[Language]


@gql_type
class Faculty:
    """Represents the faculty where a lecture is located."""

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

    @staticmethod
    def from_db(row: Any) -> Faculty:
        return Faculty(FacultyId(row.faculty_id), row.name)


@gql_type
class Lecture:
    """
    Lecture to which an exam belongs.

    A lecture can have multiple aliases (to simplify searching for it)
    and a comment that is shown publicly for this lecture.
    """

    id: LectureId
    display_name: str
    validated: bool
    comment: Optional[str]

    @gql_field
    async def aliases(self, info: Info[GQLContext, Any]) -> List[str]:
        return await info.context.aliases_of_lecture.load(self.id)

    @gql_field
    async def faculty(self, info: Info[GQLContext, Any]) -> Faculty:
        return await info.context.faculty_of_lecture.load(self.id)

    @gql_field
    async def available_rewards(
        self, info: Info[GQLContext, Any]
    ) -> List[RewardCategory]:
        """
        Returns all document types for which a reward is currently available
        for this lecture.
        """

        return await info.context.rewards_of_lecture.load(self.id)

    def __init__(
        self,
        id: LectureId,
        display_name: str,
        validated: bool,
        comment: Optional[str],
    ):
        assert (
            isinstance(id, UUID)
            and isinstance(display_name, str)
            and isinstance(validated, bool)
            and (not comment or isinstance(comment, str))
        )
        self.id = id
        self.display_name = display_name
        self.validated = validated
        self.comment = comment

    def __repr__(self) -> str:
        return (
            f"<Lecture: id={self.id}, display_name={self.display_name}, "
            f"validated={self.validated}>"
        )

    async def load_eagerly(self, context: GQLContext) -> None:
        """
        Loads all data that is otherwise lazily resolved. This allows to return
        the lecture even if it was deleted from the database.
        """

        await asyncio.gather(
            context.aliases_of_lecture.load(self.id),
            context.faculty_of_lecture.load(self.id),
            context.rewards_of_lecture.load(self.id),
        )

    @staticmethod
    def from_db(row: Any) -> Lecture:
        return Lecture(
            LectureId(row.lecture_id),
            row.name,
            row.validated,
            none_if_empty(row.comment),
        )


@gql_input
class LectureInput:
    name: str
    faculty_id: FacultyId
    comment: Optional[str]

    def __init__(
        self,
        name: str,
        faculty_id: FacultyId,
        comment: Optional[str] = None,
    ):
        self.name = name
        self.faculty_id = faculty_id
        self.comment = comment

    def to_db(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "faculty_id": self.faculty_id,
            "comment": self.comment or "",
        }


@gql_input
class LectureUpdateInput:
    """Values that are null are not updated."""

    name: Optional[str]
    faculty_id: Optional[FacultyId]
    comment: Optional[StringUpdateInput]

    def __init__(
        self,
        name: Optional[str] = None,
        faculty_id: Optional[FacultyId] = None,
        comment: Optional[StringUpdateInput] = None,
    ):
        self.name = name
        self.faculty_id = faculty_id
        self.comment = comment

    def to_db(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        if self.name is not None:
            result["name"] = self.name
        if self.faculty_id is not None:
            result["faculty_id"] = self.faculty_id
        if self.comment is not None:
            result["comment"] = self.comment.to_db()
        return result


@gql_type
class Examiner:
    id: ExaminerId
    name: str
    validated: bool
    prename: Optional[str]
    institute: Optional[str]

    @gql_field
    def display_name(self) -> str:
        """Combines prename, surname and institute (if available)."""

        prename = ""
        if self.prename:
            prename = f"{self.prename} "
        institute = ""
        if self.institute:
            institute = f" ({self.institute})"
        return prename + self.name + institute

    def __init__(
        self,
        id: ExaminerId,
        name: str,
        validated: bool,
        prename: Optional[str] = None,
        institute: Optional[str] = None,
    ):
        assert (
            isinstance(id, UUID)
            and isinstance(name, str)
            and isinstance(validated, bool)
            and (not prename or isinstance(prename, str))
            and (not institute or isinstance(institute, str))
        )
        self.id = id
        self.name = name
        self.validated = validated
        self.prename = prename
        self.institute = institute

    async def load_eagerly(self, context: GQLContext) -> None:
        """
        Loads all data that is otherwise lazily resolved. This allows to return
        the examiner even if it was deleted from the database.
        """
        # nothing to do here (yet)
        pass

    @staticmethod
    def from_db(row: Any) -> Examiner:
        return Examiner(
            ExaminerId(row.examiner_id),
            row.name,
            row.validated,
            none_if_empty(row.prename),
            none_if_empty(row.institute),
        )


@gql_input
class ExaminerInput:
    name: str
    prename: Optional[str]
    institute: Optional[str]

    def __init__(
        self,
        name: str,
        prename: Optional[str] = None,
        institute: Optional[str] = None,
    ):
        self.name = name
        self.prename = prename
        self.institute = institute

    def to_db(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "prename": self.prename or "",
            "institute": self.institute or "",
        }


@gql_input
class ExaminerUpdateInput:
    """Values that are null are not updated."""

    name: Optional[str]
    prename: Optional[StringUpdateInput]
    institute: Optional[StringUpdateInput]

    def __init__(
        self,
        name: Optional[str] = None,
        prename: Optional[StringUpdateInput] = None,
        institute: Optional[StringUpdateInput] = None,
    ):
        self.name = name
        self.prename = prename
        self.institute = institute

    def to_db(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        if self.name is not None:
            result["name"] = self.name
        if self.prename is not None:
            result["prename"] = self.prename.to_db()
        if self.institute is not None:
            result["institute"] = self.institute.to_db()
        return result


@gql_enum
class Rating(Enum):
    """
    A rating of a student-created document
    (e.g. for a transcript of an oral exam).
    """

    NEUTRAL = gql_enum_value("NEUTRAL", """Default rating.""")

    EXCELLENT = gql_enum_value(
        "EXCELLENT",
        """Transcripts of oral exams with particularly high quality."""
    )

    NEEDS_IMPROVEMENT = gql_enum_value(
        "NEEDS_IMPROVEMENT",
        """
        Unofficial solutions for written exams that could be improved,
        or transcripts of oral exams with low quality.
        """
    )

    def to_db_str(self) -> str:
        if self == Rating.NEUTRAL:
            return "neutral"
        elif self == Rating.EXCELLENT:
            return "excellent"
        else:
            assert self == Rating.NEEDS_IMPROVEMENT
            return "needs_improvement"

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

    There is not always an official solution of the exam available, which is
    represented by the "solution" field.
    """

    written_type: WrittenExamType
    solution: SolutionType

    def type(self) -> DocumentType:
        return DocumentType.from_written_type(self.written_type)

    def __init__(
        self,
        id: DocumentId,
        date: datetime.date,
        semester: Semester,
        language: Language,
        public_comment: Optional[str],
        internal_comment: Optional[str],
        file_exists: bool,
        num_pages: Optional[int],
        published_on: Optional[datetime.date],
        downloadable: bool,
        rating: Rating,
        last_updated: datetime.datetime,
        metadata: Dict[str, Metadata],
        written_type: WrittenExamType,
        solution: SolutionType,
    ):
        super().__init__(
            id,
            date,
            semester,
            language,
            public_comment,
            internal_comment,
            file_exists,
            num_pages,
            published_on,
            downloadable,
            rating,
            last_updated,
            metadata,
        )
        assert (
            isinstance(written_type, WrittenExamType)
            and isinstance(solution, SolutionType)
        )
        self.written_type = written_type
        self.solution = solution

    def __repr__(self) -> str:
        return (
            "<WrittenExam: "
            f"id={self.id}, "
            f"date={self.date}, "
            f"semester={self.semester}, "
            f"file_exists={self._file_exists}, "
            f"written_type={self.written_type.name}, "
            ">"
        )

    # __eq__ is not inherited directly because of the strawberry.type
    # annotation (which creates a dataclass)
    def __eq__(self, other: Any) -> bool:
        return super().__eq__(other)


@gql_enum
class WrittenExamType(Enum):
    EXAM = "EXAM"
    TRANSCRIPT = "TRANSCRIPT"
    MOCK = "MOCK"

    @staticmethod
    def from_db_str(val: str) -> WrittenExamType:
        if val == "written":
            return WrittenExamType.EXAM
        elif val == "written_transcript":
            return WrittenExamType.TRANSCRIPT
        elif val == "written_mock":
            return WrittenExamType.MOCK
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == WrittenExamType.EXAM:
            return "written"
        elif self == WrittenExamType.TRANSCRIPT:
            return "written_transcript"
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


# ORAL EXAMS

@gql_type
class OralExam(Document):
    """
    An oral exam.

    Usually, this is a transcript written from memory by a student.
    """

    def type(self) -> DocumentType:
        return DocumentType.from_oral_type(self.oral_type)

    oral_type: OralExamType

    def __init__(
        self,
        id: DocumentId,
        date: datetime.date,
        semester: Semester,
        language: Language,
        public_comment: Optional[str],
        internal_comment: Optional[str],
        file_exists: bool,
        num_pages: Optional[int],
        published_on: Optional[datetime.date],
        downloadable: bool,
        rating: Rating,
        last_updated: datetime.datetime,
        metadata: Dict[str, Metadata],
        oral_type: OralExamType,
    ):
        super().__init__(
            id,
            date,
            semester,
            language,
            public_comment,
            internal_comment,
            file_exists,
            num_pages,
            published_on,
            downloadable,
            rating,
            last_updated,
            metadata,
        )
        assert isinstance(oral_type, OralExamType)
        self.oral_type = oral_type

    def __repr__(self) -> str:
        return (
            "<OralExam: "
            f"id={self.id}, "
            f"date={self.date}, "
            f"semester={self.semester}, "
            f"file_exists={self._file_exists}, "
            f"oral_type={self.oral_type.name}, "
            ">"
        )

    # __eq__ is not inherited directly because of the strawberry.type
    # annotation (which creates a dataclass)
    def __eq__(self, other: Any) -> bool:
        return super().__eq__(other)


@gql_enum
class OralExamType(Enum):
    EXAM = "EXAM"
    REEXAM = gql_enum_value(
        "REEXAM",
        """
        An oral exam that provides a last chance for passing an exam
        that is otherwise written.
        """
    )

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
