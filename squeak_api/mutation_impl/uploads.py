"""
Implementation of mutation endpoints related to document uploads.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from strawberry.file_uploads import Upload

from squeak_api import cfg, database
from squeak_api.database import (document_examiner, document_lecture,
                                 documents, insert_if_not_empty, uploads,
                                 uploads_unified)
from squeak_api.document import OralExamState
from squeak_api.error import (FileTooLargeError, GeneralError, InvalidIdError,
                              map_error)
from squeak_api.files.pdf import process_pdf
from squeak_api.order import DocumentUpload, UploadInput
from squeak_api.scalars import DepositId, DocumentId, UploadId
from squeak_api.utils.general import new_tmp_path

# define possible errors
upload_errors = (InvalidIdError, FileTooLargeError, GeneralError)


def create_upload(
    tag: Optional[str],
    deposit: Optional[DepositId],
    data: UploadInput,
    file: Upload,
) -> DocumentUpload | InvalidIdError | FileTooLargeError | GeneralError:
    """
    Note: Using an ASGI server, the runtime type for the Upload scalar is
    `starlette.datastructures.UploadFile` (link_). It has a member `file` which
    is a file-like object and can be passed to functions that expect a file.

    .. _link: https://www.starlette.io/requests/#request-files
    """

    with database.connect() as connection, new_tmp_path() as filepath:
        document_id = None
        try:
            num_pages = process_pdf(file.file, filepath)

            stmt = documents.insert(
                {
                    "exam_date": data.date,
                    "semester": data.semester.to_db_str(),
                    "document_type": data.type.to_db_str(),
                    "file_exists": True,
                    "num_pages": num_pages,
                    "published_on": None,
                    "data": {"oral_state": OralExamState.PENDING.to_db_str()},
                }
            ).returning(documents.c.document_id)
            document_id = connection.execute(stmt).scalar_one()
            insert_if_not_empty(
                connection,
                document_lecture,
                [
                    {"document_id": document_id, "lecture_id": l_id}
                    for l_id in data.lectures
                ],
            )
            insert_if_not_empty(
                connection,
                document_examiner,
                [
                    {"document_id": document_id, "examiner_id": e_id}
                    for e_id in data.examiners
                ],
            )
            stmt = uploads.insert(
                {
                    "document_id": document_id,
                    "deposit_id": deposit,
                    "user_identifier": tag,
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
            return map_error(e, upload_errors)


def _cleanup_document(document_id: Optional[DocumentId]) -> None:
    if document_id:
        cfg.files.file_handler.delete_file(document_id)


def _read_upload_from_db(
    connection: Connection, upload_id: UploadId
) -> DocumentUpload:
    """
    For upload mutations, we can not directly create the result from the
    `uploads` table, as it might reference a deposit. Instead, we query
    the result from `uploads_unified`.
    """

    stmt = (
        select(uploads_unified.c.user_identifier, uploads_unified.c.created)
        .select_from(uploads_unified)
        .where(uploads_unified.c.upload_id == upload_id)
    )
    result = connection.execute(stmt).one()
    return DocumentUpload(upload_id, result.user_identifier, result.created)
