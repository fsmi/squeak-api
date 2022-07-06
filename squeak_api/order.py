"""Order, deposit, upload and related types."""
from __future__ import annotations

import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, List, Optional
from uuid import UUID

from strawberry.types import Info

from .database import (deposit_lecture, deposits, exam_requests,
                       order_examiner, order_lecture, orders, uploads_unified)
from .document import Document, DocumentFilter, Examiner, Lecture
from .scalars import (Cursor, DepositId, ExaminerId, LectureId, Money, OrderId,
                      RequestId, UploadId)
from .utils.db_filters import (FilterClause, FilterOperator, comparisonClause,
                               createFilter, inListClause, matchingClause)
from .utils.gql_annotations import gql_enum, gql_field, gql_input, gql_type

# necessary to break cyclic dependency
if TYPE_CHECKING:
    from .context import GQLContext


@gql_type
class Order:
    """
    An order consists of a set of documents selected by the user.

    The user enters a tag (identifier) for the order. Afterwards, an order
    is paid by the user and then printed. This is represented by the state
    of the order.
    """

    id: OrderId
    tag: Optional[str] = gql_field(
        """The identifier that is entered by the user."""
    )
    state: OrderState
    created: datetime.datetime

    @gql_field
    async def num_pages(self, info: Info[GQLContext, Any]) -> int:
        loader = info.context.num_documents_and_pages_of_order
        return (await loader.load(self.id))[1]

    @gql_field
    async def price(
        self, info: Info[GQLContext, Any], num_oral_exam_deposits: int = 0
    ) -> Money:
        """The current price for the order."""

        from . import cfg
        loader = info.context.num_documents_and_pages_of_order
        num_documents, num_pages = await loader.load(self.id)
        return cfg.pricing.price.calculate_price(
            num_documents, num_pages, num_oral_exam_deposits
        )

    @gql_field
    async def documents(self, info: Info[GQLContext, Any]) -> List[Document]:
        return await info.context.documents_of_order.load(self.id)

    @gql_field
    async def lectures(self, info: Info[GQLContext, Any]) -> List[Lecture]:
        return await info.context.lectures_of_order.load(self.id)

    @gql_field
    async def examiners(self, info: Info[GQLContext, Any]) -> List[Examiner]:
        return await info.context.examiners_of_order.load(self.id)

    def __init__(
        self,
        id: OrderId,
        tag: Optional[str],
        state: OrderState,
        created: datetime.datetime,
    ):
        assert (
            isinstance(id, UUID)
            and (not tag or isinstance(tag, str))
            and isinstance(state, OrderState)
            and isinstance(created, datetime.datetime)
        )
        self.id = id
        self.tag = tag
        self.state = state
        self.created = created

    @staticmethod
    def from_db(row: Any) -> Order:
        return Order(
            OrderId(row.order_id),
            row.user_identifier,
            OrderState.from_db_str(row.state),
            row.created,
        )


@gql_type
class OrderCursor:
    results: List[Order]
    cursor: Optional[Cursor]

    def __init__(self, results: List[Order], cursor: Optional[Cursor]):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor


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

    lectures: Optional[List[LectureId]] = gql_field(
        """Any order where one of its lectures is in this list."""
    )

    examiners: Optional[List[ExaminerId]] = gql_field(
        """Any order where one of its examiners is in this list."""
    )

    state: Optional[List[OrderState]]
    created_before: Optional[datetime.datetime]
    created_after: Optional[datetime.datetime]

    def __init__(
        self,
        tag: Optional[str] = None,
        tag_is_present: Optional[bool] = None,
        lectures: Optional[List[LectureId]] = None,
        examiners: Optional[List[ExaminerId]] = None,
        state: Optional[List[OrderState]] = None,
        created_before: Optional[datetime.datetime] = None,
        created_after: Optional[datetime.datetime] = None,
    ):
        self.tag = tag
        self.tag_is_present = tag_is_present
        self.lectures = lectures
        self.examiners = examiners
        self.state = state
        self.created_before = created_before
        self.created_after = created_after

    def transform(self: OrderFilter) -> Any:
        return createFilter(
            matchingClause(orders.c.user_identifier, self.tag),
            comparisonClause(
                # map to boolean value (sqlalchemy overloads the != operator)
                orders.c.user_identifier != None,  # noqa: E711
                self.tag_is_present,
                FilterOperator.EQUAL,
            ),
            inListClause(order_lecture.c.lecture_id, self.lectures),
            inListClause(order_examiner.c.examiner_id, self.examiners),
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
        )


@gql_enum
class OrderState(Enum):
    PENDING = "PENDING"
    PAID = "PAID"
    PRINTED = "PRINTED"

    @staticmethod
    def from_db_str(val: str) -> OrderState:
        if val == "pending":
            return OrderState.PENDING
        elif val == "paid":
            return OrderState.PAID
        elif val == "printed":
            return OrderState.PRINTED
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == OrderState.PENDING:
            return "pending"
        elif self == OrderState.PAID:
            return "paid"
        else:
            assert self == OrderState.PRINTED
            return "printed"


@gql_type
class Deposit:
    """
    A deposit entry for oral exams.
    """

    id: DepositId
    tag: str = gql_field("""The identifier that is entered by the user.""")

    created: datetime.datetime
    value: Money

    @gql_field
    async def lectures(self, info: Info[GQLContext, Any]) -> List[Lecture]:
        return await info.context.lectures_of_deposit.load(self.id)

    def __init__(
        self,
        id: DepositId,
        tag: str,
        created: datetime.datetime,
        value: Money,
    ):
        assert (
            isinstance(id, UUID)
            and isinstance(tag, str)
            and isinstance(created, datetime.datetime)
            and isinstance(value, Money)
        )
        self.id = id
        self.tag = tag
        self.created = created
        self.value = value

    @staticmethod
    def from_db(row: Any) -> Deposit:
        return Deposit(
            DepositId(row.deposit_id),
            row.user_identifier,
            row.created,
            Money.from_db(row.value),
        )


@gql_type
class DepositCursor:
    results: List[Deposit]
    cursor: Optional[Cursor]

    def __init__(self, results: List[Deposit], cursor: Optional[Cursor]):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor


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

    lectures: Optional[List[LectureId]] = gql_field(
        """Any deposit where one of its lectures is in this list."""
    )

    created_before: Optional[datetime.datetime]
    created_after: Optional[datetime.datetime]

    def __init__(
        self,
        tag: Optional[str] = None,
        lectures: Optional[List[LectureId]] = None,
        created_before: Optional[datetime.datetime] = None,
        created_after: Optional[datetime.datetime] = None,
    ):
        self.tag = tag
        self.lectures = lectures
        self.created_before = created_before
        self.created_after = created_after

    def transform(self) -> Any:
        return createFilter(
            matchingClause(deposits.c.user_identifier, self.tag),
            inListClause(deposit_lecture.c.lecture_id, self.lectures),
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


@gql_type
class DocumentUpload:
    """
    A document that is uploaded by a user (e.g. a transcript of an oral exam).
    The quality of uploads should be checked before accepting them, which is
    represented by the "state" field that allows to either accept or reject an
    upload.

    Note: It is guaranteed that the associated document of an upload always
    has a non-null file (assuming the correct permissions).
    """

    id: UploadId
    tag: Optional[str] = gql_field(
        """
        The identifier that is entered by the user,
        or null if the upload is anonymous.
        """
    )

    state: UploadState
    created: datetime.datetime

    @gql_field
    async def deposit(self, info: Info[GQLContext, Any]) -> Optional[Deposit]:
        """The associated deposit, or null if none is specified."""

        return await info.context.deposit_of_upload.load(self.id)

    # Note: Lazy loading might not be optimal for performance in this case,
    # but simplifies the code by simplifying the construction of uploads.
    @gql_field
    async def document(self, info: Info[GQLContext, Any]) -> Document:
        return await info.context.document_of_upload.load(self.id)

    def __init__(
        self,
        id: UploadId,
        tag: Optional[str],
        state: UploadState,
        created: datetime.datetime,
    ):
        assert (
            isinstance(id, UUID)
            and (not tag or isinstance(tag, str))
            and isinstance(state, UploadState)
            and isinstance(created, datetime.datetime)
        )
        self.id = id
        self.tag = tag
        self.state = state
        self.created = created

    @staticmethod
    def from_db(row: Any) -> DocumentUpload:
        return DocumentUpload(
            UploadId(row.upload_id),
            row.user_identifier,
            UploadState.from_db_str(row.state),
            row.created,
        )


@gql_type
class UploadCursor:
    results: List[DocumentUpload]
    cursor: Optional[Cursor]

    def __init__(
        self, results: List[DocumentUpload], cursor: Optional[Cursor]
    ):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor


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
        document: Optional[DocumentFilter] = None,
    ):
        self.tag = tag
        self.tag_is_present = tag_is_present
        self.state = state
        self.created_before = created_before
        self.created_after = created_after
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
            document_filter,
        )


@gql_enum
class UploadState(Enum):
    PENDING = "PENDING"
    """Document was uploaded by a student, but it is not checked yet."""

    APPROVED = "APPROVED"
    REJECTED = "REJECTED"

    @staticmethod
    def from_db_str(val: str) -> UploadState:
        if val == "pending":
            return UploadState.PENDING
        elif val == "approved":
            return UploadState.APPROVED
        elif val == "rejected":
            return UploadState.REJECTED
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == UploadState.PENDING:
            return "pending"
        elif self == UploadState.APPROVED:
            return "approved"
        else:
            assert self == UploadState.REJECTED
            return "rejected"


@gql_type
class ExamRequest:
    """
    A request for an exam (e.g. towards the examiner). The state is used to
    track the progress from the initial request until publication.

    Contains the requested document. Depending on the state of the request,
    the file of the document might be null.
    """

    id: RequestId
    state: RequestState
    created: datetime.datetime

    @gql_field
    async def document(self, info: Info[GQLContext, Any]) -> Document:
        return await info.context.document_of_request.load(self.id)

    def __init__(
        self,
        id: RequestId,
        state: RequestState,
        created: datetime.datetime,
    ):
        assert (
            isinstance(id, UUID)
            and isinstance(state, RequestState)
            and isinstance(created, datetime.datetime)
        )
        self.id = id
        self.state = state
        self.created = created

    @staticmethod
    def from_db(row: Any) -> ExamRequest:
        return ExamRequest(
            RequestId(row.request_id),
            RequestState.from_db_str(row.state),
            row.created,
        )


@gql_type
class ExamRequestCursor:
    results: List[ExamRequest]
    cursor: Optional[Cursor]

    def __init__(
        self, results: List[ExamRequest], cursor: Optional[Cursor]
    ):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor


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


@gql_enum
class RequestState(Enum):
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
    def from_db_str(val: str) -> RequestState:
        if val == "new":
            return RequestState.NEW
        elif val == "requested":
            return RequestState.REQUESTED
        elif val == "todo":
            return RequestState.TODO
        elif val == "done":
            return RequestState.DONE
        elif val == "rejected":
            return RequestState.REJECTED
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == RequestState.NEW:
            return "new"
        elif self == RequestState.REQUESTED:
            return "requested"
        elif self == RequestState.TODO:
            return "todo"
        elif self == RequestState.DONE:
            return "done"
        else:
            assert self == RequestState.REJECTED
            return "rejected"
