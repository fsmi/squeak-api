"""
Defines functions for lazily loading data of requested fields.
Each of these functions is used to create a DataLoader that can be
used by the corresponding resolver functions.
"""
import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from uuid import UUID

from sqlalchemy import func, select  # type: ignore[import]
from sqlalchemy.sql.schema import Table  # type: ignore[import]

from . import (DepositId, DocumentId, Examiner, ExaminerId, Faculty, FacultyId,
               Lecture, LectureId, OrderId, RequestId, Semester, UploadId,
               database)
from .database import (deposit_lecture, deposits, document_examiner,
                       document_lecture, documents, exam_requests, examiners,
                       faculties, lecture_alias, lectures, order_document,
                       order_examiner, order_lecture, uploads)
from .document import (Document, OralExam, OralExamType, Rating, SolutionType,
                       WrittenExam, WrittenExamType)
from .order import Deposit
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


def document_from_db_values(
    id: UUID,
    date: datetime.date,
    semester: str,
    public_comment: str,
    internal_comment: str,
    document_type: str,
    file_exists: bool,
    num_pages: int,
    published_on: Optional[datetime.datetime],
    downloadable: bool,
    rating: str,
    last_updated: datetime.datetime,
    data: Dict[str, str],
) -> Document:
    semester_val = Semester.from_db_str(semester)
    public_comment_val = none_if_empty(public_comment)
    internal_comment_val = none_if_empty(internal_comment)
    num_pages_val = None
    if num_pages > 0:
        num_pages_val = num_pages
    published_on_val = None
    if published_on:
        published_on_val = published_on.date()
    rating_val = Rating.from_db_str(rating)

    if document_type in ["written", "written_mock"]:
        return WrittenExam(
            DocumentId(id),
            date,
            semester_val,
            public_comment_val,
            internal_comment_val,
            file_exists,
            num_pages_val,
            published_on_val,
            downloadable,
            rating_val,
            last_updated,
            WrittenExamType.from_db_str(document_type),
            SolutionType.from_db_str(data["solution"]),
        )
    else:
        assert document_type in ["oral", "oral_reexam"]
        return OralExam(
            DocumentId(id),
            date,
            semester_val,
            public_comment_val,
            internal_comment_val,
            file_exists,
            num_pages_val,
            published_on_val,
            downloadable,
            rating_val,
            last_updated,
            OralExamType.from_db_str(document_type),
        )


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
            u_id, d_id, date, semester, p_comm, i_comm, d_type, f_exists,
            n_pages, p_on, downloadable, rating, l_updated, data
        ) in result:
            mapping[u_id] = document_from_db_values(
                d_id, date, semester, p_comm, i_comm, d_type, f_exists,
                n_pages, p_on, downloadable, rating, l_updated, data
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
        for l_id, f_id, f_name in result:
            mapping[l_id] = Faculty(FacultyId(f_id), f_name)

    return [mapping[id] for id in keys]


async def load_documents_of_order(keys: List[OrderId]) -> List[List[Document]]:
    with database.connect() as connection:
        stmt = (
            select(
                order_document.c.order_id,
                func.array_agg(documents.c.document_id),
                func.array_agg(documents.c.exam_date),
                func.array_agg(documents.c.semester),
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
            o_id, id_list, date_list, semester_list, public_comment_list,
            internal_comment_list, document_type_list, file_list,
            num_pages_list, published_on_list, downloadable_list,
            rating_list, last_updated_list, data_list
        ) in result:
            mapping[o_id] = [
                document_from_db_values(
                    id, date, semester, p_comm, i_comm, d_type, f_exists,
                    n_pages, p_on, downloadable, rating, l_updated, data
                )
                for id, (date, semester, p_comm, i_comm, d_type, f_exists,
                         n_pages, p_on, downloadable, rating, l_updated, data)
                in _into_tuples(
                    id_list, date_list, semester_list, public_comment_list,
                    internal_comment_list, document_type_list, file_list,
                    num_pages_list, published_on_list, downloadable_list,
                    rating_list, last_updated_list, data_list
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
