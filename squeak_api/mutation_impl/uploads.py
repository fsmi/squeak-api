"""
Implementation of mutation endpoints related to document uploads.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from typing import Any, List, Optional

from sqlalchemy import func, select  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]
from strawberry.file_uploads import Upload

from squeak_api import cfg, database
from squeak_api.database import (document_examiner, document_lecture,
                                 documents, insert_if_not_empty, uploads,
                                 uploads_unified)
from squeak_api.document import DocumentType, RestrictedDocumentInput
from squeak_api.error import (DataKind, FileTooLargeError, GeneralError,
                              InvalidIdError, StringTooLargeError, UserError,
                              map_error, possible_errors)
from squeak_api.files.pdf import process_pdf
from squeak_api.mutation_impl.common import delete_by_id
from squeak_api.order import DocumentUpload
from squeak_api.scalars import (DepositId, DocumentId, ExaminerId, LectureId,
                                UploadId)
from squeak_api.utils.general import new_tmp_path

# define possible errors
upload_errors = (InvalidIdError, FileTooLargeError, GeneralError)
upload_with_tag_errors = (
    InvalidIdError,
    FileTooLargeError,
    StringTooLargeError,
    GeneralError,
)
update_deposit_errors = (InvalidIdError, GeneralError)
update_tag_errors = (InvalidIdError, StringTooLargeError, GeneralError)


@possible_errors(error_codes=[
    "EMPTY_TAG", "NO_LECTURE_PROVIDED", "NO_EXAMINER_PROVIDED", "INVALID_ID",
    "STRING_TOO_LARGE", "FILE_TOO_LARGE", "PDF_PROCESSING",
    "INVALID_TYPE_FOR_UPLOAD"
])
def create_upload_for_tag(
    tag: Optional[str],
    data: RestrictedDocumentInput,
    file: Upload,
) -> (DocumentUpload | InvalidIdError
      | FileTooLargeError | StringTooLargeError | GeneralError):
    return _create_upload(tag, None, data, file)


@possible_errors(error_codes=[
    "NO_LECTURE_PROVIDED", "NO_EXAMINER_PROVIDED", "INVALID_ID",
    "FILE_TOO_LARGE", "PDF_PROCESSING", "INVALID_TYPE_FOR_UPLOAD",
    "DEPOSIT_ALREADY_REFERENCED"
])
def create_upload_for_deposit(
    deposit: DepositId,
    data: RestrictedDocumentInput,
    file: Upload,
) -> DocumentUpload | InvalidIdError | FileTooLargeError | GeneralError:
    # StringTooLargeError is not possible here, but this is rather hard
    # to type statically
    return _create_upload(
        None, deposit, data, file
    )  # type: ignore[return-value]


def _create_upload(
    tag: Optional[str],
    deposit: Optional[DepositId],
    data: RestrictedDocumentInput,
    file: Upload,
) -> (DocumentUpload | InvalidIdError
      | FileTooLargeError | StringTooLargeError | GeneralError):
    """
    Note: Using an ASGI server, the runtime type for the Upload scalar is
    `starlette.datastructures.UploadFile` (link_). It has a member `file` which
    is a file-like object and can be passed to functions that expect a file.

    .. _link: https://www.starlette.io/requests/#request-files
    """

    with database.connect() as connection, new_tmp_path() as filepath:
        document_id = None
        try:
            _check_type_is_valid_for_upload(data.type)
            num_pages = process_pdf(file.file, filepath)

            stmt = documents.insert(
                dict(
                    data.to_db(),
                    file_exists=True,
                    num_pages=num_pages,
                    published_on=None,
                )
            ).returning(documents.c.document_id)
            document_id = connection.execute(stmt).scalar_one()
            _insert_document_lectures_and_examiners(
                connection, document_id, data.lectures, data.examiners
            )
            stmt = uploads.insert(
                {
                    "document_id": document_id,
                    "deposit_id": deposit,
                    "user_identifier": tag,
                    "deposit_available": True,
                }
            ).returning(uploads.c.upload_id)
            upload_id = connection.execute(stmt).scalar_one()
            cfg.files.file_handler.set_file(document_id, filepath)
            result = _read_upload_from_db(connection, upload_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            _cleanup_document(document_id)
            return map_error(e, upload_with_tag_errors)


@possible_errors(error_codes=[
    "NO_LECTURE_PROVIDED", "NO_EXAMINER_PROVIDED", "INVALID_ID",
    "FILE_TOO_LARGE", "PDF_PROCESSING", "INVALID_TYPE_FOR_UPLOAD"
])
def update_upload_data(
    upload_id: UploadId,
    data: Optional[RestrictedDocumentInput],
    file: Optional[Upload],
) -> DocumentUpload | InvalidIdError | FileTooLargeError | GeneralError:
    with database.connect() as connection, new_tmp_path() as filepath:
        document_id = None
        try:
            if data is not None:
                _check_type_is_valid_for_upload(data.type)
                stmt = documents.update(
                    _is_associated_document(upload_id),
                    values=data.to_db(),
                ).returning(documents.c.document_id)
                document_id = connection.execute(stmt).scalar_one()
                delete_by_id(connection, document_id, "document_id",
                             document_lecture, document_examiner)
                _insert_document_lectures_and_examiners(
                    connection, document_id, data.lectures, data.examiners
                )
            elif file is not None:
                stmt = (
                    select(documents.c.document_id)
                    .select_from(documents)
                    .where(_is_associated_document(upload_id))
                )
                document_id = connection.execute(stmt).scalar_one()

            if file is not None:
                assert document_id is not None
                num_pages = process_pdf(file.file, filepath)
                stmt = documents.update(
                    _is_associated_document(upload_id),
                    values={
                        "num_pages": num_pages,
                        "last_updated": func.now(),
                    },
                )
                connection.execute(stmt)
                cfg.files.file_handler.set_file(document_id, filepath)
            result = _read_upload_from_db(connection, upload_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            _cleanup_document(document_id)
            invalid_id = InvalidIdError(DataKind.UPLOAD, upload_id)
            return map_error(e, upload_errors, {NoResultFound: invalid_id})


@possible_errors(error_codes=["EMPTY_TAG", "INVALID_ID", "STRING_TOO_LARGE"])
def update_upload_tag(
    upload_id: UploadId, tag: Optional[str]
) -> DocumentUpload | InvalidIdError | StringTooLargeError | GeneralError:
    return _update_upload_assignment(upload_id, tag, None)


@possible_errors(error_codes=["INVALID_ID", "DEPOSIT_ALREADY_REFERENCED"])
def update_upload_deposit(
    upload_id: UploadId, deposit: DepositId
) -> DocumentUpload | InvalidIdError | GeneralError:
    # StringTooLargeError is not possible here, but this is rather hard
    # to type statically
    return _update_upload_assignment(
        upload_id, None, deposit
    )  # type: ignore[return-value]


def _update_upload_assignment(
    upload_id: UploadId, tag: Optional[str], deposit: Optional[DepositId]
) -> DocumentUpload | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = uploads.update(
                uploads.c.upload_id == upload_id,
                values={"user_identifier": tag, "deposit_id": deposit},
            )
            connection.execute(stmt)
            result = _read_upload_from_db(connection, upload_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.UPLOAD, upload_id)
            return map_error(e, update_tag_errors, {NoResultFound: invalid_id})


def _cleanup_document(document_id: Optional[DocumentId]) -> None:
    if document_id:
        cfg.files.file_handler.delete_file(document_id)


def _insert_document_lectures_and_examiners(
    connection: Connection,
    document_id: DocumentId,
    lectures: List[LectureId],
    examiners: List[ExaminerId],
) -> None:
    insert_if_not_empty(
        connection,
        document_lecture,
        [
            {"document_id": document_id, "lecture_id": l_id}
            for l_id in lectures
        ],
    )
    insert_if_not_empty(
        connection,
        document_examiner,
        [
            {"document_id": document_id, "examiner_id": e_id}
            for e_id in examiners
        ],
    )


def _check_type_is_valid_for_upload(type: DocumentType) -> None:
    if type not in cfg.documents.allowed_upload_types:
        raise UserError(GeneralError("INVALID_TYPE_FOR_UPLOAD"))


def _is_associated_document(upload_id: UploadId) -> Any:
    return documents.c.document_id.in_(
        select(uploads.c.document_id)
        .select_from(uploads)
        .where(uploads.c.upload_id == upload_id)
    )


def _read_upload_from_db(
    connection: Connection, upload_id: UploadId
) -> DocumentUpload:
    """
    For upload mutations, we can not directly create the result from the
    `uploads` table, as it might reference a deposit. Instead, we query
    the result from `uploads_unified`.
    """

    stmt = (
        select(
            uploads_unified.c.upload_id,
            uploads_unified.c.user_identifier,
            uploads_unified.c.state,
            uploads_unified.c.created,
            uploads_unified.c.deposit_available,
        )
        .select_from(uploads_unified)
        .where(uploads_unified.c.upload_id == upload_id)
    )
    result = connection.execute(stmt).one()
    return DocumentUpload.from_db(result)
