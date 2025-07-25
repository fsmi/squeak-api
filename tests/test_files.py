import os
import shutil
import subprocess
import uuid
from datetime import date

import pikepdf
import pytest

from squeak_api.document import DocumentType, RestrictedDocumentInput
from squeak_api.error import FileTooLargeError, UserError
from squeak_api.files import ORIGINAL, PROCESSED
from squeak_api.files.default_file_handler import DefaultFileHandler
from squeak_api.files.pdf import (process_pdf, process_pdf_trusted_input,
                                  reverse_pages)
from squeak_api.metadata_handling import DocumentBasicData
from squeak_api.metadata_handling.no_metadata import NoMetadata
from squeak_api.mutation_impl.common import FileBackup
from squeak_api.scalars import Language, Semester
from squeak_api.utils.general import new_tmp_path

from .utils.config import override_config
from .utils.general import tempdir

MINIMAL_PDF = os.path.abspath(f"{__package__}/resources/minimal.pdf")
MEDIUM_PDF = os.path.abspath(f"{__package__}/resources/document.pdf")
TEXTFILE = os.path.abspath(f"{__package__}/resources/textfile")


def test_set_and_get_file():
    with tempdir():
        with open(TEXTFILE, "rb") as file:
            expected_txt = file.read()
        with open(MINIMAL_PDF, "rb") as file:
            expected_pdf = file.read()
        file_handler = DefaultFileHandler(
            {"file-path": ".", "media-base-url": ""}
        )
        id = uuid.uuid4()
        shutil.copy(TEXTFILE, "file")

        file_handler.set_file(id, "file")
        with file_handler.get_file(id) as file:
            assert expected_txt == file.read()
        with open(TEXTFILE, "rb") as file:
            file_handler.set_file(id, file.read())
        with file_handler.get_file(id) as file:
            assert expected_txt == file.read()

        with open(MINIMAL_PDF, "rb") as file:
            file_handler.set_file(id, file.read(), suffix=".x")
        with file_handler.get_file(id, suffix=".x") as file:
            assert expected_pdf == file.read()
        with file_handler.get_file(id) as file:
            assert expected_txt == file.read()


def test_iter_files():
    with tempdir():
        file_handler = DefaultFileHandler({"file-path": "test"})
        os.mkdir("test")
        for _ in file_handler.iter_all_files():
            assert False

        id1 = uuid.uuid4()
        id2 = uuid.uuid4()
        with open(MINIMAL_PDF, "rb") as file:
            file_handler.set_file(id1, file.read(), suffix=".test")
        with open(MINIMAL_PDF, "rb") as file:
            file_handler.set_file(id2, file.read(), suffix=".abc")
        for info in file_handler.iter_all_files():
            assert info.size_in_byte == os.path.getsize(MINIMAL_PDF)
            assert (
                info.document_id == id1 and info.suffix == ".test"
            ) or (
                info.document_id == id2 and info.suffix == ".abc"
            )


def test_get_url():
    with tempdir():
        file_handler = DefaultFileHandler(
            {"file-path": ".", "media-base-url": "test"}
        )
        id = uuid.uuid4()
        shutil.copy(TEXTFILE, "file")
        file_handler.set_file(id, "file")
        assert "test/" + str(id) + ".pdf" == file_handler.get_url(id)


def test_process_pdf():
    class MetadataTestHandler(NoMetadata):
        def should_generate_pdf(self, data):
            return True

        def generate_pdf_from_metadata(self, data, output_path):
            shutil.copy(MINIMAL_PDF, output_path)

    with (
        new_tmp_path() as tmp_path,
        new_tmp_path() as orig,
        open(MINIMAL_PDF, "rb") as pdf,
    ):
        assert process_pdf(pdf, tmp_path, orig, 10000, None) == 1
        assert os.path.exists(MINIMAL_PDF)
        with (
            open(MINIMAL_PDF, "rb") as pdf,
            open(orig, "rb") as original,
        ):
            assert pdf.read() == original.read()

    with (
        new_tmp_path() as tmp_path,
        new_tmp_path() as orig,
        open(MINIMAL_PDF, "rb") as pdf,
        override_config("documents.metadata_handler", MetadataTestHandler({})),
    ):
        data = RestrictedDocumentInput(
            date.today(),
            Semester.parse("SS2023"),
            Language("de"),
            DocumentType.ORAL_EXAM,
            [uuid.uuid4()],
            [uuid.uuid4()],
        )
        assert process_pdf(
            pdf, tmp_path, orig, 10000,
            DocumentBasicData.from_document_input(data, {})
        ) == 2
        with pikepdf.open(tmp_path) as pdf:
            assert len(pdf.pages) == 2

    with (
        new_tmp_path() as tmp_path,
        new_tmp_path() as orig,
        open(MINIMAL_PDF, "rb") as pdf,
    ):
        with pytest.raises(UserError) as e:
            process_pdf(pdf, tmp_path, orig, 0, None)
        assert isinstance(e.value.error, FileTooLargeError)

    # edge case: we create a stream that is not backed by a file
    proc = subprocess.Popen(["cat", MINIMAL_PDF], stdout=subprocess.PIPE)
    with new_tmp_path() as tmp_path:
        assert process_pdf_trusted_input(proc.stdout, tmp_path, None) == 1
    proc.wait()


def test_file_backup():
    file_handler = DefaultFileHandler(
        {"file-path": ".", "media-base-url": "test"}
    )
    with tempdir(), override_config("files.file_handler", file_handler):
        id = uuid.uuid4()
        shutil.copy(MINIMAL_PDF, "tmp.pdf")
        file_handler.set_file(id, "tmp.pdf")
        shutil.copy(MEDIUM_PDF, "tmp.pdf")
        file_handler.set_file(id, "tmp.pdf", ORIGINAL)
        old_files = FileBackup(id)
        old_files.register_backup()

        shutil.copy(MEDIUM_PDF, "tmp.pdf")
        file_handler.set_file(id, "tmp.pdf")
        # test that older backup takes precedence
        old_files.register_backup_for_suffix(PROCESSED)
        shutil.copy(MINIMAL_PDF, "tmp.pdf")
        file_handler.set_file(id, "tmp.pdf", ORIGINAL)

        old_files.restore()
        with pikepdf.open(file_handler.get_file(id)) as processed:
            assert len(processed.pages) == 1
        with pikepdf.open(file_handler.get_file(id, ORIGINAL)) as original:
            assert len(original.pages) == 2


def test_reverse_pages():
    for file in MINIMAL_PDF, MEDIUM_PDF:
        with new_tmp_path() as tmp_path:
            shutil.copy(file, tmp_path)
            reverse_pages(tmp_path)
            with pikepdf.open(tmp_path) as pdf:
                assert len(pdf.pages) == 2
