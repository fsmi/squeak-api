"""
Providers for printing functionality.
"""

from abc import ABC, abstractmethod
from typing import IO, Dict, List, Optional

from squeak_api.database import printers
from squeak_api.error import DataKind
from squeak_api.files import FileHandler
from squeak_api.scalars import DocumentId, PrinterId
from squeak_api.utils.query import uuid_to_data


class PrinterConnection(ABC):
    """
    Abstract base class for connecting to a printer.
    """

    @abstractmethod
    def __init__(self, config: Dict[str, str]):
        """
        The __init__ function is passed the [printing] section of the config.
        """
        pass

    @abstractmethod
    def printer_available(self, id: PrinterId) -> bool:
        """
        Determines on a best-effort basis whether the printer is available.
        """
        pass

    @abstractmethod
    def print_exams(
        self,
        file_handler: FileHandler,
        id: PrinterId,
        tag: str,
        frontpage_file: Optional[IO[bytes]],
        documents: List[DocumentId],
    ) -> None:
        """
        Print documents and optionally a frontpage. The frontpage, if present,
        must be a valid PDF with at most two pages.
        """
        pass

    def document_updated(
        self, file_handler: FileHandler, document_id: DocumentId
    ) -> None:
        """
        Notifies the printer connection that the document was updated.
        Specifically, any cached files are thus invalid.
        """
        pass

    def prepare_document(
        self, file_handler: FileHandler, document_id: DocumentId
    ) -> None:
        """
        Prepare the provided document for printing.
        """
        pass


def _printer_id_to_data(id: PrinterId) -> Dict[str, str]:
    return uuid_to_data(printers, id, "printer_id", DataKind.PRINTER)
