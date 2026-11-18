
from typing import List, Optional

from sqlalchemy import func, select  # type: ignore[import]

from squeak_api import database
from squeak_api.accounting import Transaction
from squeak_api.database import (deposits, documents, exam_requests, orders,
                                 transactions, uploads_unified)
from squeak_api.document import Document
from squeak_api.order import Deposit, DocumentUpload, ExamRequest, Order
from squeak_api.scalars import (DepositId, DocumentId, OrderId, RequestId,
                                TransactionId, UploadId)


def documents_by_id(ids: List[DocumentId]) -> List[Optional[Document]]:
    with database.connect() as connection:
        stmt = (
            select(
                documents.c.document_id,
                documents.c.exam_date,
                documents.c.semester,
                documents.c.languages,
                documents.c.public_comment,
                documents.c.internal_comment,
                documents.c.document_type,
                documents.c.file_exists,
                documents.c.num_pages,
                documents.c.published_on,
                documents.c.downloadable,
                documents.c.rating,
                documents.c.last_updated,
                # hstore_to_json is needed to work around
                # an hstore parsing bug in sqlalchemy
                func.hstore_to_json(documents.c.data).label("data"),
            )
            .select_from(documents)
            .where(documents.c.document_id.in_(ids))
        )
        result = connection.execute(stmt)

        mapping = {}
        for row in result:
            mapping[row.document_id] = Document.from_db(row)

    return [mapping.get(id) for id in ids]


def orders_by_id(ids: List[OrderId]) -> List[Optional[Order]]:
    with database.connect() as connection:
        stmt = (
            select(
                orders.c.order_id,
                orders.c.user_identifier,
                orders.c.state,
                orders.c.created,
                orders.c.last_updated,
            )
            .select_from(orders)
            .where(orders.c.order_id.in_(ids))
        )
        result = connection.execute(stmt)

        mapping = {}
        for row in result:
            mapping[row.order_id] = Order.from_db(row)

    return [mapping.get(id) for id in ids]


def deposits_by_id(ids: List[DepositId]) -> List[Optional[Deposit]]:
    with database.connect() as connection:
        stmt = (
            select(
                deposits.c.deposit_id,
                deposits.c.user_identifier,
                deposits.c.created,
                deposits.c.value,
                deposits.c.comment,
            )
            .select_from(deposits)
            .where(deposits.c.deposit_id.in_(ids))
        )
        result = connection.execute(stmt)

        mapping = {}
        for row in result:
            mapping[row.deposit_id] = Deposit.from_db(row)

    return [mapping.get(id) for id in ids]


def uploads_by_id(ids: List[UploadId]) -> List[Optional[DocumentUpload]]:
    with database.connect() as connection:
        stmt = (
            select(
                uploads_unified.c.upload_id,
                uploads_unified.c.user_identifier,
                uploads_unified.c.state,
                uploads_unified.c.created,
                uploads_unified.c.deposit_available,
                uploads_unified.c.reward_available,
                uploads_unified.c.assigned_user,
            )
            .select_from(uploads_unified)
            .where(uploads_unified.c.upload_id.in_(ids))
        )
        result = connection.execute(stmt)

        mapping = {}
        for row in result:
            mapping[row.upload_id] = DocumentUpload.from_db(row)

    return [mapping.get(id) for id in ids]


def exam_requests_by_id(ids: List[RequestId]) -> List[Optional[ExamRequest]]:
    with database.connect() as connection:
        stmt = (
            select(
                exam_requests.c.request_id,
                exam_requests.c.state,
                exam_requests.c.created,
                exam_requests.c.assigned_user,
            )
            .select_from(exam_requests)
            .where(exam_requests.c.request_id.in_(ids))
        )
        result = connection.execute(stmt)

        mapping = {}
        for row in result:
            mapping[row.request_id] = ExamRequest.from_db(row)

    return [mapping.get(id) for id in ids]


def transactions_by_id(
    ids: List[TransactionId]
) -> List[Optional[Transaction]]:
    with database.connect() as connection:
        stmt = (
            select(
                transactions.c.public_id,
                transactions.c.transaction_id,
                transactions.c.value,
                transactions.c.net_value,
                transactions.c.taxes,
                transactions.c.transaction_type,
                transactions.c.user_identifier,
                transactions.c.timestamp,
                transactions.c.undone,
                transactions.c.storno_id,
                transactions.c.username,
                transactions.c.comment
            )
            .select_from(transactions)
            .where(transactions.c.public_id.in_(ids))
        )
        result = connection.execute(stmt).all()

        mapping = {}
        for index, row in enumerate(result):
            print(index)
            mapping[row.public_id] = Transaction.from_db(row)
        print("after mapping")

    return [mapping.get(id) for id in ids]
