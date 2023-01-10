"""
Implementation of mutation endpoints related to document uploads.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from typing import Any, List, Optional
from uuid import UUID

from sqlalchemy import func, select  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]
from strawberry.file_uploads import Upload

from squeak_api import cfg, database
from squeak_api.database import (document_examiner, document_lecture,
                                 documents, insert_if_not_empty,
                                 update_if_not_empty, uploads, uploads_unified)
from squeak_api.document import (DocumentType, RestrictedDocumentInput,
                                 RestrictedDocumentUpdateInput)
from squeak_api.error import (DataKind, FileTooLargeError, GeneralError,
                              InvalidIdError, StringTooLargeError, UserError,
                              map_error, possible_errors)
from squeak_api.files.pdf import process_pdf
from squeak_api.order import DocumentUpload, UploadState, UploadStateInput
from squeak_api.scalars import (DepositId, DocumentId, ExaminerId, LectureId,
                                UploadId)
from squeak_api.utils.general import new_tmp_path

from .common import delete_by_id, set_document_is_public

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
update_state_errors = (InvalidIdError, GeneralError)


@possible_errors(error_codes=[
    "EMPTY_TAG", "NO_LECTURE_PROVIDED", "NO_EXAMINER_PROVIDED", "INVALID_ID",
    "DUPLICATE_ID", "STRING_TOO_LARGE", "FILE_TOO_LARGE", "PDF_PROCESSING",
    "INVALID_TYPE_FOR_UPLOAD", "INVALID_DOCUMENT_DATA"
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
    "DUPLICATE_ID", "FILE_TOO_LARGE", "PDF_PROCESSING",
    "INVALID_TYPE_FOR_UPLOAD", "INVALID_DOCUMENT_DATA",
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
                connection, document_id, data.lecture_ids, data.examiner_ids
            )
            stmt = uploads.insert(
                {
                    "document_id": document_id,
                    "deposit_id": deposit,
                    "user_identifier": tag,
                    "deposit_available": True,
                    "reward_available": True,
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
    "DUPLICATE_ID", "FILE_TOO_LARGE", "PDF_PROCESSING",
    "INVALID_TYPE_FOR_UPLOAD", "INVALID_DOCUMENT_DATA",
    "UPLOAD_ALREADY_PUBLISHED"
])
def update_upload_data(
    upload_id: UploadId,
    data: Optional[RestrictedDocumentUpdateInput],
    file: Optional[Upload],
) -> DocumentUpload | InvalidIdError | FileTooLargeError | GeneralError:
    with database.connect() as connection, new_tmp_path() as filepath:
        old_file = None
        try:
            # load upload data
            stmt = (
                select(documents.c.document_id, documents.c.published_on)
                .select_from(documents)
                .where(_is_associated_document(upload_id))
            )
            document_row = connection.execute(stmt).one()
            document_id = document_row.document_id
            public = (document_row.published_on is not None)

            if public:
                return GeneralError("UPLOAD_ALREADY_PUBLISHED")

            # update state
            stmt = uploads.update(
                uploads.c.upload_id == upload_id,
                values={"state": UploadState.PENDING.to_db_str()},
            )
            connection.execute(stmt)

            if data is not None:  # update data
                _check_type_is_valid_for_upload(data.type)

                update_if_not_empty(
                    connection, documents,
                    documents.c.document_id == document_id,
                    values=data.to_db(),
                )
                if data.lecture_ids is not None:
                    delete_by_id(connection, document_id, "document_id",
                                 document_lecture)
                if data.examiner_ids is not None:
                    delete_by_id(connection, document_id, "document_id",
                                 document_examiner)
                _insert_document_lectures_and_examiners(
                    connection, document_id,
                    data.lecture_ids or [], data.examiner_ids or [],
                )

            if file is not None:  # update file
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
                # preserve old file for error case
                old_file = cfg.files.file_handler.get_file(document_id).read()
                cfg.files.file_handler.set_file(document_id, filepath)
            result = _read_upload_from_db(connection, upload_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            if old_file is not None:
                cfg.files.file_handler.set_file(document_id, old_file)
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


@possible_errors(error_codes=[
    "INVALID_ID", "LECTURE_NOT_VALIDATED", "EXAMINER_NOT_VALIDATED"
])
def update_upload_state(
    upload_id: UploadId,
    upload_input: UploadStateInput,
    public: Optional[bool]
) -> DocumentUpload | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            document_id = _get_associated_document(connection, upload_id)
            update_if_not_empty(
                connection, uploads,
                uploads.c.upload_id == upload_id,
                values=upload_input.to_db(),
            )
            if public is not None:
                set_document_is_public(connection, document_id, public)

            result = _read_upload_from_db(connection, upload_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.UPLOAD, upload_id)
            return map_error(
                e, update_state_errors, {NoResultFound: invalid_id}
            )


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


def _check_type_is_valid_for_upload(type: Optional[DocumentType]) -> None:
    if type is not None and type not in cfg.documents.allowed_upload_types:
        raise UserError(GeneralError("INVALID_TYPE_FOR_UPLOAD"))


def _get_associated_document(
    connection: Connection, upload_id: UploadId
) -> DocumentId:
    result = connection.execute(
        select(uploads.c.document_id)
        .select_from(uploads)
        .where(uploads.c.upload_id == upload_id)
    ).scalar_one()
    assert isinstance(result, UUID)
    return DocumentId(result)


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
            uploads_unified.c.reward_available,
        )
        .select_from(uploads_unified)
        .where(uploads_unified.c.upload_id == upload_id)
    )
    result = connection.execute(stmt).one()
    return DocumentUpload.from_db(result)
