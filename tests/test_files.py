import os
import shutil
import uuid

import pytest

from squeak_api.error import FileTooLargeError, UserError
from squeak_api.files.default_file_handler import DefaultFileHandler
from squeak_api.files.pdf import process_pdf
from squeak_api.utils.general import new_tmp_path

from .utils.config import override_config
from .utils.general import tempdir

MINIMAL_PDF = os.path.abspath(f"{__package__}/resources/minimal.pdf")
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
    with new_tmp_path() as tmp_path, open(MINIMAL_PDF, "rb") as pdf:
        assert process_pdf(pdf, tmp_path) == 1
        assert os.path.exists(MINIMAL_PDF)

    with new_tmp_path() as tmp_path, open(MINIMAL_PDF, "rb") as pdf:
        with override_config({
            "files.max_size": 0,
        }), pytest.raises(UserError) as e:
            process_pdf(pdf, tmp_path)
        assert isinstance(e.value.error, FileTooLargeError)
