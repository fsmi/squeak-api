from typing import IO, Dict, List, Optional

from squeak_api.files import FileHandler
from squeak_api.scalars import DocumentId, PrinterId

from . import PrinterConnection, _printer_id_to_data


class DoNothingPrinter(PrinterConnection):
    """Printer that does nothing. Might be useful for testing."""

    def __init__(self, config: Dict[str, str]):
        pass

    def printer_available(self, id: PrinterId) -> bool:
        """Throws an error if no database entry exists."""

        _printer_id_to_data(id)
        return True

    def print_exams(
        self,
        file_handler: FileHandler,
        id: PrinterId,
        tag: str,
        frontpage_file: Optional[IO[bytes]],
        documents: List[DocumentId],
    ) -> None:
        for d in documents:
            with file_handler.get_file(d) as file:
                file.read()

    def prepare_document(self, file_handler, document_id):
        pass