import os
import shutil
import uuid

from squeak_api.files.default_file_handler import DefaultFileHandler

from .utils.general import tempdir

TEXTFILE = os.path.abspath(f"{__package__}/resources/textfile")
with open(TEXTFILE, "rb") as file:
    expected = file.read()


def test_set_and_get_file():
    with tempdir():
        file_handler = DefaultFileHandler(
            {"file-path": ".", "media-base-url": ""}
        )
        id = uuid.uuid4()
        shutil.copy(TEXTFILE, "file")
        file_handler.set_file(id, "file")
        with file_handler.get_file(id) as file:
            assert expected == file.read()


def test_get_url():
    with tempdir():
        file_handler = DefaultFileHandler(
            {"file-path": ".", "media-base-url": "test"}
        )
        id = uuid.uuid4()
        shutil.copy(TEXTFILE, "file")
        file_handler.set_file(id, "file")
        assert "test/" + str(id) == file_handler.get_url(id)
