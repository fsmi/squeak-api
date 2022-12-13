from typing import BinaryIO, Dict, Iterable, Optional

from squeak_api.scalars import PrinterId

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
        id: PrinterId,
        tag: str,
        frontpage_file: Optional[BinaryIO],
        exam_files: Iterable[BinaryIO],
    ) -> None:
        for f in exam_files:
            f.read()
