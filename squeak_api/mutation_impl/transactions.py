"""
Implementation of endpoints that involve some kind of transaction.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from typing import List

from sqlalchemy import select  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]

from squeak_api import accounting, cfg, database
from squeak_api.accounting import (Transaction, TransactionType, UndoOperation,
                                   record_transaction)
from squeak_api.context import GQLContext
from squeak_api.database import (deposit_lecture, deposits,
                                 insert_if_not_empty, lectures)
from squeak_api.document import Lecture
from squeak_api.error import (DataKind, GeneralError, InvalidIdError,
                              StringTooLargeError, map_error, possible_errors)
from squeak_api.order import Deposit, DepositInput
from squeak_api.scalars import AccountingPositionId, DepositId, Money

from .common import delete_by_id

transaction_errors = (GeneralError,)
create_deposit_errors = (InvalidIdError, StringTooLargeError, GeneralError)
update_deposit_errors = (InvalidIdError, StringTooLargeError, GeneralError)


def _get_lectures_of_deposit(
    connection: Connection, deposit_id: DepositId
) -> List[Lecture]:
    stmt = (
        select(
            lectures.c.lecture_id,
            lectures.c.name,
            lectures.c.validated,
            lectures.c.comment,
        )
        .select_from(
            lectures.join(
                deposit_lecture,
                lectures.c.lecture_id == deposit_lecture.c.lecture_id,
            )
        )
        .where(deposit_lecture.c.deposit_id == deposit_id)
    )
    return [Lecture.from_db(row) for row in connection.execute(stmt)]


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


@possible_errors(error_codes=[
    "EMPTY_TAG", "NO_LECTURE_PROVIDED", "INVALID_ID", "STRING_TOO_LARGE"
])
def create_deposit(
    context: GQLContext,
    data: DepositInput,
    accounting_position_id: AccountingPositionId,
) -> Transaction | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            value = cfg.pricing.price.per_oral_exam_deposit
            stmt = deposits.insert(
                dict(data.to_db(), value=value.to_db())
            ).returning(deposits.c.deposit_id)
            deposit_id = connection.execute(stmt).scalar_one()
            insert_if_not_empty(
                connection,
                deposit_lecture,
                [
                    {"deposit_id": deposit_id, "lecture_id": lec}
                    for lec in data.lectures
                ],
            )

            result_lectures = _get_lectures_of_deposit(connection, deposit_id)
            undo_data = {UndoOperation.DEPOSIT_DELETED: str(deposit_id)}
            result = record_transaction(
                connection,
                value,
                TransactionType.DEPOSIT_TAKEN,
                accounting_position_id,
                context.user.username,
                associated_tag=data.tag,
                lectures=result_lectures,
                undo_data=undo_data,
            )
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, create_deposit_errors)


@possible_errors(error_codes=[
    "EMPTY_TAG", "NO_LECTURE_PROVIDED", "INVALID_ID", "STRING_TOO_LARGE"
])
def update_deposit(
    deposit_id: DepositId, data: DepositInput
) -> Deposit | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            delete_by_id(connection, deposit_id, "deposit_id", deposit_lecture)
            insert_if_not_empty(
                connection,
                deposit_lecture,
                [
                    {"deposit_id": deposit_id, "lecture_id": lec}
                    for lec in data.lectures
                ],
            )
            stmt = deposits.update(
                deposits.c.deposit_id == deposit_id,
                values=data.to_db(),
            ).returning(
                deposits.c.deposit_id,
                deposits.c.user_identifier,
                deposits.c.created,
                deposits.c.value,
                deposits.c.comment,
            )
            result = Deposit.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.DEPOSIT, deposit_id)
            return map_error(
                e, update_deposit_errors, {NoResultFound: invalid_id}
            )
