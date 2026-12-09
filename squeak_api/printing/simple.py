from typing import IO, Dict, List, Optional
import time

from squeak_api.files import FileHandler
from squeak_api.scalars import DocumentId, PrinterId

from . import PrinterConnection, PrintJobStateDescription, PrintJobState, _printer_id_to_data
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

    next_id: int
    current_ids: set 
    finished: set
    aborted_ids: set
    timeout: float
    id_to_data: bool

    def __init__(self, config: Dict[str, str], timeout=0., id_to_data: bool = True):
        self.next_id = 0
        self.current_ids = set()
        self.finished = set()
        self.aborted_ids = set()
        self.timeout = timeout
        self.id_to_data = id_to_data

    def printer_available(self, id: PrinterId) -> bool:
        """Throws an error if no database entry exists."""
        if self.id_to_data:
            _printer_id_to_data(id)
        return True

    def print_exams(
        self,
        file_handler: FileHandler,
        id: PrinterId,
        tag: str,
        frontpage_file: Optional[IO[bytes]],
        documents: List[DocumentId],
        num_pages: int,
    ) -> None:
        time.sleep(self.timeout)
        for d in documents:
            with file_handler.get_file(d) as file:
                file.read()
        self.next_id += 1
        self.current_ids.add(self.next_id - 1)
        return self.next_id - 1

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

    def cancel_print(
        self, id: PrinterId, job_id: int
    ) -> bool:
        """
        Cancel the specified print job at the given printer if possible.
        Will return True iff the job was cancelled successfully.
        """
        time.sleep(self.timeout)
        if job_id in self.current_ids:
            self.current_ids.remove(job_id)
            return True
        return False

    def advance_print(self, job_id: int, next_state):
        if next_state == "finished":
            self.current_ids.remove(job_id)
            self.finished.add(job_id)
        elif next_state == "cancelled":
            self.current_ids.remove(job_id)
        elif next_state == "aborted":
            self.aborted_ids.add(job_id)
            self.current_ids.remove(job_id)


    def get_print_state(
        self, id: PrinterId, job_id: int
    ) -> PrintJobStateDescription:
        """
        Get the current state of the specified print job at the given printer if possible.
        The progress is given by the number of pages printed.
        """
        time.sleep(self.timeout)
        if job_id in self.finished:
            return PrintJobStateDescription(
                PrintJobState.FINISHED,
                "finished",
                "long description that job is finsihed",
                None
            )
        elif job_id in self.current_ids:
            return PrintJobStateDescription(
                PrintJobState.PROCESSING,
                "printing",
                "long description that job running",
                None
            )
        elif job_id in self.aborted_ids:
            return PrintJobStateDescription(
                PrintJobState.ABORTED,
                "printing",
                "long description that job is aborted",
                None
            )
        return PrintJobStateDescription(
            PrintJobState.CANCELLED,
            "cancelled",
            "long description that job was cancelled",
            None
        )
