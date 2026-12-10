"""
Defines functions for lazily loading data of requested fields.
Each of these functions is used to create a DataLoader that can be
used by the corresponding resolver functions.
"""
from typing import Any, Iterable, List, Optional, Sequence, Tuple
from uuid import UUID

from sqlalchemy import func, select, desc  # type: ignore[import]
from sqlalchemy.sql.schema import Table  # type: ignore[import]

from . import database
from .accounting import AccountingPosition, BillingPoint, PaymentMethod, Transaction
from .auth import UserData
from .database import (accounting_positions, billing_points, deposit_lecture,
                       deposits, document_examiner, document_lecture,
                       documents, exam_requests, examiners, faculties,
                       lecture_alias, lectures, order_document, order_examiner,
                       order_lecture, transactions, uploads, users)
from . import models
from .document import (Document, Examiner, Faculty, Lecture,
                       document_from_db_values)
from squeak_api import models
from .order import Deposit
from .information_banner import InformationBannerText
from .scalars import (AccountingPositionId, BillingPointId, DepositId,
                      DocumentId, ExaminerId, LectureId, OrderId, RequestId,
                      UploadId, InformationBannerId, PreparedUndoTransactionId,
                      PrintJobId, CustomerId)
from .utils.general import none_if_empty


def _into_tuples(
    ids: List[UUID], *args: List[Any]
) -> Iterable[Tuple[UUID, Tuple[Any, ...]]]:
    """
    Converts a tuple of lists into an iterable of tuples.
    """
    array_len = len(args[0])
    for i in range(0, array_len):
        vals = []
        for array in args:
            vals.append(array[i])
        yield ids[i], tuple(vals)


def _lecture_list(
    l_ids: List[UUID],
    l_names: List[str],
    l_validated: List[bool],
    l_comments: List[str],
) -> List[Lecture]:
    return [
        Lecture(
            LectureId(l_id),
            l_name,
            valid,
            none_if_empty(comment),
        )
        for l_id, (l_name, valid, comment) in _into_tuples(
            l_ids, l_names, l_validated, l_comments
        )
    ]


def _examiner_list(
    ids: List[UUID],
    names: List[str],
    validated: List[bool],
    prenames: List[str],
    institutes: List[str],
) -> List[Examiner]:
    return [
        Examiner(
            ExaminerId(id),
            name,
            valid,
            none_if_empty(prename),
            none_if_empty(institute),
        )
        for id, (name, valid, prename, institute) in _into_tuples(
            ids, names, validated, prenames, institutes
        )
    ]


async def _load_lectures(
    keys: Sequence[UUID], id_to_lectures: Table, column: str
) -> List[List[Lecture]]:
    with database.connect() as connection:
        stmt = (
            select(
                id_to_lectures.c[column],
                func.array_agg(
                    lectures.c.lecture_id,
                ),
                func.array_agg(
                    lectures.c.name,
                ),
                func.array_agg(
                    lectures.c.validated,
                ),
                func.array_agg(
                    lectures.c.comment,
                ),
            )
            .select_from(
                id_to_lectures.join(
                    lectures,
                    id_to_lectures.c.lecture_id == lectures.c.lecture_id,
                )
            )
            .where(id_to_lectures.c[column].in_(keys))
            .group_by(id_to_lectures.c[column])
        )
        result = connection.execute(stmt)

        mapping = {}
        for d_id, l_ids, l_names, l_validated, l_comments in result:
            current_lectures = _lecture_list(
                l_ids, l_names, l_validated, l_comments
            )
            mapping[d_id] = current_lectures

    return [mapping[id] for id in keys]


async def _load_examiners(
    keys: Sequence[UUID], id_to_examiners: Table, column: str
) -> List[List[Examiner]]:
    with database.connect() as connection:
        stmt = (
            select(
                id_to_examiners.c[column],
                func.array_agg(
                    examiners.c.examiner_id,
                ),
                func.array_agg(
                    examiners.c.name,
                ),
                func.array_agg(
                    examiners.c.validated,
                ),
                func.array_agg(
                    examiners.c.prename,
                ),
                func.array_agg(
                    examiners.c.institute,
                ),
            )
            .select_from(
                id_to_examiners.join(
                    examiners,
                    id_to_examiners.c.examiner_id == examiners.c.examiner_id,
                )
            )
            .where(id_to_examiners.c[column].in_(keys))
            .group_by(id_to_examiners.c[column])
        )
        result = connection.execute(stmt)

        mapping = {}
        for (
            d_id, e_ids, e_names, e_validated, e_prenames, e_institutes
        ) in result:
            current_examiners = _examiner_list(
                e_ids, e_names, e_validated, e_prenames, e_institutes
            )
            mapping[d_id] = current_examiners

    return [mapping[id] for id in keys]


async def _load_associated_document(
    keys: Sequence[UUID], main_table: Table, id_column: str
) -> List[Document]:
    with database.connect() as connection:
        stmt = (
            select(
                main_table.c[id_column],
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
                documents.c.data,
            )
            .select_from(
                main_table.join(
                    documents,
                    main_table.c.document_id == documents.c.document_id,
                )
            )
            .where(main_table.c[id_column].in_(keys))
        )
        result = connection.execute(stmt)

        mapping = {}
        for (
            u_id, d_id, date, semester, language, p_comm, i_comm, d_type,
            f_exists, n_pages, p_on, downloadable, rating, l_updated, data
        ) in result:
            mapping[u_id] = document_from_db_values(
                d_id, date, semester, language, p_comm, i_comm, d_type,
                f_exists, n_pages, p_on, downloadable, rating, l_updated, data
            )

    return [mapping[id] for id in keys]


async def load_lectures_of_document(
    keys: List[DocumentId],
) -> List[List[Lecture]]:
    return await _load_lectures(keys, document_lecture, "document_id")


async def load_examiners_of_document(
    keys: List[DocumentId],
) -> List[List[Examiner]]:
    return await _load_examiners(keys, document_examiner, "document_id")


async def load_aliases_of_lecture(keys: List[LectureId]) -> List[List[str]]:
    with database.connect() as connection:
        stmt = (
            select(
                lecture_alias.c.lecture_id,
                func.array_agg(
                    lecture_alias.c.alias,
                ),
            )
            .select_from(lecture_alias)
            .where(lecture_alias.c.lecture_id.in_(keys))
            .group_by(lecture_alias.c.lecture_id)
        )
        result = connection.execute(stmt)

        mapping = {}
        for l_id, aliases in result:
            mapping[l_id] = aliases

    return [(mapping.get(id) or []) for id in keys]


async def load_faculty_of_lecture(keys: List[LectureId]) -> List[Faculty]:
    with database.connect() as connection:
        stmt = (
            select(
                lectures.c.lecture_id,
                faculties.c.faculty_id,
                faculties.c.name,
            )
            .select_from(
                lectures.join(
                    faculties, lectures.c.faculty_id == faculties.c.faculty_id
                )
            )
            .where(lectures.c.lecture_id.in_(keys))
        )
        result = connection.execute(stmt)

        mapping = {}
        for row in result:
            mapping[row.lecture_id] = Faculty.from_db(row)

    return [mapping[id] for id in keys]


async def load_documents_of_order(keys: List[OrderId]) -> List[List[Document]]:
    with database.connect() as connection:
        stmt = (
            select(
                order_document.c.order_id,
                func.array_agg(documents.c.document_id),
                func.array_agg(documents.c.exam_date),
                func.array_agg(documents.c.semester),
                func.array_agg(documents.c.languages),
                func.array_agg(documents.c.public_comment),
                func.array_agg(documents.c.internal_comment),
                func.array_agg(documents.c.document_type),
                func.array_agg(documents.c.file_exists),
                func.array_agg(documents.c.num_pages),
                func.array_agg(documents.c.published_on),
                func.array_agg(documents.c.downloadable),
                func.array_agg(documents.c.rating),
                func.array_agg(documents.c.last_updated),
                # hstore_to_json is needed to work around
                # an hstore parsing bug in sqlalchemy
                func.array_agg(func.hstore_to_json(documents.c.data)),
            )
            .select_from(
                order_document.join(
                    documents,
                    order_document.c.document_id == documents.c.document_id,
                )
            )
            .where(order_document.c.order_id.in_(keys))
            .group_by(order_document.c.order_id)
        )
        result = connection.execute(stmt)

        mapping = {}
        for (
            o_id, id_list, date_list, semester_list, language_list,
            public_comment_list, internal_comment_list, document_type_list,
            file_list, num_pages_list, published_on_list, downloadable_list,
            rating_list, last_updated_list, data_list
        ) in result:
            mapping[o_id] = [
                document_from_db_values(
                    id, date, semester, language, p_comm, i_comm, d_type,
                    f_exists, n_pages, p_on, downloadable, rating, l_updated,
                    data
                )
                for id, (date, semester, language, p_comm, i_comm, d_type,
                         f_exists, n_pages, p_on, downloadable, rating,
                         l_updated, data)
                in _into_tuples(
                    id_list, date_list, semester_list, language_list,
                    public_comment_list, internal_comment_list,
                    document_type_list, file_list, num_pages_list,
                    published_on_list, downloadable_list, rating_list,
                    last_updated_list, data_list
                )
            ]

    return [mapping[id] for id in keys]


async def load_lectures_of_order(
    keys: List[OrderId],
) -> List[List[Lecture]]:
    return await _load_lectures(keys, order_lecture, "order_id")


async def load_examiners_of_order(
    keys: List[OrderId],
) -> List[List[Examiner]]:
    return await _load_examiners(keys, order_examiner, "order_id")


async def load_lectures_of_deposit(
    keys: List[DepositId],
) -> List[List[Lecture]]:
    return await _load_lectures(keys, deposit_lecture, "deposit_id")


async def load_document_of_upload(keys: List[UploadId]) -> List[Document]:
    return await _load_associated_document(keys, uploads, "upload_id")


async def load_document_of_request(keys: List[RequestId]) -> List[Document]:
    return await _load_associated_document(keys, exam_requests, "request_id")


async def load_deposit_of_upload(
    keys: List[UploadId],
) -> List[Optional[Deposit]]:
    with database.connect() as connection:
        stmt = (
            select(
                uploads.c.upload_id,
                deposits.c.deposit_id,
                deposits.c.user_identifier,
                deposits.c.created,
                deposits.c.value,
                deposits.c.comment,
            )
            .select_from(
                uploads.join(
                    deposits, uploads.c.deposit_id == deposits.c.deposit_id
                )
            )
            .where(uploads.c.upload_id.in_(keys))
        )
        result = connection.execute(stmt)

        mapping = {}
        for row in result:
            mapping[row.upload_id] = Deposit.from_db(row)

    return [mapping.get(id) for id in keys]


async def load_accounting_position_of_transaction(
    keys: List[int],
) -> List[AccountingPosition]:
    with database.connect() as connection:
        stmt = (
            select(
                transactions.c.transaction_id,
                accounting_positions.c.accounting_position_id,
                accounting_positions.c.name,
            )
            .select_from(
                transactions.join(
                    accounting_positions,
                    transactions.c.accounting_position_id
                    == accounting_positions.c.accounting_position_id,
                )
            )
            .where(transactions.c.transaction_id.in_(keys))
        )
        result = connection.execute(stmt)

        mapping = {}
        for row in result:
            mapping[row.transaction_id] = AccountingPosition.from_db(row)

    return [mapping[id] for id in keys]

async def load_accounting_positions_of_prepared_undo_transactions(
    keys: List[PreparedUndoTransactionId],
) -> List[AccountingPosition]:
    with database.connect() as connection:
        stmt = (
            select(
                models.PreparedUndoTransactions.prepared_undo_transaction_id,
                models.AccountingPositions
            )
            .join(models.PreparedUndoTransactions.accounting_position)
            .where(models.PreparedUndoTransactions.prepared_undo_transaction_id.in_(keys))
        )
        result = connection.execute(stmt)

        mapping = {}
        for row in result:
            mapping[row.transaction_id] = AccountingPosition.from_db(row)

    return [mapping[id] for id in keys]

async def load_payment_methods_of_prepared_undo_transactions(
    keys: List[PreparedUndoTransactionId],
) -> List[PaymentMethod]:
    with database.connect() as connection:
        stmt = (
            select(
                models.PreparedUndoTransactions.prepared_undo_transaction_id,
                models.PaymentMethods
            )
            .join(models.PreparedUndoTransactions.payment_method)
            .where(models.PreparedUndoTransactions.prepared_undo_transaction_id.in_(keys))
        )
        result = connection.execute(stmt)

        mapping = {}
        for row in result:
            mapping[row.transaction_id] = PaymentMethod.from_db(row)

    return [mapping[id] for id in keys]

async def calculate_num_documents_and_pages_of_order(
    keys: List[OrderId],
) -> List[Tuple[int, int]]:
    """
    Returns tuples, where each tuple contains the number of documents
    as first entry and the number of pages as second entry.
    """

    with database.connect() as connection:
        stmt = (
            select(
                order_document.c.order_id,
                func.count(),
                func.sum(documents.c.num_pages),
            )
            .select_from(
                order_document.join(
                    documents,
                    order_document.c.document_id == documents.c.document_id,
                )
            )
            .where(order_document.c.order_id.in_(keys))
            .group_by(order_document.c.order_id)
        )
        result = connection.execute(stmt)

        mapping = {}
        for (order_id, count, num_pages) in result:
            mapping[order_id] = (count, num_pages)

    return [mapping[id] for id in keys]


async def load_billing_points_of_accounting_position(
    keys: List[AccountingPositionId]
) -> List[List[BillingPoint]]:
    with database.connect() as connection:
        stmt = (
            select(
                billing_points.c.accounting_position_id,
                func.array_agg(billing_points.c.billing_point_id),
                func.array_agg(billing_points.c.timestamp),
            )
            .select_from(billing_points)
            .where(billing_points.c.accounting_position_id.in_(keys))
            .group_by(billing_points.c.accounting_position_id)
        )
        result = connection.execute(stmt)

        mapping = {}
        for a_id, bp_ids, timestamps in result:
            bp_list = [
                BillingPoint(BillingPointId(bp_id), timestamp)
                for bp_id, (timestamp,) in _into_tuples(bp_ids, timestamps)
            ]
            # we can't sort in the SQL query because of the group by
            mapping[a_id] = sorted(
                bp_list, key=lambda bp: bp.timestamp, reverse=True
            )

    return [(mapping.get(id) or []) for id in keys]

async def load_documents_of_print_job(
    ids: List[PrintJobId]
) -> List[Document]:
    with database.connect() as connection:
        stmt = (
            select(
                models.t_print_job_documents.c.print_job_id,
                func.array_agg(documents.c.document_id),
                func.array_agg(documents.c.exam_date),
                func.array_agg(documents.c.semester),
                func.array_agg(documents.c.languages),
                func.array_agg(documents.c.public_comment),
                func.array_agg(documents.c.internal_comment),
                func.array_agg(documents.c.document_type),
                func.array_agg(documents.c.file_exists),
                func.array_agg(documents.c.num_pages),
                func.array_agg(documents.c.published_on),
                func.array_agg(documents.c.downloadable),
                func.array_agg(documents.c.rating),
                func.array_agg(documents.c.last_updated),
                # hstore_to_json is needed to work around
                # an hstore parsing bug in sqlalchemy
                func.array_agg(func.hstore_to_json(documents.c.data)),
            )
            .select_from(
                models.t_print_job_documents.join(
                    documents,
                    models.t_print_job_documents.c.document_id == documents.c.document_id,
                )
            )
            .where(models.t_print_job_documents.c.print_job_id.in_(ids))
            .group_by(models.t_print_job_documents.c.print_job_id)
        )
        result = connection.execute(stmt)

        mapping = {}
        for (
            o_id, id_list, date_list, semester_list, language_list,
            public_comment_list, internal_comment_list, document_type_list,
            file_list, num_pages_list, published_on_list, downloadable_list,
            rating_list, last_updated_list, data_list
        ) in result:
            mapping[o_id] = [
                document_from_db_values(
                    id, date, semester, language, p_comm, i_comm, d_type,
                    f_exists, n_pages, p_on, downloadable, rating, l_updated,
                    data
                )
                for id, (date, semester, language, p_comm, i_comm, d_type,
                         f_exists, n_pages, p_on, downloadable, rating,
                         l_updated, data)
                in _into_tuples(
                    id_list, date_list, semester_list, language_list,
                    public_comment_list, internal_comment_list,
                    document_type_list, file_list, num_pages_list,
                    published_on_list, downloadable_list, rating_list,
                    last_updated_list, data_list
                )
            ]

    return [mapping[id] for id in ids]

async def load_transactions_of_print_job(
    ids: List[PrintJobId]
) -> List[List[Transaction]]:
    with database.connect() as connection:
        stmt = (
            select(models.t_print_job_transactions.c.print_job_id, models.t_transactions_net_val)
            .select_from(
                models.t_transactions_net_val
                .join(models.t_print_job_transactions, models.t_transactions_net_val.c.transaction_id==models.t_print_job_transactions.c.transaction_id)
            )
            .where(models.t_print_job_transactions.c.print_job_id.in_(ids))
        )
        rows = connection.execute(stmt).all()

        mapping = {}
        for row in rows:
            transaction = Transaction.from_db(row)
            if row.print_job_id not in mapping:
                mapping[row.print_job_id] = []
            mapping[row.print_job_id].append(transaction)

    return list([mapping[id] for id in ids])

async def load_num_pages_of_print_job(
    ids: List[PrintJobId]
) -> List[int]:
    """
    Returns number of pages.
    """
    with database.connect() as connection:
        stmt = (
            select(
                models.t_print_job_documents.c.print_job_id,
                func.sum(documents.c.num_pages),
            )
            .select_from(
                models.t_print_job_documents.join(
                    documents,
                    models.t_print_job_documents.c.document_id == documents.c.document_id,
                )
            )
            .where(models.t_print_job_documents.c.print_job_id.in_(ids))
            .group_by(models.t_print_job_documents.c.print_job_id)
        )
        result = connection.execute(stmt)
        mapping = {}
        for (print_job_id, num_pages) in result:
            mapping[print_job_id] = num_pages

    return [mapping[id] for id in ids]

async def load_user_data_from_username(
    usernames: List[str],
) -> List[UserData]:
    with database.connect() as connection:
        stmt = (
            select(
                users.c.username,
                users.c.display_name,
            )
            .select_from(users)
            .where(users.c.username.in_(usernames))
        )
        result = connection.execute(stmt)

        mapping = {}
        for row in result:
            mapping[row.username] = UserData.from_db(row)

    return [mapping[name] for name in usernames]

async def load_texts_of_information_banner(
    ids: List[InformationBannerId]
) -> List[List[InformationBannerText]]:
    with database.connect() as connection:
        stmt = (
            select(
                models.InformationBannerContent.banner_id,
                func.array_agg(models.InformationBannerContent.language_code),
                func.array_agg(models.InformationBannerContent.content),
                func.array_agg(models.InformationBannerContent.title),
            )
            .where(models.InformationBannerContent.banner_id.in_(ids))
            .group_by(models.InformationBannerContent.banner_id)
        )
        result = connection.execute(stmt).all()
        mapping = {}
        for id, lang_codes, texts, titles in result:
            texts_list = [InformationBannerText(language_code, title, text) for language_code, text, title in zip(lang_codes, texts, titles)]
            # we can't sort in the SQL query because of the group by
            mapping[id] = sorted(
                texts_list, key=lambda text: text.language_code, reverse=True
            )
        return [mapping.get(id) or [] for id in ids]
    
async def load_customer_of_order(order_id: OrderId) -> Optional[CustomerId]:
    with database.connect() as connection:
        stmt = (
            select(
                models.t_customer_order_mapping,
            )
            .where(models.Customers.customer_id == order_id)
            .limit(1)
        )
        return connection.execute(stmt).one_or_none()