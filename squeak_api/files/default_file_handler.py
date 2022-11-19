import shutil
from pathlib import Path
from typing import BinaryIO, Dict

from squeak_api.scalars import DocumentId
from squeak_api.utils.general import check_value_non_empty
from squeak_api.utils.typing import AnyPath

from . import FileHandler


class DefaultFileHandler(FileHandler):
    """
    File handler defining the default location where files for documents
    are stored (see :data:`squeak_api.config`).
    """

    def __init__(self, config: Dict[str, str]):
        check_value_non_empty(config["file-path"], "files", "file-path")
        self.file_path = config["file-path"]
        self.base_url = config["media-base-url"]

    def _folder(self, id: DocumentId) -> str:
        return self.file_path + "/" + str(id)[0:2]

    def _path(self, id: DocumentId) -> str:
        return self._folder(id) + "/" + str(id) + ".pdf"

    def set_file(self, id: DocumentId, input: AnyPath) -> None:
        # we create subfolders for different ids to avoid having too many
        # files in the same folder
        Path(self._folder(id)).mkdir(exist_ok=True)
        if isinstance(input, bytes):
            tmp_path = self._path(id) + ".tmp"
            with open(tmp_path, 'wb') as file:
                file.write(input)
            # set file atomically
            shutil.move(tmp_path, self._path(id))
        else:
            shutil.move(input, self._path(id))

    def get_file(self, id: DocumentId) -> BinaryIO:
        return open(self._path(id), "rb")

    def delete_file(self, id: DocumentId) -> None:
        path = Path(self._path(id))
        if path.exists():
            # we check `path.exists()` because `missing_ok` does not cover
            # the case that even the folder does not exist
            path.unlink(missing_ok=True)

    def get_url(self, id: DocumentId) -> str:
        return self.base_url + "/" + str(id)
