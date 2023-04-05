"""
Implementation of mutation endpoints related to core data,
i.e. documents, lectures and examiners.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from typing import Any, List, Optional

from psycopg2.errors import ForeignKeyViolation  # type: ignore[import]
from sqlalchemy import not_, select  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]
from strawberry.file_uploads import Upload
from strawberry.types import Info

from squeak_api import cfg, database
from squeak_api.context import GQLContext
from squeak_api.database import (documents, examiners, insert_if_not_empty,
                                 lecture_alias, lectures, order_document,
                                 orders, update_if_not_empty)
from squeak_api.document import (Document, DocumentInput, DocumentUpdateInput,
                                 Examiner, ExaminerInput, ExaminerUpdateInput,
                                 Lecture, LectureInput, LectureUpdateInput)
from squeak_api.error import (DataKind, FileTooLargeError, GeneralError,
                              InvalidIdError, MetadataError,
                              StringTooLargeError, map_error, possible_errors)
from squeak_api.scalars import DocumentId, ExaminerId, LectureId
from squeak_api.utils.typing import check_upload_type

from .common import (FileBackup, cleanup_document, delete_document_impl,
                     insert_document_with_file, set_document_is_public,
                     update_document_data_impl, update_document_file_impl)

# define possible errors
lecture_errors = (InvalidIdError, GeneralError, StringTooLargeError)
delete_lecture_errors = (InvalidIdError, GeneralError)
create_examiner_errors = (GeneralError, StringTooLargeError)
update_examiner_errors = (
    InvalidIdError,
    GeneralError,
    StringTooLargeError,
)
delete_examiner_errors = (InvalidIdError, GeneralError)
validate_errors = (InvalidIdError,)
create_document_errors = (
    InvalidIdError,
    FileTooLargeError,
    MetadataError,
    GeneralError,
)
update_document_data_errors = (
    InvalidIdError,
    GeneralError,
)
update_document_file_errors = (
    InvalidIdError,
    FileTooLargeError,
    GeneralError,
)
delete_document_errors = (InvalidIdError, GeneralError)


@possible_errors(error_codes=[
    "EMPTY_NAME", "STRING_TOO_LARGE", "DUPLICATE_NAME", "INVALID_ID"
])
def create_lecture(
    data: LectureInput,
    validated: bool,
) -> Lecture | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = (
                lectures.insert()
                .values(**data.to_db(), validated=validated)
                .returning(
                    lectures.c.lecture_id,
                    lectures.c.name,
                    lectures.c.validated,
                    lectures.c.comment,
                )
            )
            result = Lecture.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, lecture_errors)


@possible_errors(error_codes=[
    "EMPTY_NAME", "STRING_TOO_LARGE", "DUPLICATE_NAME", "INVALID_ID"
])
def update_lecture(
    lecture_id: LectureId,
    data: LectureUpdateInput,
) -> Lecture | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            update_if_not_empty(
                connection, lectures,
                lectures.c.lecture_id == lecture_id, data.to_db(),
            )
            result = _read_lecture_from_db(connection, lecture_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.LECTURE, lecture_id)
            return map_error(e, lecture_errors, {NoResultFound: invalid_id})


@possible_errors(error_codes=[
    "EMPTY_NAME", "STRING_TOO_LARGE", "DUPLICATE_NAME", "INVALID_ID"
])
def update_lecture_aliases(
    lecture_id: LectureId,
    aliases: List[str],
    remove_existing: bool,
) -> Lecture | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            if remove_existing:
                connection.execute(
                    lecture_alias.delete().where(
                        lecture_alias.c.lecture_id == lecture_id
                    )
                )

            insert_if_not_empty(
                connection,
                lecture_alias,
                [
                    {"lecture_id": lecture_id, "alias": alias}
                    for alias in aliases
                ],
            )
            result = _read_lecture_from_db(connection, lecture_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.LECTURE, lecture_id)
            return map_error(e, lecture_errors, {NoResultFound: invalid_id})


@possible_errors(error_codes=["INVALID_ID"])
def validate_lecture(lecture_id: LectureId) -> Lecture | InvalidIdError:
    with database.connect() as connection:
        try:
            stmt = (
                lectures.update()
                .where(lectures.c.lecture_id == lecture_id)
                .values(validated=True)
                .returning(
                    lectures.c.lecture_id,
                    lectures.c.name,
                    lectures.c.validated,
                    lectures.c.comment,
                )
            )
            result = Lecture.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except NoResultFound:
            connection.rollback()
            return InvalidIdError(DataKind.LECTURE, lecture_id)


@possible_errors(error_codes=["INVALID_ID", "LECTURE_STILL_REFERENCED"])
async def delete_lecture(
    info: Info[GQLContext, Any], lecture_id: LectureId
) -> Lecture | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            result = _read_lecture_from_db(connection, lecture_id)
            # load data so that lecture can be returned after deletion
            await result.load_eagerly(info.context)

            connection.execute(lecture_alias.delete().where(
                lecture_alias.c.lecture_id == lecture_id
            ))
            connection.execute(lectures.delete().where(
                lectures.c.lecture_id == lecture_id
            ))
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.LECTURE, lecture_id)
            return map_error(e, delete_lecture_errors, {
                NoResultFound: invalid_id,
                ForeignKeyViolation: GeneralError("LECTURE_STILL_REFERENCED"),
            })


@possible_errors(
    error_codes=["EMPTY_NAME", "STRING_TOO_LARGE", "DUPLICATE_NAME"]
)
def create_examiner(
    data: ExaminerInput,
    validated: bool,
) -> Examiner | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = (
                examiners.insert()
                .values(**data.to_db(), validated=validated)
                .returning(
                    examiners.c.examiner_id,
                    examiners.c.name,
                    examiners.c.validated,
                    examiners.c.prename,
                    examiners.c.institute,
                )
            )
            result = Examiner.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, create_examiner_errors)


@possible_errors(error_codes=[
    "EMPTY_NAME", "STRING_TOO_LARGE", "DUPLICATE_NAME", "INVALID_ID"
])
def update_examiner(
    examiner_id: ExaminerId,
    data: ExaminerUpdateInput,
) -> Examiner | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            update_if_not_empty(
                connection, examiners,
                examiners.c.examiner_id == examiner_id, data.to_db(),
            )
            result = _read_examiner_from_db(connection, examiner_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.EXAMINER, examiner_id)
            return map_error(
                e, update_examiner_errors, {NoResultFound: invalid_id}
            )


@possible_errors(error_codes=["INVALID_ID"])
def validate_examiner(examiner_id: ExaminerId) -> Examiner | InvalidIdError:
    with database.connect() as connection:
        try:
            stmt = (
                examiners.update()
                .where(examiners.c.examiner_id == examiner_id)
                .values(validated=True)
                .returning(
                    examiners.c.examiner_id,
                    examiners.c.name,
                    examiners.c.validated,
                    examiners.c.prename,
                    examiners.c.institute,
                )
            )
            result = Examiner.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except NoResultFound:
            connection.rollback()
            return InvalidIdError(DataKind.EXAMINER, examiner_id)


@possible_errors(error_codes=["INVALID_ID", "EXAMINER_STILL_REFERENCED"])
async def delete_examiner(
    info: Info[GQLContext, Any], examiner_id: ExaminerId
) -> Examiner | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            result = _read_examiner_from_db(connection, examiner_id)
            # load data so that examiner can be returned after deletion
            await result.load_eagerly(info.context)

            connection.execute(examiners.delete().where(
                examiners.c.examiner_id == examiner_id
            ))
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.EXAMINER, examiner_id)
            return map_error(e, delete_examiner_errors, {
                NoResultFound: invalid_id,
                ForeignKeyViolation: GeneralError("EXAMINER_STILL_REFERENCED"),
            })


@possible_errors(error_codes=[
    "NO_LECTURE_PROVIDED", "NO_EXAMINER_PROVIDED", "INVALID_ID",
    "LECTURE_NOT_VALIDATED", "EXAMINER_NOT_VALIDATED", "DUPLICATE_ID",
    "FILE_TOO_LARGE", "PDF_PROCESSING", "INVALID_DOCUMENT_DATA",
    "NO_FILE_AVAILABLE", "METADATA_MISSING_KEY", "METADATA_INVALID_KEY",
    "METADATA_TYPE_ERROR", "METADATA_TOO_LARGE"
])
def create_document(
    data: DocumentInput, file: Optional[Upload]
) -> (Document | InvalidIdError
      | FileTooLargeError | MetadataError | GeneralError):
    """
    Note: Using an ASGI server, the runtime type for the Upload scalar is
    `starlette.datastructures.UploadFile` (link_). It has a member `file` which
    is a file-like object and can be passed to functions that expect a file.

    .. _link: https://www.starlette.io/requests/#request-files
    """

    check_upload_type(file)
    with database.connect() as connection:
        document_id = None
        try:
            file_io = file.file if file else None
            document_id = insert_document_with_file(
                connection, data, file_io, cfg.files.max_size
            )
            result = _read_document_from_db(connection, document_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            cleanup_document(document_id)
            return map_error(e, create_document_errors)


@possible_errors(error_codes=[
    "NO_LECTURE_PROVIDED", "NO_EXAMINER_PROVIDED", "INVALID_ID",
    "DUPLICATE_ID", "INVALID_DOCUMENT_DATA", "NO_FILE_AVAILABLE",
    "LECTURE_NOT_VALIDATED", "EXAMINER_NOT_VALIDATED"
])
def update_document_data(
    document_id: DocumentId, data: DocumentUpdateInput
) -> Document | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            update_document_data_impl(connection, document_id, data)
            if data.public is not None:
                set_document_is_public(connection, document_id, data.public)
            result = _read_document_from_db(connection, document_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.DOCUMENT, document_id)
            return map_error(
                e, update_document_data_errors, {NoResultFound: invalid_id}
            )


@possible_errors(error_codes=[
    "INVALID_ID", "FILE_TOO_LARGE", "PDF_PROCESSING", "NO_FILE_AVAILABLE"
])
def update_document_file(
    document_id: DocumentId, file: Optional[Upload],
) -> Document | InvalidIdError | FileTooLargeError | GeneralError:
    check_upload_type(file)
    with database.connect() as connection:
        old_files = FileBackup(document_id)
        try:
            file_io = file.file if file else None
            update_document_file_impl(
                connection, old_files, document_id, file_io, cfg.files.max_size
            )
            result = _read_document_from_db(connection, document_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            old_files.restore()
            invalid_id = InvalidIdError(DataKind.DOCUMENT, document_id)
            return map_error(
                e, update_document_file_errors, {NoResultFound: invalid_id}
            )


@possible_errors(error_codes=["INVALID_ID", "DOCUMENT_STILL_REFERENCED"])
async def delete_document(
    info: Info[GQLContext, Any],
    document_id: DocumentId,
    delete_from_orders: bool,
) -> Document | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            result = _read_document_from_db(connection, document_id)
            # load data so that the document can be returned after deletion
            await result.load_eagerly(info.context)

            if delete_from_orders:
                connection.execute(order_document.delete().where(
                    order_document.c.document_id == document_id
                ))
                # delete orders that only contained the deleted document
                non_empty_orders = select(
                    order_document.c.order_id
                ).select_from(order_document)
                connection.execute(orders.delete().where(
                    not_(orders.c.order_id.in_(non_empty_orders))
                ))

            delete_document_impl(connection, document_id)
            connection.commit()

            # We don't explicitly handle errors at file deletion. In doubt,
            # the file can be garbage collected later.
            cleanup_document(document_id)
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.DOCUMENT, document_id)
            return map_error(e, delete_document_errors, {
                NoResultFound: invalid_id,
                ForeignKeyViolation: GeneralError("DOCUMENT_STILL_REFERENCED"),
            })


def _read_lecture_from_db(
    connection: Connection, lecture_id: LectureId
) -> Lecture:
    stmt = (
        select(
            lectures.c.lecture_id,
            lectures.c.name,
            lectures.c.validated,
            lectures.c.comment,
        )
        .select_from(lectures)
        .where(lectures.c.lecture_id == lecture_id)
    )
    return Lecture.from_db(connection.execute(stmt).one())


def _read_examiner_from_db(
    connection: Connection, examiner_id: ExaminerId
) -> Examiner:
    stmt = (
        select(
            examiners.c.examiner_id,
            examiners.c.name,
            examiners.c.validated,
            examiners.c.prename,
            examiners.c.institute,
        )
        .select_from(examiners)
        .where(examiners.c.examiner_id == examiner_id)
    )
    return Examiner.from_db(connection.execute(stmt).one())


def _read_document_from_db(
    connection: Connection, document_id: DocumentId
) -> Document:
    stmt = (
        select(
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
        .select_from(documents)
        .where(documents.c.document_id == document_id)
    )
    result = connection.execute(stmt).one()
    return Document.from_db(result)
