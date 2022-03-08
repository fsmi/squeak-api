import os
import shutil
from typing import BinaryIO

import pikepdf
from pikepdf import PdfError

from squeak_api import cfg
from squeak_api.error import FileTooLargeError, GeneralError, UserError
from squeak_api.utils.general import new_tmp_path


def process_pdf(input: BinaryIO, tmp_path: str) -> int:
    """Linearizes and cleans the pdf and returns the number of pages."""

    with open(tmp_path, "wb") as tmp:
        tmp.write(input.read())

    stats = os.stat(tmp_path)
    if stats.st_size > cfg.files.max_size:
        raise UserError(
            FileTooLargeError(cfg.files.max_size_as_kilobyte())
        )

    try:
        with pikepdf.open(tmp_path) as pdf, new_tmp_path() as outpath:
            pdf.save(outpath, linearize=True)
            shutil.move(outpath, tmp_path)
            return len(pdf.pages)
    except PdfError:
        raise UserError(GeneralError("PDF_PROCESSING"))
