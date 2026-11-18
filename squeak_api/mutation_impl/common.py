"""Common functionality shared among multiple different mutation endpoints."""

import logging
from typing import IO, Any, Dict, List, Optional, Union
from uuid import UUID

from sqlalchemy import (Sequence, and_, func, not_,  # type: ignore[import]
                        select)
from sqlalchemy.engine.base import Connection  # type: ignore[import]

from squeak_api import cfg
from squeak_api.database import (Table, document_examiner, document_lecture,
                                 documents, exam_requests, insert_if_not_empty,
                                 update_if_not_empty, uploads)
from squeak_api.document import (Document, DocumentInput, DocumentType,
                                 DocumentUpdateInput, RestrictedDocumentInput,
                                 RestrictedDocumentUpdateInput)
from squeak_api.error import DataKind, GeneralError, InvalidIdError, UserError
from squeak_api.files import ORIGINAL, PROCESSED
from squeak_api.files.pdf import process_pdf, process_pdf_trusted_input
from squeak_api.metadata import (metadata_from_db, metadata_from_input,
                                 metadata_to_db, split_data)
from squeak_api.metadata_handling import DocumentBasicData
from squeak_api.scalars import DocumentId, ExaminerId, Language, LectureId
from squeak_api.utils.general import new_tmp_path


class FileBackup:
    """
    Implements a generic way to store the state of the files of a document at
    the start of an endpoint, allowing to restore the state if an error occurs.
    """

    def __init__(self, document_id: Optional[DocumentId] = None):
        self.document_id = document_id
        self.backups: Dict[str, Optional[bytes]] = {}

    def set_id(self, document_id: DocumentId) -> None:
        assert self.document_id is None
        self.document_id = document_id

    def register_backup_for_suffix(self, suffix: str) -> None:
        assert self.document_id is not None
        if suffix not in self.backups:
            try:
                with cfg.files.file_handler.get_file(
                    self.document_id, suffix
                ) as file:
                    self.backups[suffix] = file.read()
            except FileNotFoundError:
                logging.debug(
                    f"No old file found for document {self.document_id}"
                    f"(suffix='{suffix}')"
                )
                self.backups[suffix] = None

    def register_backup(self) -> None:
        self.register_backup_for_suffix(ORIGINAL)
        self.register_backup_for_suffix(PROCESSED)

    def restore(self) -> None:
        if self.document_id is not None:
            file_handler = cfg.files.file_handler
            for suffix, data in self.backups.items():
                if data is None:
                    file_handler.delete_file(self.document_id, suffix)
                else:
                    file_handler.set_file(self.document_id, data, suffix)
            cfg.printing.printer_connection.document_updated(
                file_handler, self.document_id
            )
            logging.debug(
                f"Successfully restored files of document {self.document_id}"
            )


def check_id_list_is_valid(
    actual: Sequence[UUID], provided: Sequence[UUID], data_kind: DataKind
) -> None:
    if len(actual) < len(provided):
        for id in provided:
            if id not in actual:
                raise UserError(InvalidIdError(data_kind, id))
        raise UserError(GeneralError("DUPLICATE_ID"))


def check_language_is_valid(languages: List[Language]) -> None:
    for lang in languages:
        if lang not in cfg.documents.allowed_languages:
            raise UserError(GeneralError("INVALID_LANGUAGE"))

def delete_by_id(
    connection: Connection,
    id: UUID,
    column_name: str,
    *tables: Table,
) -> None:
    for table in tables:
        connection.execute(table.delete().where(table.c[column_name] == id))


def insert_document_with_file(
    connection: Connection,
    input: Union[DocumentInput, RestrictedDocumentInput],
    file: Optional[IO[bytes]],
    max_file_size: int,
) -> DocumentId:
    with new_tmp_path() as result, new_tmp_path() as original:
        check_language_is_valid(input.languages)
        metadata = metadata_from_input(input.type, input.metadata or [])
        num_pages = 0
        if file:
            num_pages = process_pdf(
                file, result, original, max_file_size,
                DocumentBasicData.from_document_input(input, metadata),
            )

        # insert database row with metadata
        row = input.to_db()
        row["data"] = dict(row.get("data", {}), **metadata_to_db(metadata))

        stmt = documents.insert().values(
            **row, num_pages=num_pages
        ).returning(documents.c.document_id)
        document_id = connection.execute(stmt).scalar_one()
        _insert_document_lectures_and_examiners(
            connection, document_id, input.lecture_ids, input.examiner_ids
        )
        logging.debug(
            f"Created document {document_id} (file exists: {file is not None})"
        )

        if file:
            cfg.files.file_handler.set_file(document_id, result)
            cfg.files.file_handler.set_file(document_id, original, ORIGINAL)
            cfg.printing.printer_connection.document_updated(
                cfg.files.file_handler, document_id
            )        
        assert isinstance(document_id, UUID)
        return DocumentId(document_id)


def update_document_data_impl(
    connection: Connection,
    old_files: FileBackup,
    document_id: DocumentId,
    update: Union[DocumentUpdateInput, RestrictedDocumentUpdateInput],
    update_file_if_necessary: bool = True,
) -> None:
    # compute updated metadata
    # Note that we explicitly preserve metadata when changing the document
    # type (even if keys are not defined for the new type). This might be
    # useful to avoid that users have to re-enter the data.
    old_row = _read_document_row(connection, document_id)
    old_data, metadata = split_data(old_row.data)
    type = update.type or DocumentType.from_db_str(old_row.document_type)
    if update.delete_old_metadata:
        logging.debug(f"Replacing metadata of document {document_id}")
        metadata = {}
    metadata.update(metadata_to_db(metadata_from_input(
        type, update.metadata or [], require_all_keys=False
    )))
    # check that the resulting metadata is valid
    metadata_parsed = metadata_from_db(
        document_id, type, metadata,
        allow_empty=cfg.documents.metadata_opt_out_allowed,
    )
    # check that the languages are valid
    if update.languages is not None:
        check_language_is_valid(update.languages)
    # construct the row
    new_row = update.to_db()
    new_row["data"] = dict(**new_row.get("data", old_data), **metadata)

    if update_file_if_necessary and old_row.file_exists:
        # if necessary, create a new file
        basic_data = DocumentBasicData.from_document(
            connection, Document.from_db(old_row)
        )
        if cfg.documents.metadata_handler.should_update_pdf(
            basic_data, update
        ):
            logging.debug(f"Creating new PDF for document {document_id}")
            basic_data = basic_data.apply_update(update, metadata_parsed)
            with (
                new_tmp_path() as result,
                cfg.files.file_handler.get_file(document_id, ORIGINAL) as file,
            ):
                num_pages = process_pdf_trusted_input(file, result, basic_data)
                old_files.register_backup_for_suffix(PROCESSED)
                cfg.files.file_handler.set_file(document_id, result)
                cfg.printing.printer_connection.document_updated(
                    cfg.files.file_handler, document_id
                )
                new_row["num_pages"] = num_pages
                new_row["last_updated"] = func.now()

    # apply update
    logging.debug(f"Updating core data of document {document_id}")
    update_if_not_empty(
        connection, documents,
        documents.c.document_id == document_id,
        values=new_row,
    )
    if update.lecture_ids is not None:
        delete_by_id(connection, document_id, "document_id", document_lecture)
    if update.examiner_ids is not None:
        delete_by_id(connection, document_id, "document_id", document_examiner)
    _insert_document_lectures_and_examiners(
        connection, document_id,
        update.lecture_ids or [], update.examiner_ids or [],
    )


def update_document_file_impl(
    connection: Connection,
    old_files: FileBackup,
    document_id: DocumentId,
    file: Optional[IO[bytes]],
    max_file_size: int,
) -> None:
    file_handler = cfg.files.file_handler
    if file is not None:
        logging.debug(f"Set new file for document {document_id}")
        with new_tmp_path() as result, new_tmp_path() as original:
            doc = _read_document_from_db(connection, document_id)
            num_pages = process_pdf(
                file, result, original, max_file_size,
                DocumentBasicData.from_document(connection, doc),
            )
            stmt = documents.update().where(
                documents.c.document_id == document_id
            ).values(
                num_pages=num_pages, last_updated=func.now()
            )
            connection.execute(stmt)
            old_files.register_backup()
            file_handler.set_file(document_id, result)
            file_handler.set_file(document_id, original, ORIGINAL)
    else:
        logging.debug(f"Delete file for document {document_id}")
        stmt = (
            documents.update()
            .where(documents.c.document_id == document_id)
            .values(num_pages=0)
        )
        connection.execute(stmt)
        old_files.register_backup()
        file_handler.delete_file(document_id)
        file_handler.delete_file(document_id, ORIGINAL)

    cfg.printing.printer_connection.document_updated(file_handler, document_id)


def delete_document_impl(
    connection: Connection, document_id: DocumentId
) -> None:
    connection.execute(uploads.delete().where(
        uploads.c.document_id == document_id
    ))
    connection.execute(exam_requests.delete().where(
        exam_requests.c.document_id == document_id
    ))
    connection.execute(document_lecture.delete().where(
        document_lecture.c.document_id == document_id
    ))
    connection.execute(document_examiner.delete().where(
        document_examiner.c.document_id == document_id
    ))
    connection.execute(documents.delete().where(
        documents.c.document_id == document_id
    ))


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


def set_document_is_public(
    connection: Connection, document_id: DocumentId, public: bool
) -> None:
    if public:
        logging.debug(f"Publish document {document_id}")
        update_if_not_empty(
            connection, documents,
            and_(
                documents.c.document_id == document_id,
                not_(documents.c.public),
            ),
            values={"published_on": func.now()},
        )
    else:
        logging.debug(f"Unpublish document {document_id}")
        update_if_not_empty(
            connection, documents,
            documents.c.document_id == document_id,
            values={"published_on": None},
        )


def cleanup_document(document_id: Optional[DocumentId]) -> None:
    if document_id:
        cfg.files.file_handler.delete_file(document_id)
        cfg.files.file_handler.delete_file(document_id, ORIGINAL)
        cfg.printing.printer_connection.document_updated(
            cfg.files.file_handler, document_id
        )


def _read_document_from_db(
    connection: Connection, document_id: DocumentId
) -> Document:
    return Document.from_db(_read_document_row(connection, document_id))


def _read_document_row(
    connection: Connection, document_id: DocumentId
) -> Any:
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
            documents.c.data,
        )
        .select_from(documents)
        .where(documents.c.document_id == document_id)
    )
    return connection.execute(stmt).one()
