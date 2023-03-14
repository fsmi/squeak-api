"""
Providers for printing functionality.
"""

from abc import ABC, abstractmethod
from typing import IO, Dict, List, Optional

from sqlalchemy import select  # type: ignore[import]

from squeak_api import database
from squeak_api.database import printers
from squeak_api.error import DataKind, InvalidIdError, UserError
from squeak_api.files import FileHandler
from squeak_api.scalars import DocumentId, PrinterId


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


def _printer_id_to_data(id: PrinterId) -> Dict[str, str]:
    with database.connect() as connection:
        stmt = (
            select(printers.c.data)
            .select_from(printers)
            .where(printers.c.printer_id == id)
        )
        result = connection.execute(stmt).one_or_none()
        if result is None:
            raise UserError(InvalidIdError(DataKind.PRINTER, id))
        assert isinstance(result[0], dict)  # make mypy happy
        return result[0]
