from typing import IO, Dict, List, Optional

from squeak_api.files import FileHandler
from squeak_api.scalars import DocumentId, PrinterId

from . import PrinterConnection, _printer_id_to_data
import logging
from contextlib import contextmanager

import subprocess
@contextmanager
def _convert_pdf_to_pcl5(
    input: IO[bytes], duplex: bool
) -> Iterator[IO[bytes]]:
    """
    Uses ghostscript to convert PDF input to PCL5. This is done via streams,
    using contextmanager so that we can check for errors afterwards.
    """

    device = "ljet4d" if duplex else "ljet4"
    gs_args = [
        "gs", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-dQUIET",
        f"-sDEVICE={device}",
        "-sOutputFile=-",  # write to stdout
        "-f", "-",  # read from stdin
    ]
    logging.debug(
        f"Calling Ghostscript: {subprocess.list2cmdline(gs_args)}"
    )
    gs_process = subprocess.Popen(
        gs_args, stdin=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    assert gs_process.stdout is not None
    yield gs_process.stdout

    returncode = gs_process.wait()
    if returncode != 0:
        # we don't expect this to happen, thus it is acceptable to cause an
        # internal server error
        raise ValueError(
            f"Ghostscript process failed with return code {returncode}.\n"
            + (gs_process.stderr.read().decode() if gs_process.stderr else "")
        )


CACHED_FILE = "-cached.pcl"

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

    def prepare_document(
        self, file_handler: FileHandler, document_id: DocumentId
    ) -> None:
        if file_handler.file_exists(document_id, CACHED_FILE):
            return
        
        logging.debug(f"Creating PCL5 file for document {document_id}")
        with (
            file_handler.get_file(document_id) as doc,
            _convert_pdf_to_pcl5(doc, False) as result,
        ):
            file_handler.set_file(document_id, result.read(), CACHED_FILE)
        logging.debug(f"Finished Creating PCL5 file for document {document_id}")
        