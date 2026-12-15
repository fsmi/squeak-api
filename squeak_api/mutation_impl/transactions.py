"""
Implementation of endpoints that involve some kind of transaction.
Also defines the possible errors for the endpoints.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import List, Optional, Sequence, Tuple
from uuid import UUID

from sqlalchemy import Table, func, select, insert  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]

from squeak_api import cfg, database, models
from squeak_api.accounting import (Transaction, TransactionList, PaymentMethod, FinalizePrintJobTransactions,
                                   TransactionType, UndoOperation, operations)
from squeak_api.accounting.cash_register import Invoice
from squeak_api.files import FileHandler
from squeak_api.accounting.operations import record_transaction, payment_method_can_payout
from squeak_api.context import GQLContext
from squeak_api.database import (accounting_position_payment_method,
                                 accounting_positions, deposit_lecture,
                                 deposits, document_lecture, documents,
                                 insert_if_not_empty, lectures,
                                 payment_methods, printer_accounting_position,
                                 printers, transactions, update_if_not_empty,
                                 upload_lecture, uploads)
from squeak_api.document import Lecture
from squeak_api.error import (DataKind, GeneralError, InvalidIdError, PaymentMethodNegativePriceError,
                              PriceError, StringTooLargeError, UserError, TransactionAbortedError, ExplicitError,
                              RevertInvoicePrintJobError, map_error, possible_errors)
from squeak_api.files.pdf import reverse_pages
from squeak_api.frontpage import BillingEntry, BillingInformation, EntryType
from squeak_api.order import (Deposit, DepositInput, DepositUpdateInput,
                              ReturnDepositInput, UploadState)
from squeak_api.scalars import (AccountingPositionId, DepositId, DocumentId,
                                LectureId, Money, PaymentMethodId, PrinterId,
                                TransactionId, UploadId, PrintJobId, PreparedUndoTransactionId, UserId)
from squeak_api.utils.general import new_tmp_path
from squeak_api.query_impl.id_queries import transactions_by_id

from .common import check_id_list_is_valid, delete_by_id

from squeak_api.print_management import FailedPrintRollbackInfo

transaction_errors = (GeneralError,)
undo_transaction_errors = (RevertInvoicePrintJobError, PaymentMethodNegativePriceError, GeneralError)
create_deposit_errors = (InvalidIdError, StringTooLargeError, GeneralError)
update_deposit_errors = (InvalidIdError, StringTooLargeError, GeneralError)
return_deposit_errors = (InvalidIdError, PaymentMethodNegativePriceError, GeneralError)
payout_reward_errors = (InvalidIdError, PaymentMethodNegativePriceError, GeneralError)
prepare_print_errors = (InvalidIdError,GeneralError)
cancel_print_errors = (InvalidIdError, GeneralError)
finalize_print_errors = (InvalidIdError, TransactionAbortedError, GeneralError)
mark_print_finished_errors = (InvalidIdError, GeneralError)
finalize_prepared_undo_transaction_errors = (InvalidIdError, PaymentMethodNegativePriceError, GeneralError)
print_errors = (InvalidIdError, StringTooLargeError, PriceError, PaymentMethodNegativePriceError, TransactionAbortedError, GeneralError)

def _get_associated_lectures(
    connection: Connection,
    relation_table: Table,
    id_column: str,
    id_list: Sequence[UUID],
) -> List[Lecture]:
    stmt = (
        select(
            lectures.c.lecture_id,
            lectures.c.name,
            lectures.c.validated,
            lectures.c.comment,
        )
        .distinct()
        .select_from(
            lectures.join(
                relation_table,
                lectures.c.lecture_id == relation_table.c.lecture_id,
            )
        )
        .where(relation_table.c[id_column].in_(id_list))
    )
    return [Lecture.from_db(row) for row in connection.execute(stmt)]   

def _check_payment_method_can_payout(
    connection: Connection,
    payment_method_id: PaymentMethodId,
) -> None:
    can_payout = payment_method_can_payout(connection, payment_method_id)
    if can_payout is None or can_payout == False:
        raise UserError(PaymentMethodNegativePriceError())

def _check_valid_payment_method_for_accounting_position(
    connection: Connection,
    accounting_position_id: AccountingPositionId,
    payment_method_id: PaymentMethodId,
) -> None:
    # Check if payment_method_id and accounting_position_id exists
    # to fail with INVALID_ID and not ACCOUNTING_POSITION_NOT_AVAILABLE
    stmt = (
        select(accounting_positions.c.accounting_position_id)
        .select_from(accounting_positions)
        .where(
            accounting_positions.c.accounting_position_id
            == accounting_position_id
        )
    )
    if connection.execute(stmt).scalar_one_or_none() is None:
        raise UserError(
            InvalidIdError(
                DataKind.ACCOUNTING_POSITION, accounting_position_id
            )
        )

    stmt = (
        select(payment_methods.c.payment_method_id)
        .select_from(payment_methods)
        .where(payment_methods.c.payment_method_id == payment_method_id)
    )
    if connection.execute(stmt).scalar_one_or_none() is None:
        raise UserError(
            InvalidIdError(DataKind.PAYMENT_METHOD, payment_method_id)
        )

    stmt = (
        select(
            accounting_position_payment_method.c.accounting_position_id,
            accounting_position_payment_method.c.payment_method_id,
        )
        .select_from(accounting_position_payment_method)
        .where(
            accounting_position_payment_method.c.payment_method_id
            == payment_method_id
        )
        .where(
            accounting_position_payment_method.c.accounting_position_id
            == accounting_position_id
        )
    )
    if connection.execute(stmt).scalar_one_or_none() is None:
        raise UserError(GeneralError("PAYMENT_METHOD_NOT_AVAILABLE"))


def _check_valid_accounting_position_for_printer(
    connection: Connection,
    printer_id: PrinterId,
    accounting_position_id: AccountingPositionId,
) -> str:
    """Returns the name of the printer."""

    # check that the printer exists
    stmt = (
        select(printers.c.printer_id)
        .select_from(printers)
        .where(printers.c.printer_id == printer_id)
    )
    if connection.execute(stmt).scalar_one_or_none() is None:
        raise UserError(InvalidIdError(DataKind.PRINTER, printer_id))

    # check that the accounting position is available for the printer
    stmt = (
        select(printers.c.display_name)
        .select_from(printers)
        .join(
            printer_accounting_position,
            printers.c.printer_id == printer_accounting_position.c.printer_id,
        )
        .where(
            printer_accounting_position.c.printer_id == printer_id,
            printer_accounting_position.c.accounting_position_id
            == accounting_position_id,
        )
    )
    printer_name = connection.execute(stmt).scalar_one_or_none()
    if printer_name is None:
        raise UserError(GeneralError("ACCOUNTING_POSITION_NOT_AVAILABLE"))

    assert isinstance(printer_name, str)
    return printer_name


def _create_deposit_impl(
    context: GQLContext,
    connection: Connection,
    invoice: Invoice,
    data: DepositInput,
    accounting_position_id: AccountingPositionId,
    payment_method_id: PaymentMethodId,
    user_id: Optional[UserId]
) -> Transaction:
    _check_valid_payment_method_for_accounting_position(
        connection, accounting_position_id, payment_method_id
    )

    logging.debug(f"Creating deposit: data={data}")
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

    if user_id is not None:
        stmt = (
            insert(models.t_user_deposit_mapping)
            .values(user_id=user_id, deposit_id=deposit_id)
        )
        connection.execute(stmt)

    result_lectures = _get_associated_lectures(
        connection, deposit_lecture, "deposit_id", [deposit_id]
    )
    if len(result_lectures) == 0:
        raise UserError(GeneralError("NO_LECTURE_PROVIDED"))

    undo_data = {UndoOperation.DEPOSIT_DELETED: str(deposit_id)}
    return record_transaction(
        connection,
        invoice,
        value,
        TransactionType.DEPOSIT_TAKEN,
        accounting_position_id,
        payment_method_id,
        context.actor,
        associated_tag=data.tag,
        lectures=result_lectures,
        undo_data=undo_data,
        user_id=user_id
    )


def _check_documents_and_compute_pages(
    connection: Connection,
    document_ids: List[DocumentId],
    file_handler: FileHandler
) -> int:
    stmt = (
        select(
            documents.c.document_id,
            documents.c.num_pages,
            documents.c.file_exists,
        )
        .select_from(documents)
        .where(documents.c.document_id.in_(document_ids))
    )
    document_result = connection.execute(stmt).all()

    # check for invalid (or duplicate) ids
    check_id_list_is_valid(
        [row.document_id for row in document_result],
        document_ids,
        DataKind.DOCUMENT,
    )

    # check for missing files
    for row in document_result:
        if not row.file_exists:
            raise UserError(GeneralError("FILE_DOES_NOT_EXIST"))

    # check for missing files
    for id in document_ids:
        if not file_handler.file_exists(id):
            logging.error(f"Document {id} does not have a file saved, even though db says otherwise")
            raise UserError(GeneralError("FILE_DOES_NOT_EXIST"))

    # check that the price is correct
    num_pages = 0
    for row in document_result:
        num_pages += row.num_pages
    return num_pages


def _return_deposit_impl(
    context: GQLContext,
    connection: Connection,
    invoice: Invoice,
    deposit_id: DepositId,
    upload_id: Optional[UploadId],
    accounting_position_id: AccountingPositionId,
    payment_method_id: PaymentMethodId,
    force: bool,
    user_id: Optional[UserId] = None,
) -> Tuple[Transaction, Lecture]:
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

        logging.debug(
            f"Returning deposit for upload {upload_id}: "
            f"deposit_available={row.deposit_available}, "
            f"state={row.state}, force={force}"
        )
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
            force or UploadState.from_db_str(row.state) != UploadState.REJECTED
        )
        # if the transaction is undone, we want to restore the
        # upload state
        undo_data[UndoOperation.DEPOSIT_AVAILABLE] = str(upload_id)

    if not return_is_valid:
        raise UserError(GeneralError("DEPOSIT_RETURN_INVALID"))

    # apply the update to the deposit
    logging.debug(f"Returning deposit {deposit_id}")
    stmt = (
        deposits.update()
        .where(deposits.c.deposit_id == deposit_id)
        .values(deleted=func.now())
        .returning(
            deposits.c.value,
            deposits.c.order_id,
            deposits.c.user_identifier,
        )
    )

    row = connection.execute(stmt).one_or_none()
    if row is None:
        raise UserError(InvalidIdError(DataKind.DEPOSIT, deposit_id))

    value = Money.from_db(row.value).inversed()
    lecture_list = _get_associated_lectures(
        connection, deposit_lecture, "deposit_id", [deposit_id]
    )
    result = record_transaction(
        connection,
        invoice,
        value,
        TransactionType.DEPOSIT_RETURNED,
        accounting_position_id,
        payment_method_id,
        context.actor,
        row.user_identifier,
        lecture_list,
        undo_data,
        user_id
    )
    return result, lecture_list[0]


def _payout_reward_impl(
    context: GQLContext,
    connection: Connection,
    invoice: Invoice,
    upload_id: UploadId,
    accounting_position_id: AccountingPositionId,
    payment_method_id: PaymentMethodId,
    force: bool,
    user_id: Optional[UserId] = None,
) -> Tuple[Transaction, Lecture]:
    stmt = (
        select(
            uploads.c.reward_available,
            uploads.c.state,
            uploads.c.user_identifier,
        )
        .select_from(uploads)
        .where(uploads.c.upload_id == upload_id)
    )
    row = connection.execute(stmt).one_or_none()
    if row is None:
        raise UserError(InvalidIdError(DataKind.UPLOAD, upload_id))

    # determine whether reward is valid
    reward_is_valid = row.reward_available and (
        force or UploadState.from_db_str(row.state) != UploadState.REJECTED
    )
    logging.debug(
        f"Payout reward for upload {upload_id}: reward_available="
        f"{row.reward_available}, force={force}, state={row.state}"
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

    value = cfg.rewards.reward_policy.reward_value(upload_id).inversed()
    lecture_list = _get_associated_lectures(
        connection, upload_lecture, "upload_id", [upload_id]
    )
    result = record_transaction(
        connection,
        invoice,
        value,
        TransactionType.REWARD,
        accounting_position_id,
        payment_method_id,
        context.actor,
        row.user_identifier,
        lecture_list,
        {UndoOperation.REWARD_AVAILABLE: str(upload_id)},
        user_id=user_id
    )
    return result, lecture_list[0]

def _update_order_history(
    connection: Connection,
    tag: str,
    user_id: UserId,
    document_ids: List[DocumentId]
):
    stmt = (
        select(models.Documents.document_id, models.Documents.semester, models.Documents.num_pages)
        .where(models.Documents.document_id.in_(document_ids))
    )
    documents = connection.execute(stmt).all()
    stmt = (
        select(models.t_document_examiner.c.document_id, models.Examiners.name)
        .select_from(models.t_document_examiner)
        .join(models.Examiners, models.t_document_examiner.c.examiner_id == models.Examiners.examiner_id)
        .where(models.t_document_examiner.c.document_id.in_(document_ids))
    )
    examiners = connection.execute(stmt).all()
    stmt = (
        select(models.t_document_lecture.c.document_id, models.Lectures.name)
        .select_from(models.t_document_lecture)
        .join(models.Lectures, models.t_document_lecture.c.lecture_id == models.Lectures.lecture_id)
        .where(models.t_document_lecture.c.document_id.in_(document_ids))
    )
    lectures = connection.execute(stmt).all()
    bought_on = func.now()
    stmt = (
        insert(models.UserOrderHistory)
        .values([{
            "user_id": user_id,
            "document_id": entry.document_id,
            "semester": entry.semester,
            "pages": entry.num_pages,
            "bought_on": bought_on,
            "tag": tag,
        } for entry in documents])
        .returning(models.UserOrderHistory)
    )
    order_entries = connection.execute(stmt).all()
    history_document_id_mapping = {}
    for entry in order_entries:
        history_document_id_mapping[entry.document_id] = entry.order_history_id
    stmt = (
        insert(models.UserOrderHistoryLectures)
        .values([{
            "order_history_id": history_document_id_mapping[entry.document_id],
            "lecture_name": entry.name,
        } for entry in lectures])
    )
    connection.execute(stmt)

    stmt = (
        insert(models.UserOrderHistoryExaminers)
        .values([{
            "order_history_id": history_document_id_mapping[entry.document_id],
            "examiner_name": entry.name,
        } for entry in examiners])
    )
    connection.execute(stmt)
    


@possible_errors(
    error_codes=[
        "DOUBLE_UNDO",
        "UNDO_TRANSACTION_FAILED",
        "CASH_REGISTER_UNAVAILABLE",
        "CASH_REGISTER_FAIL",
        "PAYMENT_METHOD_NEGATIVE_PRICE",
        "REVERT_INVOICE_PREFERRED"
    ]
)
def undo_transaction(
    context: GQLContext, 
    transaction_id: TransactionId, 
    payment_method_id: Optional[PaymentMethodId] = None,
    force_undo: bool = False
) -> Transaction | RevertInvoicePrintJobError | GeneralError:
    with database.connect() as connection:
        invoice = None
        print_job_id = None
        try:
            if (user := context.actor.user) is not None:
                stmt = (
                    select(models.PrintJobs.print_job_id)
                    .select_from(models.PrintJobs)
                    .join(models.PrintJobs.transaction)
                    .where(models.Transactions.public_id==transaction_id)
                    .where(models.PrintJobs.username==user.identifier)
                )
                id = connection.execute(stmt).scalar_one_or_none()
                print_job_id = id
                if not force_undo and id is not None and context.print_management.has_invoice(id):
                    return RevertInvoicePrintJobError(id)
            
            stmt = (
                select(
                    transactions.c.accounting_position_id,
                    transactions.c.payment_method_id,
                    transactions.c.value
                )
                .select_from(transactions)
                .where(transactions.c.public_id == transaction_id)
            )
            row = connection.execute(stmt).one_or_none()
            if row is None:
                raise UserError(GeneralError("UNDO_TRANSACTION_FAILED"))
            payment_method_id = payment_method_id or row.payment_method_id
            if row.value >= 0:
                _check_payment_method_can_payout(connection, payment_method_id)
            invoice = cfg.accounting.cash_register.create_invoice(
                row.accounting_position_id, payment_method_id
            )
            result = operations.undo_transaction(
                connection, invoice, transaction_id, context.actor, payment_method_id
            )

            invoice.commit()
            connection.commit()
            if print_job_id is not None:
                context.print_management.invalidate_invoice(print_job_id)
            return result

        except Exception as e:
            if invoice is not None:
                invoice.revert()
            connection.rollback()
            return map_error(e, undo_transaction_errors)


@possible_errors(
    error_codes=[
        "INVALID_MONETARY_VALUE",
        "PAYMENT_METHOD_NOT_AVAILABLE",
        "CASH_REGISTER_UNAVAILABLE",
        "CASH_REGISTER_FAIL",
    ]
)
def record_donation(
    context: GQLContext,
    amount: Money,
    accounting_position_id: AccountingPositionId,
    payment_method_id: PaymentMethodId,
    user_id: Optional[UserId] = None
) -> Transaction | GeneralError:
    with database.connect() as connection:
        invoice = None
        try:
            _check_valid_payment_method_for_accounting_position(
                connection, accounting_position_id, payment_method_id
            )
            invoice = cfg.accounting.cash_register.create_invoice(
                accounting_position_id, payment_method_id
            )

            result = record_transaction(
                connection,
                invoice,
                amount,
                TransactionType.DONATION,
                accounting_position_id,
                payment_method_id,
                context.actor,
                user_id=user_id
            )
            invoice.commit()
            connection.commit()
            return result

        except Exception as e:
            if invoice is not None:
                invoice.revert()
            connection.rollback()
            return map_error(e, transaction_errors)


@possible_errors(
    error_codes=[
        "INVALID_MONETARY_VALUE",
        "PAYMENT_METHOD_NOT_AVAILABLE",
        "CASH_REGISTER_UNAVAILABLE",
        "CASH_REGISTER_FAIL",
    ]
)
def record_accounting_correction(
    context: GQLContext,
    amount: Money,
    accounting_position_id: AccountingPositionId,
    payment_method_id: PaymentMethodId,
    comment: Optional[str],
) -> Transaction | GeneralError:
    with database.connect() as connection:
        invoice = None
        try:
            _check_valid_payment_method_for_accounting_position(
                connection, accounting_position_id, payment_method_id
            )
            invoice = cfg.accounting.cash_register.create_invoice(
                accounting_position_id, payment_method_id, comment
            )
            result = record_transaction(
                connection,
                invoice,
                amount,
                TransactionType.ACCOUNTING_CORRECTION,
                accounting_position_id,
                payment_method_id,
                context.actor,
                comment=comment,
            )
            invoice.commit()
            connection.commit()
            return result

        except Exception as e:
            if invoice is not None:
                invoice.revert()
            connection.rollback()
            return map_error(e, transaction_errors)


@possible_errors(
    error_codes=[
        "EMPTY_TAG",
        "NO_LECTURE_PROVIDED",
        "INVALID_ID",
        "DUPLICATE_ID",
        "STRING_TOO_LARGE",
        "PAYMENT_METHOD_NOT_AVAILABLE",
        "CASH_REGISTER_UNAVAILABLE",
        "CASH_REGISTER_FAIL",
    ]
)
def create_deposit(
    context: GQLContext,
    data: DepositInput,
    accounting_position_id: AccountingPositionId,
    payment_method_id: PaymentMethodId,
    user_id: Optional[UserId],
) -> Transaction | InvalidIdError | StringTooLargeError | GeneralError:
    invoice = None
    with database.connect() as connection:
        try:
            _check_valid_payment_method_for_accounting_position(
                connection, accounting_position_id, payment_method_id
            )
            invoice = cfg.accounting.cash_register.create_invoice(
                accounting_position_id, payment_method_id
            )
            result = _create_deposit_impl(
                context,
                connection,
                invoice,
                data,
                accounting_position_id,
                payment_method_id,
                user_id
            )
            invoice.commit()
            connection.commit()
            return result

        except Exception as e:
            if invoice is not None:
                invoice.revert()
            connection.rollback()
            return map_error(e, create_deposit_errors)


@possible_errors(
    error_codes=[
        "EMPTY_TAG",
        "NO_LECTURE_PROVIDED",
        "INVALID_ID",
        "DUPLICATE_ID",
        "STRING_TOO_LARGE",
    ]
)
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
                connection,
                deposits,
                deposits.c.deposit_id == deposit_id,
                data.to_db(),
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


@possible_errors(
    error_codes=[
        "INVALID_ID",
        "DEPOSIT_RETURN_INVALID",
        "UPLOAD_DEPOSIT_MISMATCH",
        "PAYMENT_METHOD_NOT_AVAILABLE",
        "CASH_REGISTER_UNAVAILABLE",
        "CASH_REGISTER_FAIL",
        "PAYMENT_METHOD_NEGATIVE_PRICE",
    ]
)
def return_deposit(
    context: GQLContext,
    deposit_id: DepositId,
    upload_id: Optional[UploadId],
    accounting_position_id: AccountingPositionId,
    payment_method_id: PaymentMethodId,
    force: bool,
    user_id: Optional[UserId],
) -> Transaction | InvalidIdError | GeneralError:
    with database.connect() as connection:
        invoice = None
        try:
            _check_valid_payment_method_for_accounting_position(
                connection, accounting_position_id, payment_method_id
            )
            _check_payment_method_can_payout(
                connection, payment_method_id
            )
            invoice = cfg.accounting.cash_register.create_invoice(
                accounting_position_id, payment_method_id
            )
            result, _ = _return_deposit_impl(
                context,
                connection,
                invoice,
                deposit_id,
                upload_id,
                accounting_position_id,
                payment_method_id,
                force,
                user_id
            )
            invoice.commit()
            connection.commit()
            return result

        except Exception as e:
            if invoice is not None:
                invoice.revert()
            connection.rollback()
            return map_error(e, return_deposit_errors)


@possible_errors(
    error_codes=[
        "INVALID_ID",
        "REWARD_INVALID",
        "PAYMENT_METHOD_NOT_AVAILABLE",
        "CASH_REGISTER_UNAVAILABLE",
        "CASH_REGISTER_FAIL",
        "PAYMENT_METHOD_NEGATIVE_PRICE",
    ]
)
def payout_reward(
    context: GQLContext,
    upload_id: UploadId,
    accounting_position_id: AccountingPositionId,
    payment_method_id: PaymentMethodId,
    force: bool,
    user_id: Optional[UserId],
) -> Transaction | InvalidIdError | GeneralError:
    invoice = None
    with database.connect() as connection:
        try:
            _check_valid_payment_method_for_accounting_position(
                connection, accounting_position_id, payment_method_id
            )
            _check_payment_method_can_payout(
                connection, payment_method_id
            )
            
            invoice = cfg.accounting.cash_register.create_invoice(
                accounting_position_id, payment_method_id
            )
            result, _ = _payout_reward_impl(
                context,
                connection,
                invoice,
                upload_id,
                accounting_position_id,
                payment_method_id,
                force,
                user_id
            )
            invoice.commit()
            connection.commit()
            return result

        except Exception as e:
            if invoice is not None:
                invoice.revert()
            connection.rollback()
            return map_error(e, payout_reward_errors)


@possible_errors(
    error_codes=[
        "EMPTY_TAG",
        "NO_LECTURE_PROVIDED",
        "INVALID_ID",
        "DUPLICATE_ID",
        "REWARD_INVALID",
        "DEPOSIT_RETURN_INVALID",
        "UPLOAD_DEPOSIT_MISMATCH",
        "INVALID_MONETARY_VALUE",
        "STRING_TOO_LARGE",
        "ACCOUNTING_POSITION_NOT_AVAILABLE",
        "PAYMENT_METHOD_NOT_AVAILABLE",
        "PAYMENT_METHOD_NEGATIVE_PRICE",
        "INCORRECT_PRICE",
        "FILE_DOES_NOT_EXIST",
        "PRINTER_UNAVAILABLE",
        "CASH_REGISTER_UNAVAILABLE",
        "CASH_REGISTER_FAIL",
        "CRITICAL_PRINTING_ERROR",
        "PRINT_JOB_FORBIDDEN"
    ],
    exclude_error_types=(TransactionAbortedError)
)
async def print_documents(
    context: GQLContext,
    document_ids: List[DocumentId],
    deposits: List[List[LectureId]],
    tag: str,
    total_price: Money,
    printer_id: PrinterId,
    accounting_position_id: AccountingPositionId,
    payment_method_id: PaymentMethodId,
    donation: Money,
    returned_deposits: List[ReturnDepositInput],
    rewards: List[UploadId],
    print_frontpage: bool,
    force_deposits_and_rewards: bool,
    user_id: Optional[UserId],
    job: Optional[bool] = False
) -> (
    TransactionList
    | PrintJobId
    | InvalidIdError
    | StringTooLargeError
    | PriceError
    | TransactionAbortedError
    | GeneralError
):
    """Important note: Does not support printing a document multiple times."""
    with database.connect() as connection:
        done_transactions = []
        invoice = None
        printer_name = None
        try:
            _check_valid_payment_method_for_accounting_position(
                connection, accounting_position_id, payment_method_id
            )
            printer_name = _check_valid_accounting_position_for_printer(
                connection, printer_id, accounting_position_id
            )
        except Exception as e:
            connection.rollback()
            return map_error(e, print_errors)

        involves_printing = len(document_ids) > 0
        num_pages = 0
        print_management = context.print_management
        invoice: Optional[Invoice] = None
        try:
            async with print_management.job(
                accounting_position_id, 
                payment_method_id,
                context.actor
            ) as (print_job, _invoice, print_sync, submit):
                invoice = _invoice
                if involves_printing:
                    handler = cfg.files.file_handler
                    # check that documents are valid and have associated files
                    num_pages = _check_documents_and_compute_pages(
                        connection, document_ids, handler
                    )
                    # check that the printer is available
                    if not cfg.printing.printer_connection.printer_available(
                        printer_id
                    ):
                        raise UserError(GeneralError("PRINTER_UNAVAILABLE"))

                logging.debug("Start recording transactions")
                exam_transaction = None
                prices = cfg.pricing.price.calculate_price(
                    len(document_ids), num_pages, len(deposits)
                )
                if involves_printing:
                    # create transaction for printing
                    exam_price = prices.exams
                    associated_lectures = _get_associated_lectures(
                        connection, document_lecture, "document_id", document_ids
                    )
                    exam_transaction = record_transaction(
                        connection,
                        invoice,
                        exam_price,
                        TransactionType.EXAM_PRINTED,
                        accounting_position_id,
                        payment_method_id,
                        context.actor,
                        tag,
                        associated_lectures,
                        user_id=user_id
                    )

                    # set all parameters related to the print job
                    print_job.tag = tag
                    print_job.printer_id = printer_id
                    print_job.document_ids = document_ids
                    print_job.logging_info.num_pages = num_pages
                    print_job.logging_info.printer_name = printer_name
                    print_job.logging_info.total_price = total_price
                    print_job.logging_info.lectures = [lecture.display_name for lecture in associated_lectures]

                    if user_id is not None:
                        _update_order_history(
                            connection,
                            tag,
                            user_id,
                            document_ids
                        )

            # Note: The follosing uses separate SQL queries for each
            # deposit/reward. This should be okay, as the print endpoint
            # is expected to be comparatively slow

                # Note: The follosing uses separate SQL queries for each
                # deposit/reward. This should be okay, as the print endpoint
                # is expected to be comparatively slow

                # create new deposits and according transactions
                deposit_transactions = [
                    _create_deposit_impl(
                        context,
                        connection,
                        invoice,
                        DepositInput(tag, lecture_list),
                        accounting_position_id,
                        payment_method_id,
                        user_id=user_id
                    )
                    for lecture_list in deposits
                ]

                # return deposits and create according transactions
                return_list = [
                    _return_deposit_impl(
                        context,
                        connection,
                        invoice,
                        rd.deposit_id,
                        rd.upload_id,
                        accounting_position_id,
                        payment_method_id,
                        force_deposits_and_rewards,
                        user_id=user_id
                    )
                    for rd in returned_deposits
                ]

                # payout rewards and create according transactions
                reward_list = [
                    _payout_reward_impl(
                        context,
                        connection,
                        invoice,
                        upload_id,
                        accounting_position_id,
                        payment_method_id,
                        force_deposits_and_rewards,
                        user_id=user_id
                    )
                    for upload_id in rewards
                ]

                # create transaction for donation
                if donation.value > 0:
                    donation_transaction = record_transaction(
                        connection,
                        invoice,
                        donation,
                        TransactionType.DONATION,
                        accounting_position_id,
                        payment_method_id,
                        context.actor,
                        tag,
                    )
                # check that the price is correct - we do this after creating
                # the transactions, so we don't need to precompute the prices
                # for deposit return/reward
                correct_price = prices.total + donation
                for t, _ in return_list + reward_list:
                    correct_price += t.value
                if total_price != correct_price or donation.value < 0:
                    raise UserError(PriceError(correct_price))

                # check that the chosen payment method can handle payouts
                if correct_price.value < 0:
                    _check_payment_method_can_payout(connection, payment_method_id)

                # create frontpage: we do this here so in case of failure we can
                # still rollback the transaction
                needs_frontpage = (
                    involves_printing
                    and print_frontpage
                    and cfg.printing.print_frontpage
                )
                if needs_frontpage:
                    assert exam_transaction is not None
                    # t.lectures can not be None as guaranteed by
                    # _create_deposit_impl (but we need to convince mypy)
                    transaction_list = (
                        [(t, (t.lectures or [])[0]) for t in deposit_transactions]
                        + return_list
                        + reward_list
                    )
                    print_job.set_frontpage(
                        exam_price,
                        exam_transaction,
                        len(document_ids),
                        num_pages,
                        transaction_list,
                        donation,
                    )

                invoice.commit()
                connection.commit()

                # set done transactions to allow undoing them if the printing fails
                if exam_transaction is not None:
                    done_transactions.append(exam_transaction)
                done_transactions += deposit_transactions
                done_transactions += [t for t, _ in return_list]
                done_transactions += [t for t, _ in reward_list]
                if donation.value > 0:
                    done_transactions.append(donation_transaction)

                print_job.rollback_info = FailedPrintRollbackInfo(
                    context.actor.user.identifier if context.actor.user is not None else None,
                    done_transactions,
                    payment_method_id,
                    accounting_position_id
                )
                
                if involves_printing:
                    if not job:
                        # do_sync will either return None on success or an error
                        # on success we return the transactions made as always done
                        return print_sync(print_job) or TransactionList(done_transactions)
                    else:
                        submit(print_job)
                        # we do not call do_sync -> job will be picked up by worker in background task
                        # return the id for the client to pick it up
                        return print_job.id
                else:
                    return TransactionList(done_transactions)
        except Exception as e:
            # Any transaction failing will either happen before printing, everything can be undone
            # or during printing (or submission), in which case the print worker will handle the error accordingly.
            # So here we will only be able to get errors prior to anything print-related,
            # thus we can correcly rollback everything.
            # If an error during submission happens, then the error will propagate up to here as the with block finishes only after successfull transmission.
            connection.rollback()
            logging.error(
                f"Error during print job setup: async printing = {job}. "
                f"{e}"
            )
            if invoice is not None:
                invoice.revert()
            return map_error(e, print_errors)

@possible_errors(
    error_codes=[
        "INVALID_ID", "PRINT_JOB_CANCEL_FAILED"
    ]
)
def cancel_print_job(
    context: GQLContext,
    print_job_id: PrintJobId
) -> None | InvalidIdError | GeneralError:
    if not context.print_management.cancel_print_job(print_job_id):
        return GeneralError("PRINT_JOB_CANCEL_FAILED")

@possible_errors(
    error_codes=[
        "INVALID_ID", 
        "PRINT_JOB_NOT_FINISHED",
    ],
    exclude_error_types=(TransactionAbortedError)
)
def finalize_print_documents_job(
    context: GQLContext,
    print_job_id: PrintJobId
) -> List[Transaction] | InvalidIdError | GeneralError | TransactionAbortedError:
    try:
        r = context.print_management.get_result(print_job_id)
    except Exception as e:
        raise e
    return r

@possible_errors(
    error_codes=["INVALID_ID", "PRINT_JOB_ALREADY_FINISHED"]
)
def mark_print_documents_job_as_finished(
    context: GQLContext,
    print_job_id: PrintJobId
) -> None | InvalidIdError | GeneralError:
    return context.print_management.mark_as_finished(print_job_id)

@possible_errors(
    error_codes=[
        "INVALID_ID", 
        "PRINT_JOB_ALREADY_FINISHED", 
        "DOUBLE_UNDO", 
        "UNDO_TRANSACTION_FAILED",
        "PAYMENT_METHOD_NEGATIVE_PRICE",
    ]
)
def finalize_prepared_undo_transactions(
    context: GQLContext,
    transaction_ids: List[PreparedUndoTransactionId],
    payment_method_id: Optional[PaymentMethodId],
    print_job_id: Optional[PrintJobId]
) -> FinalizePrintJobTransactions | PaymentMethodNegativePriceError | InvalidIdError | GeneralError:
    with database.connect() as connection:
        new_invoice = False
        try:
            ids = operations.get_accounting_positions_of_prepared_undo_transactions(connection, transaction_ids)
            if len(set(ids)) != 1:
                return GeneralError("MIXED_ACCOUNTING_POSITIONS_IN_UNDO")
            accounting_position_id = ids[0]
            if payment_method_id is None:
                ids = operations.get_payment_methods_of_prepared_undo_transactions(connection, transaction_ids)
                if len(set(ids)) != 1:
                    return GeneralError("MIXED_PAYMENT_METHODS_IN_UNDO")
                payment_method_id = ids[0]


            filtered_ids = operations.filter_unresolved_prepared_undo_statements(connection, transaction_ids)
            if len(transaction_ids) == len(filtered_ids):
                # all given ids are of unresolved prepared statements
                # so we can try to revert the invoice
                invoice = context.print_management.get_invoice(print_job_id)

            if invoice is not None:
                invoice.revert()
                invoice = None
            else:
                # create a new undo-invoice
                invoice = cfg.accounting.cash_register.create_invoice(accounting_position_id, payment_method_id)
                new_invoice = True
                _check_payment_method_can_payout(connection, payment_method_id)

            stmt = (
                select(models.PreparedUndoTransactions.prepared_undo_transaction_id, models.Transactions.undo_data)
                .select_from(models.Transactions)
                .join(models.PreparedUndoTransactions.transaction)
                .where(models.PreparedUndoTransactions.prepared_undo_transaction_id.in_(filtered_ids))
            )
            rows = connection.execute(stmt).all()
            undo_data_mapping = { row.prepared_undo_transaction_id: row.undo_data for row in rows }
            undone_transactions = []
            for transaction_id in transaction_ids:
                transaction = operations.finalize_undo_transaction(connection, transaction_id, undo_data_mapping[transaction_id], payment_method_id, invoice)
                undone_transactions.append(transaction)
            connection.commit()
            if new_invoice:
                invoice.commit()
            return FinalizePrintJobTransactions(undone_transactions, not new_invoice)
        except Exception as e:
            logging.error(e)
            connection.rollback()
            if new_invoice:
                invoice.revert()
            return map_error(e, print_errors)

@possible_errors(
    error_codes=[
        "INVALID_ID", 
        "PRINT_JOB_ALREADY_FINISHED", 
        "DOUBLE_UNDO", 
        "UNDO_TRANSACTION_FAILED",
        "PAYMENT_METHOD_NEGATIVE_PRICE",
    ]
)
def revert_print(
    context: GQLContext,
    print_job_id: PrintJobId,
    payment_method_id: Optional[PaymentMethodId],
) -> FinalizePrintJobTransactions | PaymentMethodNegativePriceError | InvalidIdError | GeneralError:
    with database.connect() as connection:
        new_invoice = False
        try:
            stmt = (
                select(models.Transactions.public_id, models.Transactions.accounting_position_id)
                .select_from(models.PrintJobs)
                .join(models.PrintJobs.transaction)
                .where(models.PrintJobs.print_job_id == print_job_id)
                .distinct()
            )
            trans_data = connection.execute(stmt).all()
            accounting_position_id = trans_data[0].accounting_position_id
            ids = [transaction.public_id for transaction in trans_data]
            
            invoice = context.print_management.get_invoice(print_job_id)

            if invoice is not None:
                invoice.revert()
                invoice = None
            else:
                stmt = (
                    select(models.PrintJobs.print_job_id)
                    .select_from(models.PrintJobs)
                    .where(models.PrintJobs.print_job_id==print_job_id)
                )
                if connection.execute(stmt).one_or_none() is None:
                    raise UserError(InvalidIdError(DataKind.PRINT_JOB, print_job_id))
                # create a new undo-invoice
                invoice = cfg.accounting.cash_register.create_invoice(accounting_position_id, payment_method_id)
                new_invoice = True
                _check_payment_method_can_payout(connection, payment_method_id)

            undone_transactions = []
            logging.error(f"debug: ids: {','.join([str(id) for id in ids])}, rows: {','.join([str(row.public_id) for row in trans_data])}")
            for transaction_id in ids:
                transaction = operations.undo_transaction(connection, invoice, transaction_id, context.actor, payment_method_id)
                undone_transactions.append(transaction)
            connection.commit()
            if new_invoice:
                invoice.commit()
            return FinalizePrintJobTransactions(undone_transactions, not new_invoice)
        except Exception as e:
            logging.error(e)
            connection.rollback()
            if new_invoice:
                invoice.revert()
            return map_error(e, print_errors)

@possible_errors(
    error_codes=["INVALID_ID"]
)
def prepare_documents_for_printing(
    document_ids: List[DocumentId],
) -> List[DocumentId] | InvalidIdError | GeneralError:
    if len(document_ids) == 0:
        return []
    with database.connect() as connection:
        try:
            # check that documents are valid and have associated files
            handler = cfg.files.file_handler
            _check_documents_and_compute_pages(
                connection, document_ids, handler
            )
            connection.commit()
            # print the files
            for id in document_ids:
                logging.info(
                    f"Starting to prepare document id {id} for printing"
                )
                cfg.printing.printer_connection.prepare_document(
                    handler, id
                )
                logging.info(
                    f"Finished preparing document id {id} for printing"
                )
            logging.info("Print job sent")
            return document_ids

        except Exception as e:
            return map_error(e, prepare_print_errors)