"""
Providers handling document metadata and generating PDFs from metadata.
"""
from __future__ import annotations

import datetime
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, Union

from sqlalchemy import select  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]

from squeak_api.database import (document_examiner, document_lecture,
                                 examiners, lectures)
from squeak_api.document import (Document, DocumentInput, DocumentType,
                                 DocumentUpdateInput, RestrictedDocumentInput,
                                 RestrictedDocumentUpdateInput)
from squeak_api.metadata import Metadata
from squeak_api.metadata_typing import MetaDefinition
from squeak_api.scalars import DocumentId, ExaminerId, LectureId, Semester

UpdateInput = Union[DocumentUpdateInput, RestrictedDocumentUpdateInput]


class MetadataHandler(ABC):
    """
    Abstract base class for handling document metadata.
    """

    @abstractmethod
    def __init__(self, config: Dict[str, str]):
        """
        The __init__ function is passed the [documents] section of the config.
        """
        pass

    @abstractmethod
    def parameter_definitions(
        self
    ) -> Dict[DocumentType, List[MetaDefinition]]:
        """
        Return the metadata parameter definitions for different document types.
        If types are missing in the dict, this means that no metadata is
        accepted for these document types.
        """
        pass

    @abstractmethod
    def should_generate_pdf(self, data: DocumentBasicData) -> bool:
        """Whether a PDF should be generated from the metadata of the input."""
        pass

    @abstractmethod
    def should_update_pdf(
        self, old_data: DocumentBasicData, update: UpdateInput
    ) -> bool:
        """Whether the PDF should be updated."""
        pass

    @abstractmethod
    def generate_pdf_from_metadata(
        self,
        data: DocumentBasicData,
        output_path: str,
    ) -> None:
        """
        Generates a PDF from the metadata which is then prepended to the
        uploaded file.
        """
        pass


def _get_lectures_of_document(
    connection: Connection, document_id: DocumentId
) -> List[LectureId]:
    result = connection.execute(
        select(lectures.c.lecture_id)
        .select_from(
            lectures.join(
                document_lecture,
                lectures.c.lecture_id == document_lecture.c.lecture_id,
            )
        )
        .where(document_lecture.c.document_id == document_id)
    ).scalars().all()
    assert isinstance(result, list)
    return result


def _get_examiners_of_document(
    connection: Connection, document_id: DocumentId
) -> List[ExaminerId]:
    result = connection.execute(
        select(examiners.c.examiner_id)
        .select_from(
            examiners.join(
                document_examiner,
                examiners.c.examiner_id == document_examiner.c.examiner_id,
            )
        )
        .where(document_examiner.c.document_id == document_id)
    ).scalars().all()
    assert isinstance(result, list)
    return result


@dataclass
class DocumentBasicData:
    date: datetime.date
    semester: Semester
    type: DocumentType
    lecture_ids: List[LectureId]
    examiner_ids: List[ExaminerId]
    metadata: Dict[str, Metadata]

    def apply_update(
        self, update: UpdateInput, metadata: Dict[str, Metadata]
    ) -> DocumentBasicData:
        return DocumentBasicData(
            update.date or self.date,
            update.semester or self.semester,
            update.type or self.type,
            update.lecture_ids or self.lecture_ids,
            update.examiner_ids or self.examiner_ids,
            metadata,
        )

    @staticmethod
    def from_document_input(
        input: Union[DocumentInput, RestrictedDocumentInput],
        metadata: Dict[str, Metadata],
    ) -> DocumentBasicData:
        return DocumentBasicData(
            input.date,
            input.semester,
            input.type,
            input.lecture_ids,
            input.examiner_ids,
            metadata,
        )

    @staticmethod
    def from_document(conn: Connection, doc: Document) -> DocumentBasicData:
        return DocumentBasicData(
            doc.date,
            doc.semester,
            doc.type(),  # type: ignore
            # we could also use the data loaders here, but since they open a
            # new database connection (and thus transaction) this would
            # potentially lead to incoherent data
            _get_lectures_of_document(conn, doc.id),
            _get_examiners_of_document(conn, doc.id),
            doc.metadata,
        )
