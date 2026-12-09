"""
Printing implementation that sends PCL5 files to CUPS. Files are created using
ghostscript.

Using raw printing instead of sending PDFs has two advantages:
- We can cache the results so that no rendering is required on subsequent
  invocations.
- Per default, CUPS only allows one set of options per print job. With raw
  printing, we can specify different options for each document using PJL. This
  allows to print the frontpage differently (e.g. using colored paper).

For CUPS, the pycups library is used. Some amount of documentation can be
found here:
https://github.com/OpenPrinting/pycups/blob/master/cupsconnection.c
"""

import logging
import subprocess
from contextlib import contextmanager
from typing import IO, Dict, Iterator, List, Optional

import cups  # type: ignore[import]

from squeak_api.files import FileHandler  # type: ignore[import]
from squeak_api.scalars import DocumentId, PrinterId
from squeak_api.utils.general import bool_from_str

from . import PrinterConnection, PrintJobStateDescription,  _printer_id_to_data
from . import PrintJobState

CACHED_FILE = "-cached.pcl"

_pjl_default_options = {
    "TRAY": "AUTO",
    "PAPER": "A4",
    "MEDIATYPE": "PLAIN",
}


def _get_options(prefix: str, data: Dict[str, str]) -> Dict[str, str]:
    if prefix == "":
        return {}
    options = {
        key[len(prefix):].upper(): val
        for key, val in data.items()
        if key.startswith(prefix)
    }
    for key in _pjl_default_options:
        if key not in options:
            options[key] = _pjl_default_options[key]
    return options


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


class CupsPCL5(PrinterConnection):
    """
    Printing via CUPS and PCL5 files.

    Printing options are defined using PJL. Defaults are provided for "TRAY",
    "PAPER" and "MEDIATYPE" (see `_pjl_default_options`). The database row
    "printers.data" is used to add options or override the defaults. Here, a
    prefix is added to each key to differentiate options for the frontpage and
    for documents.

    Example: Using the default prefix, an entry "fp:TRAY" = "TRAY1" sets the
    paper tray that is used for the frontpage to TRAY1.

    Due to issues with the ghostscript "ljet4" device, the "DUPLEX" option does
    not work. Instead, duplex printing is set globally in the config
    (printing::duplex).
    Further, the database must define "cups_name" (name of the printer in CUPS)
    and "user_id" (id that is used for the print jobs) for each printer.
    """

    def __init__(self, config: Dict[str, str]):
        self.duplex = bool_from_str(config["duplex"], "printing", "duplex")
        self.options_prefix_frontpage = config["options-prefix-frontpage"]
        self.options_prefix_documents = config["options-prefix-documents"]
        self.username = config.get("username", None)
        self.password = config.get("password", None)
        self.logger = logging.getLogger("CupsPCL5")

        def password_callback(prompt, conn, method, resource):
            logging.info(f"CUPS authentication requestesd: {prompt}")
            return self.password

        if self.username is not None and self.username == "":
            cups.setUser(self.username)
            cups.setPasswordCB2(password_callback)

    def _check_data(self, id: PrinterId, data: Dict[str, str]) -> None:
        if "cups_name" not in data:
            raise ValueError(
                f'Invalid configuration for printer {id}: "cups_name" missing'
            )
        if "user_id" not in data:
            raise ValueError(
                f'Invalid configuration for printer {id}: "user_id" missing'
            )

    def _get_cached_pcl5_file(
        self, file_handler: FileHandler, document_id: DocumentId
    ) -> IO[bytes]:
        try:
            return file_handler.get_file(document_id, CACHED_FILE)

        except FileNotFoundError:
            self.prepare_document(file_handler, document_id)
            return file_handler.get_file(document_id, CACHED_FILE)

    def printer_available(self, id: PrinterId) -> bool:
        data = _printer_id_to_data(id)
        self._check_data(id, data)
        # return true if the printer exists in CUPS
        try:
            printers = cups.Connection().getPrinters()
            return data["cups_name"] in printers
        except RuntimeError as e:  # pragma: no cover
            # connecting to the CUPS server already failed
            self.logger.error(f"CUPS connection failure: {e}")
            return False

    def print_exams(
        self,
        file_handler: FileHandler,
        id: PrinterId,
        tag: str,
        frontpage_file: Optional[IO[bytes]],
        documents: List[DocumentId],
        num_pages: int,
    ) -> int:
        data = _printer_id_to_data(id)
        self._check_data(id, data)
        printer = data["cups_name"]
        user_id = data["user_id"]

        # Get options from database: the options are identified by a special
        # prefix in the printer data
        doc_options = _get_options(self.options_prefix_documents, data)
        fp_options = _get_options(self.options_prefix_frontpage, data)
        logging.debug(
            f"Print options: user_id={user_id}, documents={doc_options}, "
            f"frontpage={fp_options}"
        )

        def send_document(
            conn: cups.Connection, file: IO[bytes], options: Dict[str, str]
        ) -> None:
            # escape from PCL to PJL
            escape = '\x1b' + '%-12345X'

            # PJL header allows to set print options
            header_str = escape + f'@PJL SET USERCODE="{user_id}"\r\n'
            for key, val in options.items():
                header_str += f"@PJL SET {key}={val}\r\n"
            header_str += "@PJL ENTER LANGUAGE=PCL\r\n"
            header = header_str.encode("utf-8")

            # reset state in PJL footer
            footer = (escape + "@PJL RESET\r\n").encode("utf-8")

            # write binary data: the underlying C interface needs the length
            binary = file.read()
            conn.writeRequestData(header, len(header))
            conn.writeRequestData(binary, len(binary))
            conn.writeRequestData(footer, len(footer))

        conn = cups.Connection()
        job_id = conn.createJob(printer, title=f"{tag}[{num_pages} Seiten]", options={})
        conn.startDocument(
            printer,
            job_id,
            doc_name=tag,
            format="application/octet-stream",
            last_document=True,
        )

        for d in documents:
            logging.debug(f"Printing document {d}")
            with self._get_cached_pcl5_file(file_handler, d) as binary:
                send_document(conn, binary, doc_options)

        if frontpage_file is not None:
            logging.debug("Printing the frontpage")
            with _convert_pdf_to_pcl5(frontpage_file, duplex=True) as binary:
                send_document(conn, binary, fp_options)

        conn.finishDocument(printer)
        return job_id

    def cancel_print(self, id, job_id):
        try:
            conn = cups.Connection()
            conn.cancelJob(job_id)
            return True
        except Exception as e:
            self.logger.error(f"Failed to cancel print job {job_id} at printer {id}: {e}")
            return False

    def get_print_state(self, id, job_id):
        try:
            conn = cups.Connection()
            attrs = conn.getJobAttributes(job_id, requested_attributes=["job-state", "job-state-reason", "printer-state-message", "job-media-sheets-completed"])
            job_state = attrs.get('job-state', None)
            reason = attrs.get("job-state-reason", None)
            message = attrs.get("printer-state-message", None)
            pages_printed = attrs.get("job-media-sheets-completed", None)
            state = None
            if job_state is None:
                return PrintJobStateDescription(PrintJobState.UNKNOWN)
            if job_state == 3:
                state = PrintJobState.PENDING
            elif job_state == 4:
                state = PrintJobState.HELD
            elif job_state == 5:
                state = PrintJobState.PROCESSING
            elif job_state == 6:
                state = PrintJobState.STOPPED
            elif job_state == 7:
                state = PrintJobState.CANCELLED
            elif job_state == 8:
                state = PrintJobState.ABORTED
            elif job_state == 9:
                state = PrintJobState.FINISHED
            else:
                self.logger.info(f"printer {id}, job {job_id} encountered job-state not specified in RFC8011. State: {job_state}, reason: {reason}")
                return PrintJobStateDescription(PrintJobState.UNKNOWN)
            return PrintJobStateDescription(state, reason, message, pages_printed)
        except Exception as e:
            self.logger.error(f"Failed to get state of print job {job_id} at printer {id}: {e}")
            return PrintJobStateDescription(PrintJobState.UNKNOWN)

    def get_job_progress(self, id, job_id):
        try:
            conn = cups.Connection()
            attrs = conn.getJobAttributes(job_id, requested_attributes=[""])
            return attrs.get('"job-media-sheets-completed"', None)
        except Exception as e:
            self.logger.error(f"Failed to get job progress of print job {job_id} at printer {id}: {e}")
            return None

    def document_updated(
        self, file_handler: FileHandler, document_id: DocumentId
    ) -> None:
        file_handler.delete_file(document_id, CACHED_FILE)

    def prepare_document(
        self, file_handler: FileHandler, document_id: DocumentId
    ) -> None:
        if file_handler.file_exists(document_id, CACHED_FILE):
            return
        
        logging.debug(f"Creating PCL5 file for document {document_id}")
        with (
            file_handler.get_file(document_id) as doc,
            _convert_pdf_to_pcl5(doc, self.duplex) as result,
        ):
            file_handler.set_file(document_id, result.read(), CACHED_FILE)
        logging.debug(f"Finished Creating PCL5 file for document {document_id}")
        