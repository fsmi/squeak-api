"""
Implementation of mutation endpoints related to finance/accounting.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import func, select  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]
from strawberry.types import Info

from squeak_api import database
from squeak_api.accounting import BillingPoint
from squeak_api.context import GQLContext
from squeak_api.database import billing_points, transactions
from squeak_api.error import (DataKind, InvalidIdError, map_error,
                              possible_errors)
from squeak_api.scalars import AccountingPositionId, BillingPointId

# define possible errors
create_billing_point_errors = (InvalidIdError,)
delete_billing_point_errors = (InvalidIdError,)


@possible_errors(error_codes=["INVALID_ID"])
def create_billing_point(
    accounting_position_id: AccountingPositionId, timestamp: Optional[datetime]
) -> BillingPoint | InvalidIdError:
    if timestamp is None:
        timestamp = datetime.now()

    with database.connect() as connection:
        try:
            stmt = (
                select(
                    func.max(transactions.c.transaction_id)
                ).select_from(transactions).where(
                    transactions.c.timestamp <= timestamp,
                    transactions.c.accounting_position_id
                    == accounting_position_id,
                )
            )
            newest_transaction = connection.execute(stmt).scalar_one()
            stmt = (
                billing_points.insert()
                .values(
                    accounting_position_id=accounting_position_id,
                    newest_transaction=newest_transaction,
                    timestamp=timestamp,
                )
                .returning(
                    billing_points.c.billing_point_id,
                    billing_points.c.timestamp,
                )
            )
            result = BillingPoint.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, create_billing_point_errors)


@possible_errors(error_codes=["INVALID_ID"])
async def delete_billing_point(
    info: Info[GQLContext, Any], billing_point_id: BillingPointId
) -> BillingPoint | InvalidIdError:
    with database.connect() as connection:
        try:
            stmt = (
                billing_points.delete()
                .where(
                    billing_points.c.billing_point_id == billing_point_id
                ).returning(
                    billing_points.c.billing_point_id,
                    billing_points.c.timestamp,
                )
            )
            result = BillingPoint.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(
                DataKind.BILLING_POINT, billing_point_id
            )
            return map_error(e, delete_billing_point_errors, {
                NoResultFound: invalid_id
            })
