"""Order, deposit, upload and related types."""
from __future__ import annotations

import datetime
from enum import Enum
from typing import List

import strawberry

from .document import Document
from .scalars import Money, OrderId


@strawberry.type
class Order:
    """
    An order consists of a set of documents selected by the user.

    The user enters a tag (identifier) for the order. Afterwards, an order
    is paid by the user and then printed. This is represented by the state
    of the order.
    """

    id: OrderId
    tag: str
    """The identifier that is entered by the user."""

    state: OrderState
    created: datetime.datetime
    price: Money

    def documents(self) -> List[Document]:
        raise NotImplementedError  # TODO


@strawberry.enum
class OrderState(Enum):
    PENDING = "PENDING"
    PAID = "PAID"
    PRINTED = "PRINTED"
