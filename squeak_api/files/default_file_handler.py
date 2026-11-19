import os
import shutil
from os import path
from pathlib import Path
from typing import IO, Dict, Iterator
from uuid import UUID

from squeak_api.scalars import DocumentId
from squeak_api.utils.general import check_value_non_empty, join_urls
from squeak_api.utils.typing import AnyPath

from . import PROCESSED, FileHandler, FileInfo


class DefaultFileHandler(FileHandler):
    """
    File handler defining the default location where files for documents
    are stored (see :data:`squeak_api.config`).
    """

    def __init__(self, config: Dict[str, str]):
        check_value_non_empty(config["file-path"], "files", "file-path")
        self.file_path = config["file-path"]
        self.base_url = None
        if "media-base-url" in config:
            self.base_url = config["media-base-url"]

    def _folder(self, id: DocumentId) -> str:
        return path.join(self.file_path, str(id)[0:2])

    def _path(self, id: DocumentId) -> str:
        return path.join(self._folder(id), str(id))

    def set_file(
        self, id: DocumentId, input: AnyPath, suffix: str = PROCESSED
    ) -> None:
        # we create subfolders for different ids to avoid having too many
        # files in the same folder
        Path(self._folder(id)).mkdir(exist_ok=True)
        if isinstance(input, bytes):
            tmp_path = self._path(id) + ".tmp"
            with open(tmp_path, 'wb') as file:
                file.write(input)
            # set file atomically
            shutil.move(tmp_path, self._path(id) + suffix)
        else:
            shutil.move(input, self._path(id) + suffix)

    def file_exists(self, id: DocumentId, suffix: str = PROCESSED) -> bool:
        return Path(self._path(id) + suffix).is_file()

    def get_file(self, id: DocumentId, suffix: str = PROCESSED) -> IO[bytes]:
        return open(self._path(id) + suffix, "rb")

    def delete_file(self, id: DocumentId, suffix: str = PROCESSED) -> None:
        path = Path(self._path(id) + suffix)
        if path.exists():
            # we check `path.exists()` because `missing_ok` does not cover
            # the case that even the folder does not exist
            path.unlink(missing_ok=True)

    def get_url(self, id: DocumentId, suffix: str = PROCESSED) -> str:
        if self.base_url:
            return join_urls(self.base_url, str(id)) + suffix
        else:
            raise ValueError(  # pragma: no cover
                "[files] media-base-url: config value not provided"
            )

    def get_relative_path(
        self, id: DocumentId, suffix: str = PROCESSED
    ) -> str:
        return path.join(str(id)[0:2], str(id)) + suffix

    def iter_all_files(self) -> Iterator[FileInfo]:
        uuid_length = 36

        for dir in os.listdir(self.file_path):
            dir_path = os.path.join(self.file_path, dir)
            error_msg = (
                "file-path must not be used by anything "
                "else than the file handler: "
            ) + os.path.abspath(dir_path)
            # check whether the directory contains foreign data
            assert os.path.isdir(dir_path) and len(dir) == 2, error_msg

            for basename in os.listdir(dir_path):
                file = os.path.join(dir_path, basename)
                assert (
                    os.path.isfile(file) and len(basename) >= uuid_length
                ), os.path.abspath(file)
                document_id = DocumentId(UUID(basename[0:uuid_length]))
                suffix = basename[uuid_length:]
                yield FileInfo.from_stat(document_id, suffix, os.stat(file))
