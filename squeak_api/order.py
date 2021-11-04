"""Order, deposit, upload and related types."""
from __future__ import annotations

import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, List, Optional

from strawberry.types import Info

from .document import Document, Lecture
from .scalars import (Cursor, DepositId, DepositIdType, Money, OrderId,
                      OrderIdType, UploadId)
from .utils.gql_annotations import gql_doc, gql_enum, gql_field, gql_type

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
    tag: Optional[str] = gql_doc(
        """The identifier that is entered by the user."""
    )
    state: OrderState
    created: datetime.datetime

    @gql_field
    async def num_pages(self, info: Info[GQLContext, Any]) -> int:
        return (
            await info.context.num_documents_and_pages_of_order.load(self.id)
        )[1]

    @gql_field
    async def documents(self, info: Info[GQLContext, Any]) -> List[Document]:
        return await info.context.documents_of_order.load(self.id)

    def __init__(
        self,
        id: OrderIdType,
        tag: Optional[str],
        state: OrderState,
        created: datetime.datetime,
    ):
        self.id = id
        self.tag = tag
        self.state = state
        self.created = created


@gql_type
class OrderCursor:
    results: List[Order]
    cursor: Optional[Cursor]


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


@gql_type
class Deposit:
    """
    A deposit entry for oral exams.
    """

    id: DepositId
    tag: str = gql_doc("""The identifier that is entered by the user.""")

    created: datetime.datetime
    value: Money

    @gql_field
    async def lectures(self, info: Info[GQLContext, Any]) -> List[Lecture]:
        return await info.context.lectures_of_deposit.load(self.id)

    def __init__(
        self,
        id: DepositIdType,
        tag: str,
        created: datetime.datetime,
        value: Money,
    ):
        self.id = id
        self.tag = tag
        self.created = created
        self.value = value


@gql_type
class DepositCursor:
    results: List[Deposit]
    cursor: Optional[Cursor]


@gql_type
class Upload:
    """
    A document that is uploaded by a user (e.g. a transcript of an oral exam).
    """

    id: UploadId
    tag: Optional[str] = gql_doc(
        """The identifier that is entered by the user."""
    )

    timestamp: datetime.datetime
    document: Document
    # Note: We could also load the associated document lazily.
    # However, clients probably almost always need the information
    # in the document, so this would not really be beneficial.


@gql_type
class UploadCursor:
    results: List[Upload]
    cursor: Optional[Cursor]
