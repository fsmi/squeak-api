"""Filters that can be used for restricting queries."""
from __future__ import annotations

import datetime
import json
from typing import Any, Callable, List, Optional

from sqlalchemy import (and_, cast, func, not_, or_,  # type: ignore[import]
                        select)

from squeak_api import models
from squeak_api.metadata_typing import MetaPrimitiveType
from squeak_api.permission import Permission
from squeak_api.utils.mask_errors import ExplicitError

from . import cfg
from .accounting import TransactionType
from .database import (billing_points, deposit_lecture, deposits,
                       document_examiner, document_lecture, documents,
                       exam_requests, lectures, order_examiner, order_lecture,
                       orders, transactions, uploads_unified, users)
from .document import DocumentType, Rating, SolutionType
from .metadata import MetadataInputPair, MetadataTypeError
from .order import OrderState, RequestState, TaskType, UploadState
from .scalars import (AccountingPositionId, BillingPointId, DocumentId,
                      ExaminerId, FacultyId, Language, LectureId, Money,
                      Semester)
from .utils.db_filters import (FilterClause, FilterOperator, comparison_clause,
                               create_filter, from_optional, in_list_clause,
                               matching_clause, possibly_negated,
                               with_precondition, contains_any_clause)
from .utils.gql_annotations import gql_field, gql_input


@gql_input
class DocumentFilter:
    """
    Defines a filter for documents. The fields have OR semantic, i.e. all
    elements that satisfy any of the specified fields are returned.
    At least one field must be present.

    Note that time/date ranges are inclusive.
    """

    id: Optional[DocumentId]
    faculty: Optional[FacultyId]
    exam_before: Optional[datetime.date]
    exam_after: Optional[datetime.date]
    semester_before: Optional[Semester]
    semester_after: Optional[Semester]
    languages: Optional[List[Language]]
    published_before: Optional[datetime.date]
    published_after: Optional[datetime.date]
    rating: Optional[List[Rating]]
    document_type: Optional[List[DocumentType]]

    lecture_ids: Optional[List[LectureId]] = gql_field(
        """Any document where one of its lectures is in this list."""
    )

    examiner_ids: Optional[List[ExaminerId]] = gql_field(
        """Any document where one of its examiners is in this list."""
    )

    public: Optional[bool] = gql_field(
        """Whether the document is publicly visible."""
    )

    downloadable: Optional[bool] = gql_field(
        """Whether the file is publicly downloadable without permissions."""
    )

    written_solution_type: Optional[List[SolutionType]] = gql_field(
        """Applied to WrittenExams only."""
    )

    upload_state: Optional[List[UploadState]] = gql_field(
        """Only applied to documents with an associated upload."""
    )

    request_state: Optional[List[RequestState]] = gql_field(
        """Only applied to documents with an associated exam request."""
    )

    metadata_has_key: Optional[str] = gql_field(
        """Any document where this metadata key is present.""",
        perm=Permission.ACCESS_DOCUMENT_METADATA
    )

    metadata_misses_key: Optional[str] = gql_field(
        """Any document where this metadata key is not present.""",
        perm=Permission.ACCESS_DOCUMENT_METADATA
    )

    metadata_equal: Optional[MetadataInputPair] = gql_field(
        """
        Compares the metadata for the specified key. Note that an error is
        raised if the provided value is invalid (invalid key or invalid type).

        Only applied to document types that support the specified key.
        Documents with correct type but without the key are excluded.
        """,
        perm=Permission.ACCESS_DOCUMENT_METADATA
    )

    metadata_less_equal: Optional[MetadataInputPair] = gql_field(
        """
        Only applicable to metadata of type: String, Int, Float or Date
        (see metadataEqual)
        """,
        perm=Permission.ACCESS_DOCUMENT_METADATA
    )

    metadata_greater_equal: Optional[MetadataInputPair] = gql_field(
        """
        Only applicable to metadata of type: String, Int, Float or Date
        (see metadataEqual)
        """,
        perm=Permission.ACCESS_DOCUMENT_METADATA
    )

    text_search: Optional[str] = gql_field(
        """
        Full text search for documents that contain the provided string. The
        search includes date, semester, public comments and all metadata.
        """,
        perm=Permission.ACCESS_DOCUMENT_METADATA
    )

    def __init__(
        self,
        id: Optional[DocumentId] = None,
        faculty: Optional[FacultyId] = None,
        exam_before: Optional[datetime.date] = None,
        exam_after: Optional[datetime.date] = None,
        semester_before: Optional[Semester] = None,
        semester_after: Optional[Semester] = None,
        languages: Optional[List[Language]] = None,
        published_before: Optional[datetime.date] = None,
        published_after: Optional[datetime.date] = None,
        rating: Optional[List[Rating]] = None,
        document_type: Optional[List[DocumentType]] = None,
        lecture_ids: Optional[List[LectureId]] = None,
        examiner_ids: Optional[List[ExaminerId]] = None,
        public: Optional[bool] = None,
        downloadable: Optional[bool] = None,
        written_solution_type: Optional[List[SolutionType]] = None,
        upload_state: Optional[List[UploadState]] = None,
        request_state: Optional[List[RequestState]] = None,
        metadata_has_key: Optional[str] = None,
        metadata_misses_key: Optional[str] = None,
        metadata_equal: Optional[MetadataInputPair] = None,
        metadata_less_equal: Optional[MetadataInputPair] = None,
        metadata_greater_equal: Optional[MetadataInputPair] = None,
        text_search: Optional[str] = None,
    ):
        self.id = id
        self.faculty = faculty
        self.exam_before = exam_before
        self.exam_after = exam_after
        self.semester_before = semester_before
        self.semester_after = semester_after
        self.languages = languages
        self.published_before = published_before
        self.published_after = published_after
        self.rating = rating
        self.document_type = document_type
        self.lecture_ids = lecture_ids
        self.examiner_ids = examiner_ids
        self.public = public
        self.downloadable = downloadable
        self.written_solution_type = written_solution_type
        self.upload_state = upload_state
        self.request_state = request_state
        self.metadata_has_key = metadata_has_key
        self.metadata_misses_key = metadata_misses_key
        self.metadata_equal = metadata_equal
        self.metadata_less_equal = metadata_less_equal
        self.metadata_greater_equal = metadata_greater_equal
        self.text_search = text_search

    def applies_to_metadata(self) -> bool:
        return (
            self.metadata_has_key is not None
            or self.metadata_misses_key is not None
            or self.metadata_equal is not None
            or self.metadata_less_equal is not None
            or self.metadata_greater_equal is not None
            or self.text_search is not None
        )

    def _metadata_clause(
        self, input: Optional[MetadataInputPair], operator: FilterOperator
    ) -> Optional[FilterClause]:
        if input is not None:
            # get the document types which support this metadata key
            applicable_types = {
                d_type: defs for d_type, defs
                in cfg.documents.metadata_defs.items() if input.key in defs
            }
            if len(applicable_types) == 0:
                raise ExplicitError(f"Invalid metadata key: {input.key}")

            # get type and value
            meta_defs = next(iter(applicable_types.values()))
            meta_type = meta_defs[input.key].type
            try:
                value = meta_type.parse_input(input.value)
            except MetadataTypeError:
                raise ExplicitError(
                    f"Metadata type error: key={input.key}, expected type="
                    f"{meta_type.gql_format()}"
                )

            convert: Callable[[str], Any] = lambda x: x  # noqa: E731
            if operator != FilterOperator.EQUAL:
                # check whether the meta type supports comparison
                if (
                    not isinstance(meta_type, MetaPrimitiveType)
                    or not meta_type.supports_comparison
                ):
                    raise ExplicitError(
                        "Metadata does not support comparison: "
                        f"key={input.key}, type={meta_type.gql_format()}"
                    )
                p_type: MetaPrimitiveType = meta_type  # make mypy happy
                if p_type.sql_conversion is not None:
                    # we need a type conversion in the query such that the
                    # comparison is correct (instead of comparing the string)
                    convert = lambda x: cast(  # noqa: E731
                        x, p_type.sql_conversion
                    )

            # construct the SQL where clause
            type_applicable = documents.c.document_type.in_(
                [key.to_db_str() for key in applicable_types]
            )
            db_key = cfg.documents.metadata_prefix + input.key
            compare = comparison_clause(
                convert(documents.c.data[db_key]),
                convert(value.to_json()),
                operator,
            )
            assert compare is not None
            return FilterClause(
                or_(
                    # don't apply the filter to document types without this key
                    not_(type_applicable),
                    and_(
                        # however, exclude documents of fitting type where the
                        # key is missing
                        documents.c.data.has_key(db_key),  # noqa: W601
                        compare.val,
                    )
                )
            )
        return None

    def transform(self) -> Any:
        prefix = cfg.documents.metadata_prefix
        has_key = None
        if self.metadata_has_key is not None:
            has_key = FilterClause(
                documents.c.data.has_key(  # noqa: W601
                    prefix + self.metadata_has_key
                )
            )
        misses_key = None
        if self.metadata_misses_key is not None:
            misses_key = FilterClause(
                not_(documents.c.data.has_key(  # noqa: W601
                    prefix + self.metadata_misses_key
                ))
            )
        if self.text_search is not None:
            # we need to json-encode the search string, since the data is
            # json-encoded
            self.text_search = json.dumps(self.text_search)[1:-1]
        is_written = documents.c.document_type.in_(["written", "written_mock"])
        # map to boolean value (sqlalchemy overloads the != operator)
        has_upload = uploads_unified.c.upload_id != None  # noqa: E711
        has_request = exam_requests.c.request_id != None  # noqa: E711

        return create_filter(
            comparison_clause(
                documents.c.document_id,
                self.id,
                FilterOperator.EQUAL,
            ),
            comparison_clause(
                lectures.c.faculty_id,
                self.faculty,
                FilterOperator.EQUAL,
            ),
            comparison_clause(
                documents.c.exam_date,
                self.exam_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                documents.c.exam_date,
                self.exam_after,
                FilterOperator.GREATER_EQUAL,
            ),
            comparison_clause(
                documents.c.semester,
                self.semester_before,
                FilterOperator.LESS_EQUAL,
                Semester.to_db_str,
            ),
            comparison_clause(
                documents.c.semester,
                self.semester_after,
                FilterOperator.GREATER_EQUAL,
                Semester.to_db_str,
            ),
            contains_any_clause(
                documents.c.languages,
                self.languages,
                str,
            ),
            comparison_clause(
                documents.c.published_on,
                self.published_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                documents.c.published_on,
                self.published_after,
                FilterOperator.GREATER_EQUAL,
            ),
            in_list_clause(
                documents.c.rating,
                self.rating,
                Rating.to_db_str,
            ),
            in_list_clause(
                documents.c.document_type,
                self.document_type,
                DocumentType.to_db_str,
            ),
            in_list_clause(document_lecture.c.lecture_id, self.lecture_ids),
            in_list_clause(document_examiner.c.examiner_id, self.examiner_ids),
            comparison_clause(
                documents.c.public,
                self.public,
                FilterOperator.EQUAL,
            ),
            comparison_clause(
                documents.c.downloadable,
                self.downloadable,
                FilterOperator.EQUAL,
            ),
            with_precondition(
                is_written,
                in_list_clause(
                    documents.c.data["solution"],
                    self.written_solution_type,
                    SolutionType.to_db_str,
                ),
            ),
            with_precondition(
                has_upload,
                in_list_clause(
                    uploads_unified.c.state,
                    self.upload_state,
                    UploadState.to_db_str,
                ),
            ),
            with_precondition(
                has_request,
                in_list_clause(
                    exam_requests.c.state,
                    self.request_state,
                    RequestState.to_db_str,
                ),
            ),
            has_key,
            misses_key,
            self._metadata_clause(self.metadata_equal, FilterOperator.EQUAL),
            self._metadata_clause(
                self.metadata_less_equal, FilterOperator.LESS_EQUAL
            ),
            self._metadata_clause(
                self.metadata_greater_equal, FilterOperator.GREATER_EQUAL
            ),
            matching_clause(documents.c.text, self.text_search),
        )


@gql_input
class OrderFilter:
    """
    Defines a filter for orders. The fields have OR semantic, i.e. all
    elements that satisfy any of the specified fields are returned.
    At least one field must be present.
    """

    tag: Optional[str] = gql_field(
        """Any order where the tag matches the given pattern."""
    )

    tag_is_present: Optional[bool] = gql_field(
        """Whether the tag is null."""
    )

    lecture_ids: Optional[List[LectureId]] = gql_field(
        """Any order where one of its lectures is in this list."""
    )

    examiner_ids: Optional[List[ExaminerId]] = gql_field(
        """Any order where one of its examiners is in this list."""
    )

    state: Optional[List[OrderState]]
    created_before: Optional[datetime.datetime]
    created_after: Optional[datetime.datetime]
    updated_before: Optional[datetime.datetime]
    updated_after: Optional[datetime.datetime]

    def __init__(
        self,
        tag: Optional[str] = None,
        tag_is_present: Optional[bool] = None,
        lecture_ids: Optional[List[LectureId]] = None,
        examiner_ids: Optional[List[ExaminerId]] = None,
        state: Optional[List[OrderState]] = None,
        created_before: Optional[datetime.datetime] = None,
        created_after: Optional[datetime.datetime] = None,
        updated_before: Optional[datetime.datetime] = None,
        updated_after: Optional[datetime.datetime] = None,
    ):
        self.tag = tag
        self.tag_is_present = tag_is_present
        self.lecture_ids = lecture_ids
        self.examiner_ids = examiner_ids
        self.state = state
        self.created_before = created_before
        self.created_after = created_after
        self.updated_before = updated_before
        self.updated_after = updated_after

    def transform(self: OrderFilter) -> Any:
        return create_filter(
            matching_clause(orders.c.user_identifier, self.tag),
            comparison_clause(
                # map to boolean value (sqlalchemy overloads the != operator)
                orders.c.user_identifier != None,  # noqa: E711
                self.tag_is_present,
                FilterOperator.EQUAL,
            ),
            in_list_clause(order_lecture.c.lecture_id, self.lecture_ids),
            in_list_clause(order_examiner.c.examiner_id, self.examiner_ids),
            in_list_clause(orders.c.state, self.state, OrderState.to_db_str),
            comparison_clause(
                orders.c.created,
                self.created_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                orders.c.created,
                self.created_after,
                FilterOperator.GREATER_EQUAL,
            ),
            comparison_clause(
                orders.c.last_updated,
                self.updated_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                orders.c.last_updated,
                self.updated_after,
                FilterOperator.GREATER_EQUAL,
            ),
        )


@gql_input
class DepositFilter:
    """
    Defines a filter for deposits. The fields have OR semantic, i.e. all
    elements that satisfy any of the specified fields are returned.
    At least one field must be present.
    """

    tag: Optional[str] = gql_field(
        """Any deposit where the tag matches the given pattern."""
    )

    lecture_ids: Optional[List[LectureId]] = gql_field(
        """Any deposit where one of its lectures is in this list."""
    )

    created_before: Optional[datetime.datetime]
    created_after: Optional[datetime.datetime]

    def __init__(
        self,
        tag: Optional[str] = None,
        lecture_ids: Optional[List[LectureId]] = None,
        created_before: Optional[datetime.datetime] = None,
        created_after: Optional[datetime.datetime] = None,
    ):
        self.tag = tag
        self.lecture_ids = lecture_ids
        self.created_before = created_before
        self.created_after = created_after

    def transform(self) -> Any:
        return create_filter(
            matching_clause(deposits.c.user_identifier, self.tag),
            in_list_clause(deposit_lecture.c.lecture_id, self.lecture_ids),
            comparison_clause(
                deposits.c.created,
                self.created_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                deposits.c.created,
                self.created_after,
                FilterOperator.GREATER_EQUAL,
            ),
        )


@gql_input
class UploadFilter:
    """
    Defines a filter for uploads. The fields have OR semantic, i.e. all
    elements that satisfy any of the specified fields are returned.
    At least one field must be present.

    It is possible to filter by document data via the according field.
    """

    tag: Optional[str] = gql_field(
        """Any upload where the tag matches the given pattern."""
    )

    tag_is_present: Optional[bool] = gql_field(
        """Whether the tag is null."""
    )

    state: Optional[List[UploadState]]
    created_before: Optional[datetime.datetime]
    created_after: Optional[datetime.datetime]
    deposit_available: Optional[bool]
    reward_available: Optional[bool]
    document: Optional[DocumentFilter] = gql_field(
        """Applies the filter to the associated document of the upload."""
    )

    assigned_user: Optional[List[Optional[str]]] = gql_field(
        """
        Any upload where the assigned user is contained in the provided list.
        Use a null entry to match unassigned uploads.
        """,
        perm=Permission.ACCESS_USER_DATA
    )

    def __init__(
        self,
        tag: Optional[str] = None,
        tag_is_present: Optional[bool] = None,
        state: Optional[List[UploadState]] = None,
        created_before: Optional[datetime.datetime] = None,
        created_after: Optional[datetime.datetime] = None,
        deposit_available: Optional[bool] = None,
        reward_available: Optional[bool] = None,
        document: Optional[DocumentFilter] = None,
        assigned_user: Optional[List[Optional[str]]] = None,
    ):
        self.tag = tag
        self.tag_is_present = tag_is_present
        self.state = state
        self.created_before = created_before
        self.created_after = created_after
        self.deposit_available = deposit_available
        self.reward_available = reward_available
        self.document = document
        self.assigned_user = assigned_user

    def transform(self) -> Any:
        document_filter = None
        if self.document is not None:
            document_filter = FilterClause(self.document.transform())
        return create_filter(
            matching_clause(uploads_unified.c.user_identifier, self.tag),
            comparison_clause(
                # map to boolean value (sqlalchemy overloads the != operator)
                uploads_unified.c.user_identifier != None,  # noqa: E711
                self.tag_is_present,
                FilterOperator.EQUAL,
            ),
            in_list_clause(
                uploads_unified.c.state,
                self.state,
                UploadState.to_db_str,
            ),
            comparison_clause(
                uploads_unified.c.created,
                self.created_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                uploads_unified.c.created,
                self.created_after,
                FilterOperator.GREATER_EQUAL,
            ),
            comparison_clause(
                uploads_unified.c.deposit_available,
                self.deposit_available,
                FilterOperator.EQUAL,
            ),
            comparison_clause(
                uploads_unified.c.reward_available,
                self.reward_available,
                FilterOperator.EQUAL,
            ),
            document_filter,
            in_list_clause(
                uploads_unified.c.assigned_user,
                self.assigned_user,
            ),
        )


@gql_input
class ExamRequestFilter:
    """
    Defines a filter for exam requests. The fields have OR semantic, i.e. all
    elements that satisfy any of the specified fields are returned.
    At least one field must be present.

    It is possible to filter by document data via the according field.
    """

    state: Optional[List[RequestState]]
    created_before: Optional[datetime.datetime]
    created_after: Optional[datetime.datetime]
    document: Optional[DocumentFilter] = gql_field(
        """
        Applies the filter to the associated document of the exam request.
        """
    )

    assigned_user: Optional[List[Optional[str]]] = gql_field(
        """
        Any upload where the assigned user is contained in the provided list.
        Use a null entry to match unassigned uploads.
        """,
        perm=Permission.ACCESS_USER_DATA
    )
    archived: Optional[bool]

    def __init__(
        self,
        state: Optional[List[RequestState]] = None,
        created_before: Optional[datetime.datetime] = None,
        created_after: Optional[datetime.datetime] = None,
        document: Optional[DocumentFilter] = None,
        assigned_user: Optional[List[Optional[str]]] = None,
        archived: Optional[bool] = None
    ):
        self.state = state
        self.created_before = created_before
        self.created_after = created_after
        self.document = document
        self.assigned_user = assigned_user
        self.archived = archived

    def transform(self) -> Any:
        document_filter = None
        if self.document is not None:
            document_filter = FilterClause(self.document.transform())
        return create_filter(
            in_list_clause(
                exam_requests.c.state,
                self.state,
                RequestState.to_db_str,
            ),
            comparison_clause(
                exam_requests.c.created,
                self.created_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                exam_requests.c.created,
                self.created_after,
                FilterOperator.GREATER_EQUAL,
            ),
            document_filter,
            in_list_clause(
                exam_requests.c.assigned_user,
                self.assigned_user,
            ),
            comparison_clause(
                exam_requests.c.archived,
                self.archived,
                FilterOperator.EQUAL
            )
        )


@gql_input
class TaskFilter:
    """
    Defines a filter for tasks. The fields have OR semantic, i.e. all
    elements that satisfy any of the specified fields are returned.
    At least one field must be present.
    """

    task_type: Optional[List[TaskType]]
    is_finished: Optional[bool]
    created_before: Optional[datetime.datetime]
    created_after: Optional[datetime.datetime]

    assigned_user: Optional[List[Optional[str]]] = gql_field(
        """
        Any task where the assigned user is contained in the provided list.
        Use a null entry to match unassigned uploads.
        """,
        perm=Permission.ACCESS_USER_DATA
    )

    def __init__(
        self,
        task_type: Optional[List[TaskType]] = None,
        is_finished: Optional[bool] = None,
        created_before: Optional[datetime.datetime] = None,
        created_after: Optional[datetime.datetime] = None,
        assigned_user: Optional[List[Optional[str]]] = None,
    ):
        self.task_type = task_type
        self.is_finished = is_finished
        self.created_before = created_before
        self.created_after = created_after
        self.assigned_user = assigned_user

    def transform_for_uploads(self) -> Any:
        return create_filter(
            from_optional(
                self.task_type,
                lambda t_types: TaskType.UPLOAD in t_types,
            ),
            possibly_negated(
                self.is_finished,
                in_list_clause(
                    uploads_unified.c.state,
                    [UploadState.APPROVED, UploadState.REJECTED],
                    UploadState.to_db_str,
                )
            ),
            comparison_clause(
                uploads_unified.c.created,
                self.created_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                uploads_unified.c.created,
                self.created_after,
                FilterOperator.GREATER_EQUAL,
            ),
            in_list_clause(
                uploads_unified.c.assigned_user,
                self.assigned_user,
            ),
        )

    def transform_for_exam_requests(self) -> Any:
        return create_filter(
            from_optional(
                self.task_type,
                lambda t_types: TaskType.EXAM_REQUEST in t_types,
            ),
            possibly_negated(
                self.is_finished,
                in_list_clause(
                    exam_requests.c.state,
                    [RequestState.DONE, RequestState.REJECTED],
                    RequestState.to_db_str,
                )
            ),
            comparison_clause(
                exam_requests.c.created,
                self.created_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                exam_requests.c.created,
                self.created_after,
                FilterOperator.GREATER_EQUAL,
            ),
            in_list_clause(
                exam_requests.c.assigned_user,
                self.assigned_user,
            ),
        )


@gql_input
class UserFilter:
    """
    Defines a filter for users. The fields have OR semantic, i.e. all
    elements that satisfy any of the specified fields are returned.
    At least one field must be present.
    """

    identifier: Optional[str] = gql_field(
        """Any user where the identifier matches the given pattern."""
    )
    display_name: Optional[str] = gql_field(
        """Any user where the display name matches the given pattern."""
    )

    has_an_assigned_task: Optional[bool]
    has_an_assigned_task_of_type: Optional[List[TaskType]] = gql_field(
        """
        Returns only users that have an assigned task which type is contained
        in the provided list.
        """
    )

    def __init__(
        self,
        identifier: Optional[str] = None,
        display_name: Optional[str] = None,
        has_an_assigned_task: Optional[bool] = None,
        has_an_assigned_task_of_type: Optional[List[TaskType]] = None,
    ):
        self.identifier = identifier
        self.display_name = display_name
        self.has_an_assigned_task = has_an_assigned_task
        self.has_an_assigned_task_of_type = has_an_assigned_task_of_type

    def transform(self) -> Any:
        type_to_clause = {
            TaskType.UPLOAD: users.c.identifier.in_(
                select(uploads_unified.c.assigned_user)
                .select_from(uploads_unified).where(
                    # nulls have really weird effects on 'IN' conditions
                    uploads_unified.c.assigned_user != None  # noqa: E711
                )
            ),
            TaskType.EXAM_REQUEST: users.c.identifier.in_(
                select(exam_requests.c.assigned_user)
                .select_from(exam_requests).where(
                    # nulls have really weird effects on 'IN' conditions
                    exam_requests.c.assigned_user != None  # noqa: E711
                )
            ),
        }
        return create_filter(
            matching_clause(users.c.identifier, self.identifier),
            matching_clause(users.c.display_name, self.display_name),
            possibly_negated(
                self.has_an_assigned_task,
                FilterClause(or_(*type_to_clause.values())),
            ),
            from_optional(
                self.has_an_assigned_task_of_type,
                lambda types: or_(False, *(type_to_clause[t] for t in types))
            )
        )


@gql_input
class TransactionFilter:
    """
    Defines a filter for transactions. The fields have OR semantic, i.e. all
    elements that satisfy any of the specified fields are returned.
    At least one field must be present.
    """

    accounting_positions: Optional[List[AccountingPositionId]] = gql_field(
        """Any transaction where the accounting position is this list."""
    )
    tag: Optional[str] = gql_field(
        """Any transaction where the tag matches the given pattern."""
    )
    username: Optional[str] = gql_field(
        """Any transaction where the username matches the given pattern."""
    )
    billing_point: Optional[BillingPointId] = gql_field(
        """Transactions belonging to this billing point."""
    )
    without_billing_point: Optional[bool] = gql_field(
        """Transactions without billing point."""
    )
    types: Optional[List[TransactionType]] = gql_field(
        """Any transaction whose type is in this list."""
    )
    taxes: Optional[List[int]] = gql_field(
        """Any transaction where the taxes are in this list."""
    )
    created_before: Optional[datetime.datetime]
    created_after: Optional[datetime.datetime]
    value_less_equal: Optional[Money]
    value_greater_equal: Optional[Money]
    is_undone: Optional[bool]
    is_storno: Optional[bool]

    def __init__(
        self,
        accounting_positions: Optional[List[AccountingPositionId]] = None,
        tag: Optional[str] = None,
        username: Optional[str] = None,
        billing_point: Optional[BillingPointId] = None,
        without_billing_point: Optional[bool] = None,
        types: Optional[List[TransactionType]] = None,
        taxes: Optional[List[int]] = None,
        created_before: Optional[datetime.datetime] = None,
        created_after: Optional[datetime.datetime] = None,
        value_less_equal: Optional[Money] = None,
        value_greater_equal: Optional[Money] = None,
        is_undone: Optional[bool] = None,
        is_storno: Optional[bool] = None,
    ):
        self.accounting_positions = accounting_positions
        self.tag = tag
        self.username = username
        self.billing_point = billing_point
        self.without_billing_point = without_billing_point
        self.types = types
        self.taxes = taxes
        self.created_before = created_before
        self.created_after = created_after
        self.value_less_equal = value_less_equal
        self.value_greater_equal = value_greater_equal
        self.is_undone = is_undone
        self.is_storno = is_storno

    def transform(self) -> Any:
        bp_clause = None
        if self.billing_point is not None:
            bp_clause = FilterClause(transactions.c.transaction_id.in_(
                select(
                    func.get_transactions_for_billing_point(self.billing_point)
                )
            ))
        without_bp_clause = None
        if self.without_billing_point is not None:
            inner_stmt = (
                select(func.coalesce(
                    func.max(billing_points.c.newest_transaction), 0
                ))
                .select_from(billing_points)
                .where(
                    billing_points.c.accounting_position_id
                    == transactions.c.accounting_position_id
                )
            ).scalar_subquery()
            without_bp_clause = FilterClause(
                transactions.c.transaction_id > inner_stmt
            )
        return create_filter(
            in_list_clause(
                transactions.c.accounting_position_id,
                self.accounting_positions,
            ),
            matching_clause(transactions.c.user_identifier, self.tag),
            matching_clause(transactions.c.username, self.username),
            bp_clause,
            without_bp_clause,
            in_list_clause(
                transactions.c.transaction_type,
                self.types,
                TransactionType.to_db_str,
            ),
            in_list_clause(transactions.c.taxes, self.taxes),
            comparison_clause(
                transactions.c.timestamp,
                self.created_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                transactions.c.timestamp,
                self.created_after,
                FilterOperator.GREATER_EQUAL,
            ),
            comparison_clause(
                transactions.c.value,
                self.value_less_equal,
                FilterOperator.LESS_EQUAL,
                Money.to_db,
            ),
            comparison_clause(
                transactions.c.value,
                self.value_greater_equal,
                FilterOperator.GREATER_EQUAL,
                Money.to_db,
            ),
            comparison_clause(
                transactions.c.undone,
                self.is_undone,
                FilterOperator.EQUAL,
            ),
            comparison_clause(
                transactions.c.storno_id != None,  # noqa: E711
                self.is_storno,
                FilterOperator.EQUAL,
            ),
        )

@gql_input
class InformationBannerFilter:
    """
    Defines a filter for information banners. The fields have OR semantic, i.e. all
    elements that satisfy any of the specified fields are returned.
    At least one field must be present.
    """

    starts_before: Optional[datetime.datetime]
    ends_before: Optional[datetime.datetime]
    starts_after: Optional[datetime.datetime]
    ends_after: Optional[datetime.datetime]

    def __init__(
        self,
        starts_before: Optional[datetime.datetime] = None,
        ends_before: Optional[datetime.datetime] = None,
        starts_after: Optional[datetime.datetime] = None,
        ends_after: Optional[datetime.datetime] = None,
    ):
        self.starts_before = starts_before
        self.ends_before = ends_before
        self.starts_after = starts_after
        self.ends_after = ends_after

    def transform(self) -> Any:
        return create_filter(
            comparison_clause(
                models.InformationBanner.start_time,
                self.starts_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                models.InformationBanner.start_time,
                self.starts_after,
                FilterOperator.GREATER_EQUAL,
            ),
            comparison_clause(
                models.InformationBanner.end_time,
                self.ends_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                models.InformationBanner.end_time,
                self.ends_after,
                FilterOperator.GREATER_EQUAL,
            ),
        )

@gql_input
class OrderHistoryFilter:
    """
    Defines a filter for order history entries. The fields have OR semantic, i.e. all
    elements that satisfy any of the specified fields are returned.
    At least one field must be present.
    """

    bought_before: Optional[datetime.datetime]
    bought_after: Optional[datetime.datetime]
    tag: Optional[str]

    def __init__(
        self,
        bought_before: Optional[datetime.datetime] = None,
        bought_after: Optional[datetime.datetime] = None,
        tag: Optional[str] = None,
    ):
        self.bought_before = bought_before
        self.bought_after = bought_after
        self.tag = tag

    def transform(self) -> Any:
        return create_filter(
            comparison_clause(
                models.UserOrderHistory.bought_on,
                self.bought_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparison_clause(
                models.UserOrderHistory.bought_on,
                self.bought_after,
                FilterOperator.GREATER_EQUAL,
            ),
            matching_clause(
                models.UserOrderHistory.tag,
                self.tag,
            ),
        )
