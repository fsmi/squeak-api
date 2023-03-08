import io
import subprocess
from typing import BinaryIO

import pikepdf
from pikepdf import PdfError

from squeak_api import cfg
from squeak_api.error import FileTooLargeError, GeneralError, UserError
from squeak_api.utils.general import new_tmp_path

# maximum number of bytes that is read at once
CHUNKSIZE = 64000000


def process_pdf(input: BinaryIO, output_path: str) -> int:
    """Linearizes and cleans the pdf and returns the number of pages."""

    # read the input in chunks so we don't need an unnecessarily large buffer
    current_size = 0
    chunks = []
    while current_size <= cfg.files.max_size:
        chunk = input.read(
            min(cfg.files.max_size + 1 - current_size, CHUNKSIZE)
        )
        if len(chunk) == 0:
            break
        else:
            chunks.append(chunk)
            current_size += len(chunk)

    # check size
    if current_size > cfg.files.max_size:
        raise UserError(
            FileTooLargeError(cfg.files.max_size_as_kilobyte())
        )

    # process the pdf
    stream = io.BytesIO(b''.join(chunks))
    try:
        with pikepdf.open(stream) as pdf, new_tmp_path() as tmp_path:
            pdf.flatten_annotations("all")
            pdf.save(tmp_path, linearize=True)

            gs_args = [
                "gs", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-dQUIET",
                # always output A4 pages (by scaling the input, if necessary)
                "-sPAPERSIZE=a4", "-dFitPage",
                # optimize output resolution for printing
                "-sDEVICE=pdfwrite", "-dPDFSETTINGS=/printer",
                f"-sOutputFile={output_path}",
                "-f",  tmp_path,
            ]
            result = subprocess.run(gs_args)
            if result.returncode != 0:
                raise UserError(GeneralError("PDF_PROCESSING"))
            return len(pdf.pages)

    except PdfError:
        raise UserError(GeneralError("PDF_PROCESSING"))
