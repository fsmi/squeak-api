from __future__ import annotations

import datetime
from typing import TYPE_CHECKING, Any, List, Optional

from strawberry.types import Info

from squeak_api import database, models
from .scalars import DocumentId, Cursor, OrderHistoryId
from .utils.gql_annotations import gql_field, gql_type
from sqlalchemy import select

# necessary to break cyclic dependency
if TYPE_CHECKING:
    from .context import GQLContext
else:
    GQLContext = Any

@gql_type
class OrderHistory:
    """
    An order history entry consists of all relevant information identifying a document as a customer.
    The document_id is optional as it can be deleted in the future, the history order however stays permanent.
    """

    id: OrderHistoryId
    pages: int
    bought_on: datetime.datetime
    tag: str
    semester: str
    document_id: Optional[DocumentId]

    def __init__(
        self,
        id: OrderHistoryId,
        pages: int,
        bought_on: datetime.datetime,
        tag: str,
        semester: str,
        document_id: Optional[DocumentId] = None,
    ):
        self.id = id
        self.pages = pages
        self.bought_on = bought_on
        self.tag = tag
        self.semester = semester
        self.document_id = document_id

    @gql_field
    async def lectures(self, info: Info[GQLContext, Any]) -> List[str]:
        with database.connect() as connection:
            print(info.context.actor.user.identifier)
            stmt = (
                select(models.CustomerOrderHistoryLectures.lecture_name)
                .where(models.CustomerOrderHistoryLectures.order_history_id == self.id)
            )
            return connection.execute(stmt).scalars().all()
    
    @gql_field
    async def examiners(self, info: Info[GQLContext, Any]) -> List[str]:
        with database.connect() as connection:
            stmt = (
                select(models.CustomerOrderHistoryExaminers.examiner_name)
                .where(models.CustomerOrderHistoryExaminers.order_history_id == self.id)
            )
            return connection.execute(stmt).scalars().all()
        
    @staticmethod
    def from_db(row: Any) -> OrderHistory:
        return OrderHistory(
            id=row.order_history_id,
            pages=row.pages,
            bought_on=row.bought_on,
            tag=row.tag,
            semester=row.semester,
            document_id=row.document_id
        )

        
@gql_type
class OrderHistoryCursor:
    results: List[OrderHistory]
    cursor: Optional[Cursor]
    total_available: int = gql_field(
        """Number of available results (starting with the first result)."""
    )

    def __init__(
        self,
        results: List[OrderHistory],
        cursor: Optional[Cursor],
        total_available: int,
    ):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor
        self.total_available = total_available
