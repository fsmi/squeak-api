from typing import List, Optional

import strawberry
from sqlalchemy import select  # type: ignore[import]

from . import ExaminerId, LectureId, cfg, database
from .database import deposits, examiners, lectures, orders, uploads_unified
from .document import Examiner, Lecture
from .order import Deposit, Order, OrderState, Upload
from .scalars import DepositId, OrderId, UploadId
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
