"""
Implementation of mutation endpoints related to document uploads.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

import uuid
from typing import Any, Optional
from uuid import UUID

from psycopg2.errors import ForeignKeyViolation  # type: ignore[import]
from sqlalchemy import select, insert  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]
from strawberry.types import Info

from squeak_api import cfg, database, models
from squeak_api.context import GQLContext
from squeak_api.database import (documents, examiners, lectures,
                                 update_if_not_empty, uploads, uploads_unified)
from squeak_api.document import (DocumentType, Preview,
                                 RestrictedDocumentInput,
                                 RestrictedDocumentUpdateInput)
from squeak_api.error import (DataKind, FileTooLargeError, GeneralError,
                              InvalidIdError, MetadataError,
                              StringTooLargeError, UserError, map_error,
                              possible_errors)
from squeak_api.files import PREVIEW
from squeak_api.files.pdf import process_pdf
from squeak_api.metadata import metadata_from_input
from squeak_api.metadata_handling import DocumentBasicData
from squeak_api.order import DocumentUpload, UploadState, UploadStateInput
from squeak_api.scalars import DepositId, DocumentId, Upload, UploadId, CustomerId
from squeak_api.utils.general import get_file_url, new_tmp_path
from squeak_api.utils.typing import check_upload_type

from .common import (FileBackup, check_id_list_is_valid, cleanup_document,
                     delete_document_impl, insert_document_with_file,
                     set_document_is_public, update_document_data_impl,
                     update_document_file_impl)

# define possible errors
upload_errors = (
    InvalidIdError,
    FileTooLargeError,
    MetadataError,
    GeneralError
)
upload_with_tag_errors = (
    InvalidIdError,
    FileTooLargeError,
    StringTooLargeError,
    MetadataError,
    GeneralError
)
update_deposit_errors = (InvalidIdError, GeneralError)
update_tag_errors = (InvalidIdError, StringTooLargeError, GeneralError)
assign_user_errors = (InvalidIdError, GeneralError)
update_state_errors = (InvalidIdError, GeneralError)
delete_errors = (InvalidIdError, GeneralError)
create_preview_errors = (
    InvalidIdError,
    FileTooLargeError,
    MetadataError,
    GeneralError
)


@possible_errors(error_codes=[
    "EMPTY_TAG", "NO_LECTURE_PROVIDED", "NO_EXAMINER_PROVIDED", "INVALID_ID",
    "DUPLICATE_ID", "STRING_TOO_LARGE", "FILE_TOO_LARGE", "PDF_PROCESSING",
    "INVALID_TYPE_FOR_UPLOAD", "INVALID_DOCUMENT_DATA", "INVALID_LANGUAGE",
    "METADATA_MISSING_KEY", "METADATA_INVALID_KEY", "METADATA_TYPE_ERROR",
    "METADATA_TOO_LARGE"
])
def create_upload_for_tag(
    tag: Optional[str],
    data: RestrictedDocumentInput,
    file: Upload,
    customer_id: Optional[CustomerId] = None,
) -> (DocumentUpload | InvalidIdError | FileTooLargeError
      | StringTooLargeError | MetadataError | GeneralError):
    return _create_upload(tag, None, data, file, customer_id)


@possible_errors(error_codes=[
    "NO_LECTURE_PROVIDED", "NO_EXAMINER_PROVIDED", "INVALID_ID",
    "DUPLICATE_ID", "FILE_TOO_LARGE", "PDF_PROCESSING",
    "INVALID_TYPE_FOR_UPLOAD", "INVALID_DOCUMENT_DATA", "INVALID_LANGUAGE",
    "DEPOSIT_ALREADY_REFERENCED", "METADATA_MISSING_KEY",
    "METADATA_INVALID_KEY", "METADATA_TYPE_ERROR", "METADATA_TOO_LARGE"
])
def create_upload_for_deposit(
    deposit: DepositId,
    data: RestrictedDocumentInput,
    file: Upload,
    customer_id: Optional[CustomerId]
) -> (DocumentUpload | InvalidIdError
      | FileTooLargeError | MetadataError | GeneralError):
    # StringTooLargeError is not possible here, but this is rather hard
    # to type statically
    return _create_upload(
        None, deposit, data, file, customer_id
    )  # type: ignore[return-value]


def _create_upload(
    tag: Optional[str],
    deposit: Optional[DepositId],
    data: RestrictedDocumentInput,
    file: Upload,
    customer_id: Optional[CustomerId]
) -> (DocumentUpload | InvalidIdError | FileTooLargeError
      | StringTooLargeError | MetadataError | GeneralError):
    check_upload_type(file, allow_none=False)
    with database.connect() as connection:
        document_id = None
        try:
            _check_type_is_valid_for_upload(data.type)
            document_id = insert_document_with_file(
                connection, data, file.file, cfg.files.max_size_public_upload
            )

            stmt = uploads.insert().values(
                document_id=document_id,
                deposit_id=deposit,
                user_identifier=tag,
                deposit_available=True,
                reward_available=True,
            ).returning(uploads.c.upload_id)
            upload_id = connection.execute(stmt).scalar_one()

            [reward_available] = cfg.rewards.reward_policy.reward_available(
                connection, [upload_id]
            )
            if not reward_available:
                stmt = uploads.update().where(
                    uploads.c.upload_id == upload_id
                ).values(reward_available=False)
                connection.execute(stmt)

            if customer_id is not None:
                stmt = (
                    insert(models.t_customer_own_upload_mapping)
                    .values(upload_id=upload_id, customer_id=customer_id)
                )
                connection.execute(stmt)

            result = _read_upload_from_db(connection, upload_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            cleanup_document(document_id)
            return map_error(e, upload_with_tag_errors)


@possible_errors(error_codes=[
    "NO_LECTURE_PROVIDED", "NO_EXAMINER_PROVIDED", "INVALID_ID",
    "DUPLICATE_ID", "FILE_TOO_LARGE", "PDF_PROCESSING",
    "INVALID_TYPE_FOR_UPLOAD", "INVALID_DOCUMENT_DATA", "INVALID_LANGUAGE",
    "UPLOAD_ALREADY_PUBLISHED", "METADATA_MISSING_KEY",
    "METADATA_INVALID_KEY", "METADATA_TYPE_ERROR", "METADATA_TOO_LARGE"
])
def update_upload_data(
    upload_id: UploadId,
    data: Optional[RestrictedDocumentUpdateInput],
    file: Optional[Upload],
) -> (DocumentUpload | InvalidIdError
      | FileTooLargeError | MetadataError | GeneralError):
    with database.connect() as connection:
        old_files = FileBackup()
        try:
            # load upload data
            stmt = (
                select(documents.c.document_id, documents.c.public)
                .select_from(documents)
                .where(_is_associated_document(upload_id))
            )
            document_row = connection.execute(stmt).one()
            document_id = document_row.document_id
            old_files.set_id(document_id)

            if document_row.public:
                return GeneralError("UPLOAD_ALREADY_PUBLISHED")

            # update state
            stmt = (
                uploads.update()
                .where(uploads.c.upload_id == upload_id)
                .values(state=UploadState.PENDING.to_db_str())
            )
            connection.execute(stmt)

            # update the document
            if data is not None:
                _check_type_is_valid_for_upload(data.type)
                update_document_data_impl(
                    connection, old_files, document_id, data,
                    update_file_if_necessary=(file is None),
                )
            if file is not None:
                # preserve old file for error case
                update_document_file_impl(
                    connection, old_files, document_id, file.file,
                    cfg.files.max_size_public_upload,
                )

            result = _read_upload_from_db(connection, upload_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            old_files.restore()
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
            stmt = (
                uploads.update()
                .where(uploads.c.upload_id == upload_id)
                .values(user_identifier=tag, deposit_id=deposit)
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


@possible_errors(error_codes=["INVALID_ID", "INVALID_CREDENTIALS"])
def assign_user_to_upload(
    upload_id: UploadId, username: Optional[str]
) -> DocumentUpload | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = (
                uploads.update()
                .where(uploads.c.upload_id == upload_id)
                .values(assigned_user=username)
            )
            connection.execute(stmt)
            result = _read_upload_from_db(connection, upload_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.UPLOAD, upload_id)
            return map_error(
                e, assign_user_errors, {NoResultFound: invalid_id}
            )


@possible_errors(error_codes=[
    "INVALID_ID", "DOCUMENT_STILL_REFERENCED", "UPLOAD_ALREADY_PUBLISHED"
])
async def delete_upload(
    info: Info[GQLContext, Any], upload_id: UploadId
) -> DocumentUpload | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            result = _read_upload_from_db(connection, upload_id)
            # load data so that the upload can be returned after deletion
            document = await result.load_eagerly(info.context)

            if document.published_on is not None:
                return GeneralError("UPLOAD_ALREADY_PUBLISHED")
            delete_document_impl(connection, document.id)
            connection.commit()

            # We don't explicitly handle errors at file deletion. In doubt,
            # the file can be garbage collected later.
            cleanup_document(document.id)
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.UPLOAD, upload_id)
            return map_error(e, delete_errors, {
                NoResultFound: invalid_id,
                ForeignKeyViolation: GeneralError("DOCUMENT_STILL_REFERENCED"),
            })


@possible_errors(error_codes=[
    "NO_LECTURE_PROVIDED", "NO_EXAMINER_PROVIDED", "INVALID_ID",
    "DUPLICATE_ID", "FILE_TOO_LARGE", "PDF_PROCESSING", "INVALID_LANGUAGE",
    "METADATA_MISSING_KEY", "METADATA_INVALID_KEY", "METADATA_TYPE_ERROR"
])
def create_preview(
    data: RestrictedDocumentInput,
    file: Upload,
) -> (Preview | InvalidIdError
      | FileTooLargeError | MetadataError | GeneralError):
    with database.connect() as connection:
        try:
            # check that input IDs are valid (necessary since they are not
            # inserted to the database)
            # Note: We don't check that `data` is valid (e.g. containing
            # WrittenExamData for a written type), since this can not affect
            # the generated PDF
            ids = connection.execute(
                select(lectures.c.lecture_id).select_from(lectures)
                .where(lectures.c.lecture_id.in_(data.lecture_ids))
            ).scalars().all()
            check_id_list_is_valid(ids, data.lecture_ids, DataKind.LECTURE)
            if len(ids) == 0:
                return GeneralError("NO_LECTURE_PROVIDED")

            ids = connection.execute(
                select(examiners.c.examiner_id).select_from(examiners)
                .where(examiners.c.examiner_id.in_(data.examiner_ids))
            ).scalars().all()
            check_id_list_is_valid(ids, data.examiner_ids, DataKind.EXAMINER)
            if len(ids) == 0:
                return GeneralError("NO_EXAMINER_PROVIDED")

            # create the preview
            new_id = DocumentId(uuid.uuid4())
            with new_tmp_path() as result, new_tmp_path() as tmp:
                metadata = metadata_from_input(data.type, data.metadata or [])
                process_pdf(
                    file.file, result, tmp, cfg.files.max_size_public_upload,
                    DocumentBasicData.from_document_input(data, metadata),
                )
                cfg.files.file_handler.set_file(new_id, result, PREVIEW)
            return Preview(get_file_url(new_id, PREVIEW))

        except Exception as e:
            return map_error(e, create_preview_errors)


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
            uploads_unified.c.assigned_user,
        )
        .select_from(uploads_unified)
        .where(uploads_unified.c.upload_id == upload_id)
    )
    result = connection.execute(stmt).one()
    return DocumentUpload.from_db(result)
