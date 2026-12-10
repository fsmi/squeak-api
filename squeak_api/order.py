"""Order, deposit, upload and related types."""
from __future__ import annotations

import asyncio
import datetime
from abc import abstractmethod
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from uuid import UUID

from strawberry.types import Info

from .auth import UserData
from .config import Prices
from .document import Document, Examiner, Lecture, StringUpdateInput
from .permission import Permission
from .scalars import (Cursor, DepositId, LectureId, Money, OrderId, RequestId,
                      UploadId, CustomerId)
from .utils.general import none_if_empty
from .utils.gql_annotations import (gql_enum, gql_enum_value, gql_field,
                                    gql_input, gql_interface, gql_type)

# necessary to break cyclic dependency
if TYPE_CHECKING:
    from .context import GQLContext
else:
    GQLContext = Any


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
    last_updated: datetime.datetime = gql_field(
        """Timestamp of last change of the selected documents or the state."""
    )
    
    @gql_field
    async def customer_id(self, info: Info[GQLContext, Any]) -> Optional[CustomerId]:
        loader = info.context.order_customer
        return (await loader.load(self.id))

    @gql_field
    async def num_pages(self, info: Info[GQLContext, Any]) -> int:
        loader = info.context.num_documents_and_pages_of_order
        return (await loader.load(self.id))[1]

    @gql_field
    async def price(
        self,
        info: Info[GQLContext, Any],
        num_oral_exam_deposits: int = 0,
        donation: Money = Money(Decimal(0))
    ) -> Prices:
        """The current price for the order."""

        from . import cfg
        loader = info.context.num_documents_and_pages_of_order
        num_documents, num_pages = await loader.load(self.id)
        return cfg.pricing.price.calculate_price(
            num_documents, num_pages, num_oral_exam_deposits, donation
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
        last_updated: datetime.datetime,
    ):
        assert (
            isinstance(id, UUID)
            and (not tag or isinstance(tag, str))
            and isinstance(state, OrderState)
            and isinstance(created, datetime.datetime)
            and isinstance(last_updated, datetime.datetime)
        )
        self.id = id
        self.tag = tag
        self.state = state
        self.created = created
        self.last_updated = last_updated

    async def load_eagerly(self, context: GQLContext) -> None:
        """
        Loads all data that is otherwise lazily resolved. This allows to return
        the order even if it was deleted from the database.
        """
        documents, _, _ = await asyncio.gather(
            context.documents_of_order.load(self.id),
            context.lectures_of_order.load(self.id),
            context.examiners_of_order.load(self.id),
        )
        # With asyncio.gather the loads can be batched by the data loaders.
        # Note that the documents already contain the lectures and examiners.
        await asyncio.gather(*[d.load_eagerly(context) for d in documents])

    @staticmethod
    def from_db(row: Any) -> Order:
        return Order(
            OrderId(row.order_id),
            row.user_identifier,
            OrderState.from_db_str(row.state),
            row.created,
            row.last_updated,
        )


@gql_type
class OrderCursor:
    results: List[Order]
    cursor: Optional[Cursor]
    total_available: int = gql_field(
        """Number of available results (starting with the first result)."""
    )

    def __init__(
        self,
        results: List[Order],
        cursor: Optional[Cursor],
        total_available: int,
    ):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor
        self.total_available = total_available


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
    comment: Optional[str]

    @gql_field
    async def lectures(self, info: Info[GQLContext, Any]) -> List[Lecture]:
        return await info.context.lectures_of_deposit.load(self.id)

    def __init__(
        self,
        id: DepositId,
        tag: str,
        created: datetime.datetime,
        value: Money,
        comment: Optional[str]
    ):
        assert (
            isinstance(id, UUID)
            and isinstance(tag, str)
            and isinstance(created, datetime.datetime)
            and isinstance(value, Money)
            and (not comment or isinstance(comment, str))
        )
        self.id = id
        self.tag = tag
        self.created = created
        self.value = value
        self.comment = comment

    @staticmethod
    def from_db(row: Any) -> Deposit:
        return Deposit(
            DepositId(row.deposit_id),
            row.user_identifier,
            row.created,
            Money.from_db(row.value),
            none_if_empty(row.comment),
        )


@gql_type
class DepositCursor:
    results: List[Deposit]
    cursor: Optional[Cursor]
    total_available: int = gql_field(
        """Number of available results (starting with the first result)."""
    )

    def __init__(
        self,
        results: List[Deposit],
        cursor: Optional[Cursor],
        total_available: int
    ):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor
        self.total_available = total_available


@gql_input
class DepositInput:
    tag: str
    lecture_ids: List[LectureId]
    comment: Optional[str]

    def __init__(
        self,
        tag: str,
        lecture_ids: List[LectureId],
        comment: Optional[str] = None,
    ):
        self.tag = tag
        self.lecture_ids = lecture_ids
        self.comment = comment

    def to_db(self) -> Dict[str, Any]:
        return {
            "user_identifier": self.tag,
            "comment": self.comment or "",
        }


@gql_input
class DepositUpdateInput:
    tag: Optional[str]
    lecture_ids: Optional[List[LectureId]]
    comment: Optional[StringUpdateInput]

    def __init__(
        self,
        tag: Optional[str] = None,
        lecture_ids: Optional[List[LectureId]] = None,
        comment: Optional[StringUpdateInput] = None,
    ):
        self.tag = tag
        self.lecture_ids = lecture_ids
        self.comment = comment

    def to_db(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        if self.tag is not None:
            result["user_identifier"] = self.tag
        if self.comment is not None:
            result["comment"] = self.comment.to_db()
        return result


@gql_input
class ReturnDepositInput:
    deposit_id: DepositId
    upload_id: Optional[UploadId]

    def __init__(
        self,
        deposit_id: DepositId,
        upload_id: Optional[UploadId],
    ):
        self.deposit_id = deposit_id
        self.upload_id = upload_id


@gql_enum
class TaskType(Enum):
    """Possible types of tasks."""

    UPLOAD = "UPLOAD"
    EXAM_REQUEST = "EXAM_REQUEST"


@gql_interface
class Task:
    created: datetime.datetime

    @gql_field(perm=Permission.ACCESS_USER_DATA)
    async def assigned_user(
        self, info: Info[GQLContext, Any]
    ) -> Optional[UserData]:
        """The user this task is assigned to (if any)."""
        if self.assigned_username is None:
            return None

        return await info.context.user_data.load(self.assigned_username)

    @gql_field
    @abstractmethod
    def is_finished(self) -> bool:
        """Whether the task is in a finished state."""
        pass

    @gql_field
    @abstractmethod
    def task_type(self) -> TaskType:
        pass

    def __init__(
        self,
        id: UUID,
        created: datetime.datetime,
        assigned_username: Optional[str],
    ):
        self.id = id
        self.created = created
        self.assigned_username = assigned_username


@gql_type
class TaskCursor:
    results: List[Task]
    cursor: Optional[Cursor]
    total_available: int = gql_field(
        """Number of available results (starting with the first result)."""
    )

    def __init__(
        self,
        results: List[Task],
        cursor: Optional[Cursor],
        total_available: int,
    ):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor
        self.total_available = total_available


@gql_type
class DocumentUpload(Task):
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

    deposit_available: bool = gql_field(
        """True if a deposit might be returned for this upload."""
    )

    @gql_field
    def reward_available(self) -> bool:
        """True if a reward may be paid out for this upload."""
        return self._reward_available

    @gql_field
    def reward_value(self) -> Money:
        from . import cfg
        return cfg.rewards.reward_policy.reward_value(self.id)

    @gql_field
    async def deposit(self, info: Info[GQLContext, Any]) -> Optional[Deposit]:
        """
        The associated deposit, or null if none is specified.

        This is intended to be set by the creator of the upload, and thus can
        be expected to be the correct deposit for this upload.
        """

        return await info.context.deposit_of_upload.load(self.id)

    # Note: Lazy loading might not be optimal for performance in this case,
    # but simplifies the code by simplifying the construction of uploads.
    @gql_field
    async def document(self, info: Info[GQLContext, Any]) -> Document:
        return await info.context.document_of_upload.load(self.id)

    @gql_field
    def is_finished(self) -> bool:
        """APPROVED and REJECTED are considered finished."""

        return self.state != UploadState.PENDING

    @gql_field
    def task_type(self) -> TaskType:
        return TaskType.UPLOAD

    def __init__(
        self,
        id: UploadId,
        tag: Optional[str],
        state: UploadState,
        created: datetime.datetime,
        deposit_available: bool,
        reward_available: bool,
        assigned_username: Optional[str],
    ):
        assert (
            isinstance(id, UUID)
            and (not tag or isinstance(tag, str))
            and isinstance(state, UploadState)
            and isinstance(created, datetime.datetime)
            and isinstance(deposit_available, bool)
            and isinstance(reward_available, bool)
        )
        super().__init__(id, created, assigned_username)
        self.id = id
        self.tag = tag
        self.state = state
        self.deposit_available = deposit_available
        self._reward_available = reward_available

    async def load_eagerly(self, context: GQLContext) -> Document:
        """
        Loads all data that is otherwise lazily resolved. This allows to return
        the upload even if it was deleted from the database.
        Returns the contained document.
        """
        document, _ = await asyncio.gather(
            context.document_of_upload.load(self.id),
            context.deposit_of_upload.load(self.id),
        )
        await document.load_eagerly(context)
        return document

    @staticmethod
    def from_db(row: Any) -> DocumentUpload:
        return DocumentUpload(
            UploadId(row.upload_id),
            row.user_identifier,
            UploadState.from_db_str(row.state),
            row.created,
            row.deposit_available,
            row.reward_available,
            row.assigned_user,
        )


@gql_type
class UploadCursor:
    results: List[DocumentUpload]
    cursor: Optional[Cursor]
    total_available: int = gql_field(
        """Number of available results (starting with the first result)."""
    )

    def __init__(
        self,
        results: List[DocumentUpload],
        cursor: Optional[Cursor],
        total_available: int,
    ):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor
        self.total_available = total_available


@gql_input
class UploadStateInput:
    """
    Input for updating data related to the state of an upload.
    Values that are null are not updated.
    """

    state: Optional[UploadState]
    deposit_available: Optional[bool]
    reward_available: Optional[bool]

    def to_db(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {}
        if self.state is not None:
            data["state"] = self.state.to_db_str()
        if self.deposit_available is not None:
            data["deposit_available"] = self.deposit_available
        if self.reward_available is not None:
            data["reward_available"] = self.reward_available
        return data

    def __init__(
        self,
        state: Optional[UploadState] = None,
        deposit_available: Optional[bool] = None,
        reward_available: Optional[bool] = None,
    ) -> None:
        self.state = state
        self.deposit_available = deposit_available
        self.reward_available = reward_available


@gql_enum
class UploadState(Enum):
    """
    Used to purport whether deposit and/or reward can be paid out. Note that
    this is orthogonal to whether an upload is published, i.e. an upload might
    not be published even if approved.
    """

    PENDING = gql_enum_value(
        "PENDING",
        """Document was uploaded by a student, but it is not checked yet."""
    )

    APPROVED = gql_enum_value(
        "APPROVED",
        """Upload was checked and the deposit (or reward) can be returned."""
    )

    REJECTED = gql_enum_value(
        "REJECTED",
        """Upload was checked and the deposit should _not_ be returned."""
    )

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
class ExamRequest(Task):
    """
    A request for an exam (e.g. towards the examiner). The state is used to
    track the progress from the initial request until publication.

    Contains the requested document. Depending on the state of the request,
    the file of the document might be null.
    """

    id: RequestId
    state: RequestState
    archived: bool

    @gql_field
    async def document(self, info: Info[GQLContext, Any]) -> Document:
        return await info.context.document_of_request.load(self.id)

    @gql_field
    def is_finished(self) -> bool:
        """DONE and REJECTED are considered finished."""

        return self.state in [RequestState.DONE, RequestState.REJECTED]

    @gql_field
    def task_type(self) -> TaskType:
        return TaskType.EXAM_REQUEST

    def __init__(
        self,
        id: RequestId,
        state: RequestState,
        created: datetime.datetime,
        assigned_username: Optional[str],
        archived: bool,
    ):
        assert (
            isinstance(id, UUID)
            and isinstance(state, RequestState)
            and isinstance(created, datetime.datetime)
            and isinstance(archived, bool)
        )
        super().__init__(id, created, assigned_username)
        self.id = id
        self.state = state
        self.archived = archived

    @staticmethod
    def from_db(row: Any) -> ExamRequest:
        return ExamRequest(
            RequestId(row.request_id),
            RequestState.from_db_str(row.state),
            row.created,
            row.assigned_user,
            row.archived,
        )


@gql_type
class ExamRequestCursor:
    results: List[ExamRequest]
    cursor: Optional[Cursor]
    total_available: int = gql_field(
        """Number of available results (starting with the first result)."""
    )

    def __init__(
        self,
        results: List[ExamRequest],
        cursor: Optional[Cursor],
        total_available: int,
    ):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor
        self.total_available = total_available


@gql_enum
class RequestState(Enum):
    """States from requesting to publishing a written exam."""

    NEW = gql_enum_value("NEW", """Exam will or has taken place.""")

    REQUESTED = gql_enum_value(
        "REQUESTED",
        """Document was requested from the examiner."""
    )

    TODO = gql_enum_value(
        "TODO",
        """
        The exam was received, but it is not layouted yet.
        The original might still be public anyway.
        """
    )

    DONE = gql_enum_value(
        "DONE",
        """Exam is layouted and publicly available."""
    )

    REJECTED = gql_enum_value(
        "REJECTED",
        """The examiner doesn't want to provide the exam."""
    )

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
