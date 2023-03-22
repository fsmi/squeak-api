"""Filters that can be used for restricting queries."""
from __future__ import annotations

import datetime
from typing import Any, List, Optional

from .database import (deposit_lecture, deposits, document_examiner,
                       document_lecture, documents, exam_requests, lectures,
                       order_examiner, order_lecture, orders, uploads_unified)
from .document import DocumentType, Rating, SolutionType
from .order import OrderState, RequestState, UploadState
from .scalars import DocumentId, ExaminerId, FacultyId, LectureId, Semester
from .utils.db_filters import (FilterClause, FilterOperator, comparisonClause,
                               createFilter, inListClause, matchingClause,
                               withPrecondition)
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
        rating: Optional[List[Rating]] = None,
        document_type: Optional[List[DocumentType]] = None,
        lecture_ids: Optional[List[LectureId]] = None,
        examiner_ids: Optional[List[ExaminerId]] = None,
        public: Optional[bool] = None,
        downloadable: Optional[bool] = None,
        written_solution_type: Optional[List[SolutionType]] = None,
        upload_state: Optional[List[UploadState]] = None,
        request_state: Optional[List[RequestState]] = None,
    ):
        self.id = id
        self.faculty = faculty
        self.exam_before = exam_before
        self.exam_after = exam_after
        self.semester_before = semester_before
        self.semester_after = semester_after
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

    def transform(self) -> Any:
        is_written = documents.c.document_type.in_(["written", "written_mock"])
        # map to boolean value (sqlalchemy overloads the != operator)
        has_upload = uploads_unified.c.upload_id != None  # noqa: E711
        has_request = exam_requests.c.request_id != None  # noqa: E711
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
                documents.c.rating,
                self.rating,
                Rating.to_db_str,
            ),
            inListClause(
                documents.c.document_type,
                self.document_type,
                DocumentType.to_db_str,
            ),
            inListClause(document_lecture.c.lecture_id, self.lecture_ids),
            inListClause(document_examiner.c.examiner_id, self.examiner_ids),
            comparisonClause(
                documents.c.public,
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
                    documents.c.data["solution"],
                    self.written_solution_type,
                    SolutionType.to_db_str,
                ),
            ),
            withPrecondition(
                has_upload,
                inListClause(
                    uploads_unified.c.state,
                    self.upload_state,
                    UploadState.to_db_str,
                ),
            ),
            withPrecondition(
                has_request,
                inListClause(
                    exam_requests.c.state,
                    self.request_state,
                    RequestState.to_db_str,
                ),
            ),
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
        return createFilter(
            matchingClause(orders.c.user_identifier, self.tag),
            comparisonClause(
                # map to boolean value (sqlalchemy overloads the != operator)
                orders.c.user_identifier != None,  # noqa: E711
                self.tag_is_present,
                FilterOperator.EQUAL,
            ),
            inListClause(order_lecture.c.lecture_id, self.lecture_ids),
            inListClause(order_examiner.c.examiner_id, self.examiner_ids),
            inListClause(orders.c.state, self.state, OrderState.to_db_str),
            comparisonClause(
                orders.c.created,
                self.created_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparisonClause(
                orders.c.created,
                self.created_after,
                FilterOperator.GREATER_EQUAL,
            ),
            comparisonClause(
                orders.c.last_updated,
                self.updated_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparisonClause(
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
        return createFilter(
            matchingClause(deposits.c.user_identifier, self.tag),
            inListClause(deposit_lecture.c.lecture_id, self.lecture_ids),
            comparisonClause(
                deposits.c.created,
                self.created_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparisonClause(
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
    ):
        self.tag = tag
        self.tag_is_present = tag_is_present
        self.state = state
        self.created_before = created_before
        self.created_after = created_after
        self.deposit_available = deposit_available
        self.reward_available = reward_available
        self.document = document

    def transform(self) -> Any:
        document_filter = None
        if self.document is not None:
            document_filter = FilterClause(self.document.transform())
        return createFilter(
            matchingClause(uploads_unified.c.user_identifier, self.tag),
            comparisonClause(
                # map to boolean value (sqlalchemy overloads the != operator)
                uploads_unified.c.user_identifier != None,  # noqa: E711
                self.tag_is_present,
                FilterOperator.EQUAL,
            ),
            inListClause(
                uploads_unified.c.state,
                self.state,
                UploadState.to_db_str,
            ),
            comparisonClause(
                uploads_unified.c.created,
                self.created_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparisonClause(
                uploads_unified.c.created,
                self.created_after,
                FilterOperator.GREATER_EQUAL,
            ),
            comparisonClause(
                uploads_unified.c.deposit_available,
                self.deposit_available,
                FilterOperator.EQUAL,
            ),
            comparisonClause(
                uploads_unified.c.reward_available,
                self.reward_available,
                FilterOperator.EQUAL,
            ),
            document_filter,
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

    def __init__(
        self,
        state: Optional[List[RequestState]] = None,
        created_before: Optional[datetime.datetime] = None,
        created_after: Optional[datetime.datetime] = None,
        document: Optional[DocumentFilter] = None,
    ):
        self.state = state
        self.created_before = created_before
        self.created_after = created_after
        self.document = document

    def transform(self) -> Any:
        document_filter = None
        if self.document is not None:
            document_filter = FilterClause(self.document.transform())
        return createFilter(
            inListClause(
                exam_requests.c.state,
                self.state,
                RequestState.to_db_str,
            ),
            comparisonClause(
                exam_requests.c.created,
                self.created_before,
                FilterOperator.LESS_EQUAL,
            ),
            comparisonClause(
                exam_requests.c.created,
                self.created_after,
                FilterOperator.GREATER_EQUAL,
            ),
            document_filter,
        )
