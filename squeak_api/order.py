"""Order, deposit, upload and related types."""
from __future__ import annotations

import datetime
from enum import Enum
from typing import List, Optional

from .document import Document, Lecture
from .scalars import Cursor, DepositId, Money, OrderId, UploadId
from .utils.gql_annotations import gql_doc, gql_enum, gql_type


@gql_type
class Order:
    """
    An order consists of a set of documents selected by the user.

    The user enters a tag (identifier) for the order. Afterwards, an order
    is paid by the user and then printed. This is represented by the state
    of the order.
    """

    id: OrderId
    tag: str = gql_doc(
        """The identifier that is entered by the user."""
    )

    state: OrderState
    created: datetime.datetime
    price: Money

    def documents(self) -> List[Document]:
        raise NotImplementedError  # TODO


@gql_type
class OrderCursor:
    results: List[Order]
    cursor: Optional[Cursor]


@gql_enum
class OrderState(Enum):
    PENDING = "PENDING"
    PAID = "PAID"
    PRINTED = "PRINTED"


@gql_type
class Deposit:
    """
    A deposit entry for oral exams.
    """

    id: DepositId
    tag: str = gql_doc(
        """The identifier that is entered by the user."""
    )

    timestamp: datetime.datetime
    amount: Money

    def lectures(self) -> List[Lecture]:
        raise NotImplementedError  # TODO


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
