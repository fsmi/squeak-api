"""Common functionality shared among multiple different mutation endpoints."""

from typing import IO, Dict, List, Optional, Union
from uuid import UUID

from sqlalchemy import (Sequence, and_, func, not_,  # type: ignore[import]
                        select)
from sqlalchemy.engine.base import Connection  # type: ignore[import]

from squeak_api import cfg
from squeak_api.database import (Table, document_examiner, document_lecture,
                                 documents, exam_requests, insert_if_not_empty,
                                 update_if_not_empty, uploads)
from squeak_api.document import (Document, DocumentInput, DocumentUpdateInput,
                                 RestrictedDocumentInput,
                                 RestrictedDocumentUpdateInput)
from squeak_api.error import DataKind, GeneralError, InvalidIdError, UserError
from squeak_api.files import ORIGINAL, PROCESSED
from squeak_api.files.pdf import process_pdf
from squeak_api.metadata import metadata_from_input, metadata_to_db
from squeak_api.metadata_handling import DocumentBasicData
from squeak_api.scalars import DocumentId, ExaminerId, LectureId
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


def check_id_list_is_valid(
    actual: Sequence[UUID], provided: Sequence[UUID], data_kind: DataKind
) -> None:
    if len(actual) < len(provided):
        for id in provided:
            if id not in actual:
                raise UserError(InvalidIdError(data_kind, id))
        raise UserError(GeneralError("DUPLICATE_ID"))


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
    document_id: DocumentId,
    data: Union[DocumentUpdateInput, RestrictedDocumentUpdateInput],
) -> None:
    update_if_not_empty(
        connection, documents,
        documents.c.document_id == document_id,
        values=data.to_db(),
    )
    if data.lecture_ids is not None:
        delete_by_id(connection, document_id, "document_id", document_lecture)
    if data.examiner_ids is not None:
        delete_by_id(connection, document_id, "document_id", document_examiner)
    _insert_document_lectures_and_examiners(
        connection, document_id,
        data.lecture_ids or [], data.examiner_ids or [],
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
        update_if_not_empty(
            connection, documents,
            and_(
                documents.c.document_id == document_id,
                not_(documents.c.public),
            ),
            values={"published_on": func.now()},
        )
    else:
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
