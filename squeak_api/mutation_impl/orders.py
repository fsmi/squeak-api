"""
Implementation of mutation endpoints related to orders.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from typing import Any, List, Optional

from sqlalchemy import func, select  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]
from strawberry.types import Info

from squeak_api import database, models, cfg
from squeak_api.auth import UserRoles
from squeak_api.context import GQLContext
from squeak_api.database import insert_if_not_empty, order_document, orders
from squeak_api.error import (DataKind, GeneralError, InvalidIdError,
                              StringTooLargeError, map_error, possible_errors)
from squeak_api.mutation_impl.common import delete_by_id
from squeak_api.order import Order
from squeak_api.scalars import DocumentId, OrderId, CustomerId

# define possible errors
create_order_errors = (InvalidIdError, StringTooLargeError, GeneralError)
update_order_errors = (InvalidIdError, GeneralError)
delete_order_errors = (InvalidIdError,)

delete_own_order_errors = (InvalidIdError, GeneralError)


@possible_errors(error_codes=[
    "EMPTY_TAG", "STRING_TOO_LARGE", "NO_DOCUMENT_PROVIDED", "INVALID_ID",
    "DUPLICATE_ID"
])
def create_order(
    tag: Optional[str], document_ids: List[DocumentId], customer_id: Optional[CustomerId]
) -> Order | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = (
                orders.insert()
                .values(user_identifier=tag)
                .returning(
                    orders.c.order_id,
                    orders.c.user_identifier,
                    orders.c.state,
                    orders.c.created,
                    orders.c.last_updated,
                )
            )
            row = connection.execute(stmt).one()
            insert_if_not_empty(
                connection,
                order_document,
                [
                    {"order_id": row.order_id, "document_id": d_id}
                    for d_id in document_ids
                ],
            )
            result = Order.from_db(row)
            if customer_id is not None:
                stmt = (
                    models.t_customer_order_mapping.insert()
                    .values(customer_id=customer_id, order_id=result.id)
                )
                connection.execute(stmt)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, create_order_errors)


@possible_errors(error_codes=[
    "NO_DOCUMENT_PROVIDED", "INVALID_ID", "DUPLICATE_ID"
])
def update_order_documents(
    order_id: OrderId, document_ids: List[DocumentId]
) -> Order | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            delete_by_id(connection, order_id, "order_id", order_document)
            insert_if_not_empty(
                connection,
                order_document,
                [
                    {"order_id": order_id, "document_id": d_id}
                    for d_id in document_ids
                ],
            )
            stmt = (
                orders.update()
                .where(orders.c.order_id == order_id)
                .values(last_updated=func.now())
            )
            connection.execute(stmt)
            result = _read_order_from_db(connection, order_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.ORDER, order_id)
            return map_error(
                e, update_order_errors, {NoResultFound: invalid_id}
            )


@possible_errors(error_codes=["INVALID_ID"])
async def delete_order(
    info: Info[GQLContext, Any], order_id: OrderId
) -> Order | InvalidIdError:
    with database.connect() as connection:
        try:
            result = _read_order_from_db(connection, order_id)
            # load data so that the order can be returned after deletion
            await result.load_eagerly(info.context)

            connection.execute(order_document.delete().where(
                order_document.c.order_id == order_id
            ))
            connection.execute(orders.delete().where(
                orders.c.order_id == order_id
            ))
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.ORDER, order_id)
            return map_error(
                e, delete_order_errors, {NoResultFound: invalid_id}
            )
        
@possible_errors(error_codes=["INVALID_ID"])
async def delete_own_order(
    info: Info[GQLContext, Any], order_id: OrderId
) -> Order | InvalidIdError | GeneralError :
    if cfg.auth.providers[info.context.actor.provider]["role"] != UserRoles.CUSTOMER:
        raise GeneralError("INVALID_USER_ROLE")
    
    customer_id = info.context.actor.user.identifier
    with database.connect() as connection:
        try:
            stmt = (
                select(models.t_customer_order_mapping.c.customer_id)
                .select_from(models.t_customer_order_mapping)
                .where(models.t_customer_order_mapping.c.order_id == order_id)
            )
            result = connection.execute(stmt).scalar()
            if result != customer_id:
                invalid_id = InvalidIdError(DataKind.CUSTOMER, customer_id)
                return map_error(
                    e, delete_order_errors, {NoResultFound: invalid_id}
                )
            return await delete_order(info, order_id)
        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.ORDER, order_id)
            return map_error(
                e, delete_order_errors, {NoResultFound: invalid_id}
            )



def _read_order_from_db(connection: Connection, order_id: OrderId) -> Order:
    stmt = (
        select(
            orders.c.order_id,
            orders.c.user_identifier,
            orders.c.state,
            orders.c.created,
            orders.c.last_updated,
        )
        .select_from(orders)
        .where(orders.c.order_id == order_id)
    )
    result = connection.execute(stmt).one()
    return Order.from_db(result)
