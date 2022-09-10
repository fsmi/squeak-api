"""
Implementation of endpoints that involve some kind of transaction.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from typing import List, Optional

from sqlalchemy import select  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]

from squeak_api import accounting, cfg, database
from squeak_api.accounting import (Transaction, TransactionType, UndoOperation,
                                   record_transaction)
from squeak_api.context import GQLContext
from squeak_api.database import (deposit_lecture, deposits,
                                 insert_if_not_empty, lectures, upload_lecture,
                                 uploads)
from squeak_api.document import Lecture
from squeak_api.error import (DataKind, GeneralError, InvalidIdError,
                              StringTooLargeError, UserError, map_error,
                              possible_errors)
from squeak_api.order import Deposit, DepositInput, UploadState
from squeak_api.scalars import (AccountingPositionId, DepositId, Money,
                                TransactionId, UploadId)

from .common import delete_by_id

transaction_errors = (GeneralError,)
create_deposit_errors = (InvalidIdError, StringTooLargeError, GeneralError)
update_deposit_errors = (InvalidIdError, StringTooLargeError, GeneralError)
return_deposit_errors = (InvalidIdError, GeneralError)
payout_reward_errors = (InvalidIdError, GeneralError)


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


def _get_lectures_of_upload(
    connection: Connection, upload_id: UploadId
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
                upload_lecture,
                lectures.c.lecture_id == upload_lecture.c.lecture_id,
            )
        )
        .where(upload_lecture.c.upload_id == upload_id)
    )
    return [Lecture.from_db(row) for row in connection.execute(stmt)]


@possible_errors(error_codes=["DOUBLE_UNDO", "UNDO_TRANSACTION_FAILED"])
def undo_transaction(
    context: GQLContext, transaction_id: TransactionId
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


@possible_errors(error_codes=[
    "INVALID_ID", "DEPOSIT_RETURN_INVALID", "UPLOAD_DEPOSIT_MISMATCH"
])
def return_deposit(
    context: GQLContext,
    deposit_id: DepositId,
    upload_id: Optional[UploadId],
    accounting_position_id: AccountingPositionId,
    force: bool,
) -> Transaction | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            # if no upload is specified, we require that "force" is true
            return_is_valid = force
            undo_data = {UndoOperation.DEPOSIT_RESTORED: str(deposit_id)}

            if upload_id is not None:
                # load the data of the upload (before updating it)
                stmt = (
                    select(
                        uploads.c.deposit_available,
                        uploads.c.state,
                        uploads.c.deposit_id,
                    )
                    .select_from(uploads)
                    .where(uploads.c.upload_id == upload_id)
                )
                row = connection.execute(stmt).one_or_none()
                if row is None:
                    raise UserError(InvalidIdError(DataKind.UPLOAD, upload_id))

                # apply the update to the upload
                stmt = uploads.update(
                    uploads.c.upload_id == upload_id,
                    values={"deposit_available": False},
                )
                connection.execute(stmt)

                # Check that the deposit of the upload is still available.
                # Further, we accept rejected uploads only if "force" is true
                return_is_valid = row.deposit_available and (
                    force or
                    UploadState.from_db_str(row.state) != UploadState.REJECTED
                )
                # if the transaction is undone, we want to restore the
                # upload state
                undo_data[UndoOperation.DEPOSIT_AVAILABLE] = str(upload_id)

            if not return_is_valid:
                raise UserError(GeneralError("DEPOSIT_RETURN_INVALID"))

            # apply the update to the deposit
            stmt = deposits.update(
                deposits.c.deposit_id == deposit_id,
                values={"deleted": True},
            ).returning(
                deposits.c.value,
                deposits.c.order_id,
                deposits.c.user_identifier,
            )

            row = connection.execute(stmt).one()

            value = Money.from_db(row.value).inversed()
            lecture_list = _get_lectures_of_deposit(connection, deposit_id)
            result = record_transaction(
                connection,
                value,
                TransactionType.DEPOSIT_RETURNED,
                accounting_position_id,
                context.user.username,
                row.user_identifier,
                lecture_list,
                undo_data,
            )
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.DEPOSIT, deposit_id)
            return map_error(
                e, return_deposit_errors, {NoResultFound: invalid_id}
            )


@possible_errors(error_codes=["INVALID_ID", "REWARD_INVALID"])
def payout_reward(
    context: GQLContext,
    upload_id: UploadId,
    accounting_position_id: AccountingPositionId,
    force: bool,
) -> Transaction | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = (
                select(
                    uploads.c.reward_available,
                    uploads.c.state,
                    uploads.c.user_identifier,
                )
                .select_from(uploads)
                .where(uploads.c.upload_id == upload_id)
            )
            row = connection.execute(stmt).one()

            # determine whether reward is valid
            [available_by_policy] = cfg.rewards.reward_policy.reward_available(
                connection, [upload_id]
            )
            reward_is_valid = (
                row.reward_available and available_by_policy and (
                    force
                    or UploadState.from_db_str(row.state)
                    != UploadState.REJECTED
                )
            )
            if not reward_is_valid:
                raise UserError(GeneralError("REWARD_INVALID"))

            # apply the update to the upload
            stmt = uploads.update(
                uploads.c.upload_id == upload_id,
                values={"reward_available": False},
            )
            connection.execute(stmt)

            value = cfg.rewards.reward_policy.reward_value(
                connection, upload_id
            ).inversed()
            lecture_list = _get_lectures_of_upload(connection, upload_id)
            result = record_transaction(
                connection,
                value,
                TransactionType.REWARD,
                accounting_position_id,
                context.user.username,
                row.user_identifier,
                lecture_list,
                {UndoOperation.REWARD_AVAILABLE: str(upload_id)},
            )
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.UPLOAD, upload_id)
            return map_error(
                e, payout_reward_errors, {NoResultFound: invalid_id}
            )
