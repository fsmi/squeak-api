from typing import List, Optional

import strawberry
from sqlalchemy import and_, desc, or_, select  # type: ignore[import]

from . import ExaminerId, LectureId, cfg, database
from .database import (deposit_lecture, deposits, examiners, lectures, orders,
                       uploads_unified)
from .document import Examiner, Lecture
from .order import (Deposit, DepositCursor, DepositFilter, Order, OrderState,
                    Upload)
from .scalars import (Cursor, CursorKind, CursorType, DepositId, OrderId,
                      UploadId)
from .utils.db_filters import conjunction
from .utils.gql_annotations import gql_field, gql_type


@gql_type
class Config:
    @gql_field
    def site_name(self) -> str:
        return cfg.general.site_name


@gql_type
class Query:
    @gql_field
    def config(self) -> Config:
        return Config()

    @gql_field
    def lectures(self) -> List[Lecture]:
        """Returns a list of all available lectures."""

        with database.connect() as connection:
            stmt = select(
                lectures.c.lecture_id, lectures.c.name, lectures.c.comment
            ).select_from(lectures)
            result = connection.execute(stmt)
            return [
                Lecture(LectureId(id), name, comment)
                for id, name, comment in result
            ]

    @gql_field
    def examiners(self) -> List[Examiner]:
        """Returns a list of all available examiners."""

        with database.connect() as connection:
            stmt = select(
                examiners.c.examiner_id, examiners.c.name
            ).select_from(examiners)
            result = connection.execute(stmt)
            return [Examiner(ExaminerId(id), name) for id, name in result]

    @gql_field
    def orders_by_id(self, ids: List[OrderId]) -> List[Optional[Order]]:
        """
        Returns the orders with the specified ids. If no order
        with that id exists, the corresponding entry in the list is null.
        """

        with database.connect() as connection:
            stmt = (
                select(
                    orders.c.order_id,
                    orders.c.user_identifier,
                    orders.c.state,
                    orders.c.created,
                )
                .select_from(orders)
                .where(orders.c.order_id.in_(ids))
            )
            result = connection.execute(stmt)

            mapping = {}
            for row in result:
                mapping[row.order_id] = Order(
                    OrderId(row.order_id),
                    row.user_identifier,
                    OrderState.from_db_str(row.state),
                    row.created,
                )

        return [mapping.get(id) for id in ids]

    @gql_field
    def deposits_by_id(self, ids: List[DepositId]) -> List[Optional[Deposit]]:
        """
        Returns the deposits with the specified ids. If no deposit
        with that id exists, the corresponding entry in the list is null.
        """

        with database.connect() as connection:
            stmt = (
                select(
                    deposits.c.deposit_id,
                    deposits.c.user_identifier,
                    deposits.c.created,
                    deposits.c.value,
                )
                .select_from(deposits)
                .where(deposits.c.deposit_id.in_(ids))
            )
            result = connection.execute(stmt)

            mapping = {}
            for row in result:
                mapping[row.deposit_id] = Deposit(
                    DepositId(row.deposit_id),
                    row.user_identifier,
                    row.created,
                    row.value,
                )

        return [mapping.get(id) for id in ids]

    @gql_field
    def deposits(
        self,
        cursor: Optional[Cursor],
        filters: List[DepositFilter],
        count: int = 100,
    ) -> DepositCursor:
        """
        Returns all deposits that satisfy every specified filter in the given
        list. The returned deposits are sorted by time of creation
        (newest first).

        The endpoint is paginated, i.e. it returns at most 100 results at once.
        If there are more values available, the result contains a cursor object
        that can be used to query subsequent values. The client can
        additionally provide a number to further limit the number of returned
        results.
        """
        # never return more than 100, but add lookahead of 1 for pagination
        limit = min(count, 100) + 1
        clauses = [f.transform() for f in filters]

        if cursor is not None:
            if cursor.kind != CursorKind.DEPOSIT:
                raise ValueError(
                    f"cursor '{cursor}' invalid: expected deposit cursor"
                )
            comesAfterCursor = or_(
                deposits.c.created < cursor.timestamp,
                and_(
                    deposits.c.created == cursor.timestamp,
                    deposits.c.deposit_id >= cursor.id,
                ),
            )
            clauses.append(comesAfterCursor)
        condition = conjunction(clauses)

        with database.connect() as connection:
            stmt = (
                select(
                    deposits.c.deposit_id,
                    deposits.c.user_identifier,
                    deposits.c.created,
                    deposits.c.value,
                )
                # columns for DISTINCT ON must correspond to ORDER BY
                .distinct(deposits.c.created, deposits.c.deposit_id)
                .select_from(
                    deposits.join(
                        deposit_lecture,
                        deposits.c.deposit_id == deposit_lecture.c.deposit_id,
                    )
                )
                .where(condition)
                .order_by(desc(deposits.c.created), deposits.c.deposit_id)
                .limit(limit)
            )
            cursor = None
            result = [
                Deposit(
                    DepositId(row.deposit_id),
                    row.user_identifier,
                    row.created,
                    row.value,
                )
                for row in connection.execute(stmt)
            ]
            if len(result) == limit:
                # we need to paginate the result, using the last row as cursor
                last = result[-1]
                result = result[:-1]
                cursor = CursorType(CursorKind.DEPOSIT, last.created, last.id)

        return DepositCursor(result, cursor)

    @gql_field
    def uploads_by_id(self, ids: List[UploadId]) -> List[Optional[Upload]]:
        """
        Returns the uploads with the specified ids. If no upload
        with that id exists, the corresponding entry in the list is null.
        """

        with database.connect() as connection:
            stmt = (
                select(
                    uploads_unified.c.upload_id,
                    uploads_unified.c.user_identifier,
                    uploads_unified.c.created,
                )
                .select_from(uploads_unified)
                .where(uploads_unified.c.upload_id.in_(ids))
            )
            result = connection.execute(stmt)

            mapping = {}
            for row in result:
                mapping[row.upload_id] = Upload(
                    UploadId(row.upload_id), row.user_identifier, row.created
                )

        return [mapping.get(id) for id in ids]


schema = strawberry.Schema(query=Query)
