"""
Implementation of endpoints that involve some kind of transaction.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from squeak_api import accounting, database
from squeak_api.accounting import (Transaction, TransactionType,
                                   record_transaction)
from squeak_api.context import GQLContext
from squeak_api.error import GeneralError, map_error, possible_errors
from squeak_api.scalars import AccountingPositionId, Money

transaction_errors = (GeneralError,)


@possible_errors(error_codes=["DOUBLE_UNDO", "UNDO_TRANSACTION_FAILED"])
def undo_transaction(
    context: GQLContext, transaction_id: int
) -> Transaction | GeneralError:
    with database.connect() as connection:
        try:
            result = accounting.undo_transaction(
                connection, transaction_id, context.user.username
            )
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, transaction_errors)


@possible_errors(error_codes=["INVALID_MONETARY_VALUE"])
def record_donation(
    context: GQLContext,
    amount: Money,
    accounting_position_id: AccountingPositionId,
) -> Transaction | GeneralError:
    with database.connect() as connection:
        try:
            result = record_transaction(
                connection,
                amount,
                TransactionType.DONATION,
                accounting_position_id,
                context.user.username,
            )
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, transaction_errors)


@possible_errors(error_codes=["INVALID_MONETARY_VALUE"])
def record_accounting_correction(
    context: GQLContext,
    amount: Money,
    accounting_position_id: AccountingPositionId,
) -> Transaction | GeneralError:
    with database.connect() as connection:
        try:
            result = record_transaction(
                connection,
                amount,
                TransactionType.ACCOUNTING_CORRECTION,
                accounting_position_id,
                context.user.username,
            )
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, transaction_errors)
