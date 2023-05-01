"""
Providers for printing functionality.
"""

from abc import ABC, abstractmethod
from typing import BinaryIO, Dict, Iterable, Optional

from sqlalchemy import select  # type: ignore[import]

from squeak_api import database
from squeak_api.database import printers
from squeak_api.error import DataKind, InvalidIdError, UserError
from squeak_api.scalars import PrinterId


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
        id: PrinterId,
        tag: str,
        frontpage_file: Optional[BinaryIO],
        exam_files: Iterable[BinaryIO],
    ) -> None:
        """
        Print exams and optionally a frontpage. All specified files must be a
        valid PDF. The frontpage, if present, may contain at most two pages.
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
