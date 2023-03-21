"""
Implementation of endpoints that involve some kind of transaction.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from datetime import datetime
from typing import BinaryIO, Iterable, List, Optional

from sqlalchemy import func, select  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]

from squeak_api import accounting, cfg, database
from squeak_api.accounting import (Transaction, TransactionList,
                                   TransactionType, UndoOperation,
                                   record_transaction)
from squeak_api.context import GQLContext
from squeak_api.database import (deposit_lecture, deposits, documents,
                                 insert_if_not_empty, lectures,
                                 printer_accounting_position,
                                 update_if_not_empty, upload_lecture, uploads)
from squeak_api.document import Lecture
from squeak_api.error import (DataKind, GeneralError, InvalidIdError,
                              PriceError, StringTooLargeError, UserError,
                              map_error, possible_errors)
from squeak_api.frontpage import BillingEntry, BillingInformation, TaxType
from squeak_api.order import (Deposit, DepositInput, DepositUpdateInput,
                              UploadState)
from squeak_api.scalars import (AccountingPositionId, DepositId, DocumentId,
                                LectureId, Money, PrinterId, TransactionId,
                                UploadId)
from squeak_api.utils.general import new_tmp_path

from .common import delete_by_id

transaction_errors = (GeneralError,)
create_deposit_errors = (InvalidIdError, StringTooLargeError, GeneralError)
update_deposit_errors = (InvalidIdError, StringTooLargeError, GeneralError)
return_deposit_errors = (InvalidIdError, GeneralError)
payout_reward_errors = (InvalidIdError, GeneralError)
print_errors = (InvalidIdError, StringTooLargeError, PriceError, GeneralError)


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


def _create_deposit_impl(
    context: GQLContext,
    connection: Connection,
    data: DepositInput,
    accounting_position_id: AccountingPositionId,
) -> Transaction:
    value = cfg.pricing.price.per_oral_exam_deposit
    stmt = (
        deposits.insert()
        .values(**data.to_db(), value=value.to_db())
        .returning(deposits.c.deposit_id)
    )
    deposit_id = connection.execute(stmt).scalar_one()
    insert_if_not_empty(
        connection,
        deposit_lecture,
        [
            {"deposit_id": deposit_id, "lecture_id": lec}
            for lec in data.lecture_ids
        ],
    )

    result_lectures = _get_lectures_of_deposit(connection, deposit_id)
    if len(result_lectures) == 0:
        raise UserError(GeneralError("NO_LECTURE_PROVIDED"))

    undo_data = {UndoOperation.DEPOSIT_DELETED: str(deposit_id)}
    return record_transaction(
        connection,
        value,
        TransactionType.DEPOSIT_TAKEN,
        accounting_position_id,
        context.actor,
        associated_tag=data.tag,
        lectures=result_lectures,
        undo_data=undo_data,
    )


@possible_errors(error_codes=["DOUBLE_UNDO", "UNDO_TRANSACTION_FAILED"])
def undo_transaction(
    context: GQLContext, transaction_id: TransactionId
) -> Transaction | GeneralError:
    with database.connect() as connection:
        try:
            result = accounting.undo_transaction(
                connection, transaction_id, context.actor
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
                context.actor,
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
                context.actor,
            )
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, transaction_errors)


@possible_errors(error_codes=[
    "EMPTY_TAG", "NO_LECTURE_PROVIDED", "INVALID_ID", "DUPLICATE_ID",
    "STRING_TOO_LARGE"
])
def create_deposit(
    context: GQLContext,
    data: DepositInput,
    accounting_position_id: AccountingPositionId,
) -> Transaction | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            result = _create_deposit_impl(
                context, connection, data, accounting_position_id
            )
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, create_deposit_errors)


@possible_errors(error_codes=[
    "EMPTY_TAG", "NO_LECTURE_PROVIDED", "INVALID_ID", "DUPLICATE_ID",
    "STRING_TOO_LARGE"
])
def update_deposit(
    deposit_id: DepositId, data: DepositUpdateInput
) -> Deposit | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            if data.lecture_ids is not None:
                delete_by_id(
                    connection, deposit_id, "deposit_id", deposit_lecture
                )
                insert_if_not_empty(
                    connection,
                    deposit_lecture,
                    [
                        {"deposit_id": deposit_id, "lecture_id": lec}
                        for lec in data.lecture_ids
                    ],
                )
            update_if_not_empty(
                connection, deposits,
                deposits.c.deposit_id == deposit_id, data.to_db()
            )
            stmt = (
                select(
                    deposits.c.deposit_id,
                    deposits.c.user_identifier,
                    deposits.c.created,
                    deposits.c.value,
                    deposits.c.comment,
                )
                .select_from(deposits)
                .where(deposits.c.deposit_id == deposit_id)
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
                stmt = (
                    uploads.update()
                    .where(uploads.c.upload_id == upload_id)
                    .values(deposit_available=False)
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
            stmt = (
                deposits.update()
                .where(deposits.c.deposit_id == deposit_id)
                .values(deleted=True)
                .returning(
                    deposits.c.value,
                    deposits.c.order_id,
                    deposits.c.user_identifier,
                )
            )

            row = connection.execute(stmt).one()

            value = Money.from_db(row.value).inversed()
            lecture_list = _get_lectures_of_deposit(connection, deposit_id)
            result = record_transaction(
                connection,
                value,
                TransactionType.DEPOSIT_RETURNED,
                accounting_position_id,
                context.actor,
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
            stmt = (
                uploads.update()
                .where(uploads.c.upload_id == upload_id)
                .values(reward_available=False)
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
                context.actor,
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


@possible_errors(error_codes=[
    "EMPTY_TAG", "NO_DOCUMENT_PROVIDED", "NO_LECTURE_PROVIDED", "INVALID_ID",
    "DUPLICATE_ID", "STRING_TOO_LARGE", "ACCOUNTING_POSITION_NOT_AVAILABLE",
    "INCORRECT_PRICE", "FILE_DOES_NOT_EXIST", "PRINTER_UNAVAILABLE"
])
def print_documents(
    context: GQLContext,
    document_list: List[DocumentId],
    deposits: List[List[LectureId]],
    tag: str,
    total_price: Money,
    printer_id: PrinterId,
    accounting_position_id: AccountingPositionId,
    donation: Money,
    print_frontpage: bool,
) -> (TransactionList | InvalidIdError
      | StringTooLargeError | PriceError | GeneralError):
    """Important note: Does not support printing a document multiple times."""

    with database.connect() as connection, new_tmp_path() as fp_path:
        # check that the accounting position is available for the printer
        stmt = (
            select(func.count())
            .select_from(printer_accounting_position)
            .where(
                printer_accounting_position.c.printer_id == printer_id,
                printer_accounting_position.c.accounting_position_id
                == accounting_position_id,
            )
        )
        if connection.execute(stmt).scalar_one() == 0:
            # Note: For now, this error is also returned if one of the ids is
            # invalid. Providing an InvalidIdError would complicate the code
            # and require additional database requests.
            return GeneralError("ACCOUNTING_POSITION_NOT_AVAILABLE")

        # check that at least one document is provided
        if len(document_list) == 0:
            return GeneralError("NO_DOCUMENT_PROVIDED")

        stmt = (
            select(
                documents.c.document_id,
                documents.c.num_pages,
                documents.c.file_exists,
            )
            .select_from(documents)
            .where(documents.c.document_id.in_(document_list))
        )
        document_result = connection.execute(stmt).all()

        # check for invalid (or duplicate) ids
        if len(document_result) < len(document_list):
            valid_ids = {row.document_id for row in document_result}
            for id in document_list:
                if id not in valid_ids:
                    return InvalidIdError(DataKind.DOCUMENT, id)
            return GeneralError("DUPLICATE_ID")

        # check for missing files
        for row in document_result:
            if not row.file_exists:
                return GeneralError("FILE_DOES_NOT_EXIST")

        # check that the price is correct
        num_pages = 0
        for row in document_result:
            num_pages += row.num_pages
        correct_price = cfg.pricing.price.calculate_price(
            len(document_list), num_pages, len(deposits)
        ) + donation
        if total_price != correct_price or donation.value < 0:
            return PriceError(correct_price)

        # check that the printer is available
        if not cfg.printing.printer_connection.printer_available(printer_id):
            return GeneralError("PRINTER_UNAVAILABLE")

        done_transactions = []
        try:
            # create transaction for printing
            exam_price = cfg.pricing.price.calculate_price(
                len(document_list), num_pages, 0
            )
            exam_transaction = record_transaction(
                connection,
                exam_price,
                TransactionType.EXAM_PRINTED,
                accounting_position_id,
                context.actor,
                tag,
                # TODO: lectures?
            )

            # create new deposits and according transactions
            deposit_transactions = [
                # Note: This uses separate SQL queries for each deposit. This
                # should be okay, as the print endpoint is expected to be
                # comparatively slow
                _create_deposit_impl(
                    context,
                    connection,
                    DepositInput(tag, lecture_list),
                    accounting_position_id,
                )
                for lecture_list in deposits
            ]

            # create transaction for donation
            if donation.value > 0:
                donation_transaction = record_transaction(
                    connection,
                    donation,
                    TransactionType.DONATION,
                    accounting_position_id,
                    context.actor,
                    tag,
                )

            # create frontpage: we do this here so in case of failure we can
            # still rollback the transaction
            if print_frontpage and cfg.printing.print_frontpage:
                billing = None
                if cfg.printing.print_billing:
                    exam_entry = BillingEntry.print(
                        exam_price,
                        TaxType.REDUCED,
                        len(document_list),
                        num_pages,
                    )
                    lectures = [
                        # t.lectures can not be None as guaranteed by
                        # _create_deposit_impl (but we need to convince mypy)
                        (t.lectures or [])[0] for t in deposit_transactions
                    ]
                    price_per_deposit = cfg.pricing.price.per_oral_exam_deposit
                    deposit_entries = [
                        BillingEntry.deposit(
                            price_per_deposit, lecture.display_name
                        ) for lecture in lectures
                    ]
                    entries = [exam_entry] + deposit_entries
                    if donation.value > 0:
                        donation_entry = BillingEntry.donation(donation)
                        entries.append(donation_entry)
                    billing = BillingInformation(datetime.now(), entries)
                cfg.printing.frontpage_generator.create_frontpage(
                    tag, fp_path, billing
                )

            connection.commit()

            # set done transactions to allow undoing them if the printing fails
            done_transactions = [exam_transaction] + deposit_transactions
            if donation.value > 0:
                done_transactions.append(donation_transaction)

            # we access the files one by one using a generator
            def get_document_files() -> Iterable[BinaryIO]:
                for document_id in document_list:
                    with cfg.files.file_handler.get_file(document_id) as file:
                        yield file

            # print the files
            if print_frontpage and cfg.printing.print_frontpage:
                with open(fp_path, "rb") as frontpage_file:
                    cfg.printing.printer_connection.print_exams(
                        printer_id, tag, frontpage_file, get_document_files()
                    )
            else:
                cfg.printing.printer_connection.print_exams(
                    printer_id, tag, None, get_document_files()
                )
            return TransactionList(done_transactions)

        except Exception as e:
            if len(done_transactions) == 0:
                connection.rollback()
            else:
                for transaction in done_transactions:
                    accounting.undo_transaction(
                        connection, transaction.id, context.actor
                    )
                connection.commit()
            return map_error(e, print_errors)
