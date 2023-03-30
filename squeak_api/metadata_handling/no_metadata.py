from __future__ import annotations

from typing import Dict, List

from squeak_api.document import DocumentType
from squeak_api.metadata_typing import MetaDefinition

from . import DocumentBasicData, MetadataHandler, UpdateInput


class NoMetadata(MetadataHandler):
    def __init__(self, config: Dict[str, str]):
        pass

    def parameter_definitions(
        self
    ) -> Dict[DocumentType, List[MetaDefinition]]:
        return {}

    def should_generate_pdf(self, data: DocumentBasicData) -> bool:
        return False

    def should_update_pdf(
        self, old_data: DocumentBasicData, update: UpdateInput
    ) -> bool:
        return False

    def generate_pdf_from_metadata(
        self,
        data: DocumentBasicData,
        output_path: str,
    ) -> None:
        raise NotImplementedError()
