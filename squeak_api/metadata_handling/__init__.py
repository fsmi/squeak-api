"""
Providers handling document metadata and generating PDFs from metadata.
"""
from __future__ import annotations

import datetime
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, Union

from squeak_api.document import (DocumentInput, DocumentType,
                                 DocumentUpdateInput, RestrictedDocumentInput,
                                 RestrictedDocumentUpdateInput)
from squeak_api.metadata import Metadata
from squeak_api.metadata_typing import MetaDefinition
from squeak_api.scalars import ExaminerId, LectureId, Semester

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


@dataclass
class DocumentBasicData:
    date: datetime.date
    semester: Semester
    type: DocumentType
    lecture_ids: List[LectureId]
    examiner_ids: List[ExaminerId]
    metadata: Dict[str, Metadata]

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
