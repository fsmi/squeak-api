import logging
import subprocess
from io import BytesIO
from typing import IO, BinaryIO, Optional, Union

import pikepdf
from pikepdf import PdfError

from squeak_api import cfg
from squeak_api.error import FileTooLargeError, GeneralError, UserError
from squeak_api.metadata_handling import DocumentBasicData
from squeak_api.utils.general import new_tmp_path

# maximum number of bytes that is read at once
CHUNKSIZE = 64000000

# A4 page size in pt
A4_PAGE_SIZE = (595, 842)


def process_pdf(
    input: IO[bytes],
    output_path_processed: str,
    output_path_original: str,
    max_file_size_in_byte: int,
    data: Optional[DocumentBasicData],
) -> int:
    """
    Linearizes and cleans the pdf and returns the number of pages. If
    applicable, performs PDF generation based on metadata and prepends the
    result to the input PDF.

    The result is written to `output_path_processed` and the original file is
    written to `output_path_original`. Raises a `FileTooLargeError` if the
    input file exceeds the specified maximum size.
    Note: Both files might contain data even if an error is raised, thus
    cleanup is required (e.g. by using `new_tmp_path`).
    """

    # read the input in chunks so we don't need an unnecessarily large buffer
    current_size = 0
    with open(output_path_original, "wb") as original:
        while current_size <= max_file_size_in_byte:
            chunk = input.read(
                min(max_file_size_in_byte + 1 - current_size, CHUNKSIZE)
            )
            if len(chunk) == 0:
                break
            else:
                original.write(chunk)
                current_size += len(chunk)

    # check size
    if current_size > max_file_size_in_byte:
        raise UserError(FileTooLargeError(max_file_size_in_byte // 1000))

    return process_pdf_trusted_input(
        output_path_original, output_path_processed, data
    )


def process_pdf_trusted_input(
    input: Union[str, IO[bytes]],
    output_path_processed: str,
    data: Optional[DocumentBasicData],
) -> int:
    """
    Linearizes and cleans the pdf and returns the number of pages.

    Same as `process_pdf`, except this function can take a path as input and
    does not check the file size.
    """

    metadata = cfg.documents.metadata_handler

    def _process(input: Union[str, BinaryIO]) -> int:
        with new_tmp_path() as tmp_path, pikepdf.open(input) as pdf:
            # based on metadata, generate some parts of the pdf
            logging.debug(f"data is None: {data is None}")
            if data and metadata.should_generate_pdf(data):
                logging.debug(
                    f"Creating PDF from metadata for type {data.type.value}"
                )
                metadata.generate_pdf_from_metadata(data, tmp_path)
                with pikepdf.open(tmp_path) as generated_pdf:
                    for pos, page in enumerate(generated_pdf.pages):
                        pdf.pages.insert(pos, page)

            # save the pdf
            pdf.flatten_annotations("all")
            if len(pdf.pages) == 0:
                raise UserError(GeneralError("PDF_PROCESSING"))
            pdf.save(tmp_path, linearize=True)

            # call ghostscript on the pdf
            gs_args = [
                "gs", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-dQUIET",
                # always output A4 pages (by scaling the input, if necessary)
                "-sPAPERSIZE=a4", "-dFitPage",
                # optimize output resolution for printing
                "-sDEVICE=pdfwrite", "-dPDFSETTINGS=/printer",
                f"-sOutputFile={output_path_processed}",
                "-f",  tmp_path,
            ]
            logging.debug(
                f"Calling Ghostscript: {subprocess.list2cmdline(gs_args)}"
            )
            result = subprocess.run(gs_args)
            if result.returncode != 0:  # pragma: no cover
                raise UserError(GeneralError("PDF_PROCESSING"))
            return len(pdf.pages)

    try:
        if not isinstance(input, (str, BinaryIO)):
            # edge case: input from stream that is not file-backed
            with BytesIO(input.read()) as stream:
                return _process(stream)
        return _process(input)

    except PdfError:
        raise UserError(GeneralError("PDF_PROCESSING"))


def reverse_pages(pdf_file: str) -> None:
    """
    Given a PDF file, inverts the order of the pages. If the PDF has an
    unequal number of pages, an empty page is inserted as first page.
    """

    with pikepdf.open(pdf_file, allow_overwriting_input=True) as pdf:
        if len(pdf.pages) % 2 == 1:
            pdf.add_blank_page(page_size=A4_PAGE_SIZE)
        pdf.pages.reverse()
        pdf.save(pdf_file, linearize=True)
