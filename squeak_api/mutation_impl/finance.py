"""
Implementation of mutation endpoints related to finance/accounting.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional

import sqlalchemy  # type: ignore[import]
from sqlalchemy import func, not_, select  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]
from sqlalchemy.sql.expression import cast  # type: ignore[import]
from strawberry.types import Info

from squeak_api import cfg, database
from squeak_api.accounting import (BillingPoint, DepositConfiscationResult,
                                   _taxes_to_db)
from squeak_api.context import GQLContext
from squeak_api.database import (billing_points, deposit_lecture, deposits,
                                 transactions)
from squeak_api.error import (DataKind, InvalidIdError, map_error,
                              possible_errors)
from squeak_api.permission import Permission
from squeak_api.scalars import AccountingPositionId, BillingPointId, Money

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


def confiscate_deposits(
    info: Info[GQLContext, Any], commit: bool, threshold_days: Optional[int]
) -> DepositConfiscationResult:
    # Note that no error which needs to be documented can be raised here
    perm = Permission.MODIFY_FINANCE_DATA
    if commit and not info.context.actor.has_permissions(perm):
        raise PermissionError(
            f"Access denied. Required permission: {perm.value}"
        )

    if not threshold_days:
        # use default value from config
        threshold_days = cfg.accounting.deposit_confiscation_threshold
    date_of_deletion = datetime.now() - timedelta(days=threshold_days)

    with database.connect() as connection:
        taxes = _taxes_to_db(cfg.accounting.reduced_tax)
        sum_stmt = func.sum(deposits.c.value)
        stmt = (
            select(
                func.count(),
                sum_stmt,
                # we need a cast because `get_net_value` expects an int
                func.get_net_value(cast(sum_stmt, sqlalchemy.Integer), taxes),
            ).select_from(deposits).where(
                deposits.c.created <= date_of_deletion,
                deposits.c.deleted == None,  # noqa: E711
            )
        )
        (count, value_sum, net_value_sum) = connection.execute(stmt).one()
        value = Money.from_db(value_sum or 0)
        net_value = Money.from_db(net_value_sum or 0)

        if commit:
            # actually delete the deposits
            connection.execute(deposit_lecture.delete().where(
                deposit_lecture.c.deposit_id == deposits.c.deposit_id,
                deposits.c.created <= date_of_deletion,
            ))
            connection.execute(deposits.delete().where(
                not_(deposits.c.deposit_id.in_(
                    select(deposit_lecture.c.deposit_id)
                    .select_from(deposit_lecture)
                ))
            ))
            connection.commit()
        return DepositConfiscationResult(count, value, net_value, taxes)
