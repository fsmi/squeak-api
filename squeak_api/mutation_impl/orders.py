"""
Implementation of mutation endpoints related to orders.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from typing import Any, List, Optional

from sqlalchemy import select  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]

from squeak_api import database
from squeak_api.database import insert_if_not_empty, order_document, orders
from squeak_api.error import (DataKind, GeneralError, InvalidIdError,
                              StringTooLargeError, map_error, possible_errors)
from squeak_api.mutation_impl.common import delete_by_id
from squeak_api.order import Order, OrderState
from squeak_api.scalars import DocumentId, OrderId

# define possible errors
create_order_errors = (InvalidIdError, StringTooLargeError, GeneralError)
update_order_errors = (InvalidIdError, GeneralError)


@possible_errors(error_codes=[
    "EMPTY_TAG", "STRING_TOO_LARGE", "NO_DOCUMENT_PROVIDED", "INVALID_ID"
])
def create_order(
    tag: Optional[str], documents: List[DocumentId]
) -> Order | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = orders.insert({"user_identifier": tag}).returning(
                orders.c.order_id,
                orders.c.user_identifier,
                orders.c.state,
                orders.c.created,
            )
            row = connection.execute(stmt).one()
            insert_if_not_empty(
                connection,
                order_document,
                [
                    {"order_id": row.order_id, "document_id": d_id}
                    for d_id in documents
                ],
            )
            result = _order_from_row(row)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, create_order_errors)


@possible_errors(error_codes=["NO_DOCUMENT_PROVIDED", "INVALID_ID"])
def update_order_documents(
    order_id: OrderId, documents: List[DocumentId]
) -> Order | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            delete_by_id(connection, order_id, "order_id", order_document)
            insert_if_not_empty(
                connection,
                order_document,
                [
                    {"order_id": order_id, "document_id": d_id}
                    for d_id in documents
                ],
            )
            row = connection.execute(
                select(
                    orders.c.order_id,
                    orders.c.user_identifier,
                    orders.c.state,
                    orders.c.created,
                )
                .select_from(orders)
                .where(orders.c.order_id == order_id)
            ).one()
            result = _order_from_row(row)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.ORDER, order_id)
            return map_error(
                e, update_order_errors, {NoResultFound: invalid_id}
            )


def _order_from_row(row: Any) -> Order:
    return Order(
        row.order_id,
        row.user_identifier,
        OrderState.from_db_str(row.state),
        row.created,
    )
