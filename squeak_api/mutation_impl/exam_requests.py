"""
Implementation of mutation endpoints related to exam requests.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select, Null  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]

from squeak_api import cfg, database
from squeak_api.database import exam_requests
from squeak_api.document import DocumentInput, DocumentType
from squeak_api.error import (DataKind, FileTooLargeError, GeneralError,
                              InvalidIdError, MetadataError,
                              StringTooLargeError, UserError, map_error,
                              possible_errors)
from squeak_api.order import ExamRequest, RequestState
from squeak_api.scalars import RequestId, Upload
from squeak_api.utils.typing import check_upload_type

from .common import cleanup_document, insert_document_with_file, delete_document_impl

# define possible errors
create_request_errors = (
    InvalidIdError, FileTooLargeError, MetadataError, GeneralError
)
update_request_state_errors = (InvalidIdError,)
assign_user_errors = (InvalidIdError, GeneralError)
delete_request_errors = (InvalidIdError, GeneralError)
archive_exam_request_errors = (InvalidIdError, GeneralError)


@possible_errors(error_codes=[
    "NO_LECTURE_PROVIDED", "NO_EXAMINER_PROVIDED", "INVALID_ID",
    "LECTURE_NOT_VALIDATED", "EXAMINER_NOT_VALIDATED", "DUPLICATE_ID",
    "FILE_TOO_LARGE", "PDF_PROCESSING", "INVALID_DOCUMENT_DATA",
    "NO_FILE_AVAILABLE", "INVALID_TYPE_FOR_EXAM_REQUEST", "INVALID_LANGUAGE",
    "METADATA_MISSING_KEY", "METADATA_INVALID_KEY", "METADATA_TYPE_ERROR",
    "METADATA_TOO_LARGE"
])
def create_exam_request(
    state: RequestState,
    data: DocumentInput,
    file: Optional[Upload],
) -> (ExamRequest | InvalidIdError | FileTooLargeError
      | StringTooLargeError | MetadataError | GeneralError):
    check_upload_type(file)
    with database.connect() as connection:
        document_id = None
        try:
            _check_type_is_valid_for_request(data.type)
            file_io = file.file if file else None
            document_id = insert_document_with_file(
                connection, data, file_io, cfg.files.max_size
            )

            stmt = (
                exam_requests.insert()
                .values(state=state.to_db_str(), document_id=document_id)
                .returning(exam_requests.c.request_id)
            )
            request_id = connection.execute(stmt).scalar_one()
            result = _read_exam_request_from_db(connection, request_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            cleanup_document(document_id)
            return map_error(e, create_request_errors)


@possible_errors(error_codes=["INVALID_ID"])
def update_exam_request_state(
    request_id: RequestId, state: RequestState
) -> ExamRequest | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = (
                exam_requests.update()
                .where(exam_requests.c.request_id == request_id)
                .values(state=state.to_db_str())
            )
            connection.execute(stmt)

            result = _read_exam_request_from_db(connection, request_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.EXAM_REQUEST, request_id)
            return map_error(
                e, update_request_state_errors, {NoResultFound: invalid_id}
            )


@possible_errors(error_codes=["INVALID_ID", "INVALID_CREDENTIALS"])
def assign_user_to_exam_request(
    request_id: RequestId, identifier: Optional[str]
) -> ExamRequest | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = (
                exam_requests.update()
                .where(exam_requests.c.request_id == request_id)
                .values(assigned_user=identifier)
            )
            connection.execute(stmt)
            result = _read_exam_request_from_db(connection, request_id)
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.EXAM_REQUEST, request_id)
            return map_error(
                e, assign_user_errors, {NoResultFound: invalid_id}
            )

@possible_errors(error_codes=["INVALID_ID"])
def delete_exam_request(
        request_id: RequestId
) -> ExamRequest | InvalidIdError | GeneralError:
    with database.connect() as conn:
        try:
            stmt = (
                exam_requests.delete()
                .where(exam_requests.c.request_id == request_id)
                .returning(
                    exam_requests.c.request_id,
                    exam_requests.c.document_id,
                    exam_requests.c.state,
                    exam_requests.c.created,
                    exam_requests.c.assigned_user,
                    exam_requests.c.archived
                )
            )

            result = conn.execute(stmt).one()
            delete_document_impl(conn, result.document_id)
            conn.commit()

            return ExamRequest.from_db(result)

        except Exception as e:
            conn.rollback()
            invalid_id = InvalidIdError(DataKind.EXAM_REQUEST, request_id)
            return map_error(
                e, delete_request_errors, {NoResultFound: invalid_id}
            )

@possible_errors(error_codes=["INVALID_ID"])
def archive_exam_request(
    request_id: RequestId, archived: bool
) -> ExamRequest | InvalidIdError | GeneralError:
    with database.connect() as conn:
        try:
            stmt = (
                exam_requests.update()
                .where(exam_requests.c.request_id == request_id)
                .values(archived=archived)
            )
            conn.execute(stmt)

            result = _read_exam_request_from_db(conn, request_id)
            conn.commit()
            return result

        except Exception as e:
            conn.rollback()
            invalid_id = InvalidIdError(DataKind.EXAM_REQUEST, request_id)
            return map_error(
                e, archive_exam_request_errors, {NoResultFound: invalid_id}
            )


def _check_type_is_valid_for_request(type: DocumentType) -> None:
    if type not in cfg.documents.allowed_exam_request_types:
        raise UserError(GeneralError("INVALID_TYPE_FOR_EXAM_REQUEST"))


def _read_exam_request_from_db(
    connection: Connection, request_id: RequestId
) -> ExamRequest:
    stmt = (
        select(
            exam_requests.c.request_id,
            exam_requests.c.document_id,
            exam_requests.c.state,
            exam_requests.c.created,
            exam_requests.c.assigned_user,
            exam_requests.c.archived,
        )
        .select_from(exam_requests)
        .where(exam_requests.c.request_id == request_id)
    )
    result = connection.execute(stmt).one()
    return ExamRequest.from_db(result)
