"""
Provides file handling functionality, specifically including PDF processing.
"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import IO, Dict, Iterator

from squeak_api.scalars import DocumentId
from squeak_api.utils.typing import AnyPath

PROCESSED = ".pdf"
ORIGINAL = ".original.pdf"
PREVIEW = ".preview.pdf"


class FileHandler(ABC):
    """
    Abstract base class that makes the file handling configurable by
    specifying a specific subclass as file handler.

    Each file is associated to a document. Multiple files can be associated to
    the same document using different suffixes (see `PROCESSED`, `ORIGINAL`).
    """

    @abstractmethod
    def __init__(self, config: Dict[str, str]):
        """The __init__ function receives the [files] section of the config."""
        pass

    @abstractmethod
    def set_file(
        self, id: DocumentId, input_path: AnyPath, suffix: str = PROCESSED
    ) -> None:
        """
        Creates (or overwrites) the file for the specified document id.
        Note that this method may move or delete the input file.
        """
        pass

    @abstractmethod
    def get_file(
        self, document_id: DocumentId, suffix: str = PROCESSED
    ) -> IO[bytes]:
        """
        Returns the file for the specified document id.
        Raises a FileNotFoundError if the file does not exist.
        """
        pass

    @abstractmethod
    def file_exists(
        self, document_id: DocumentId, suffix: str = PROCESSED
    ) -> bool:
        """
        Checks wether the requested file exists.
        """
        pass

    @abstractmethod
    def delete_file(self, id: DocumentId, suffix: str = PROCESSED) -> None:
        """
        Deletes the file for the specified document id. If the file does not
        exist, returns without throwing an exception.
        """
        pass

    def get_url(self, document_id: DocumentId, suffix: str = PROCESSED) -> str:
        """
        Returns the URL where clients can retrieve the file
        (not required if XSendfile is used).
        """
        raise NotImplementedError()

    def get_relative_path(
        self, id: DocumentId, suffix: str = PROCESSED
    ) -> str:
        """
        Returns the path relative to the base folder of the file handler
        (required for XSendfile).
        """
        raise NotImplementedError()

    def iter_all_files(self) -> Iterator[FileInfo]:
        """
        Returns an iterator over all existing files. Subclasses are not
        required to implement this, thus the method should not be used for
        critical functionality.
        """
        raise NotImplementedError()


@dataclass
class FileInfo:
    document_id: DocumentId
    suffix: str
    last_accessed: datetime
    last_modified: datetime
    size_in_byte: int

    @staticmethod
    def from_stat(
        document_id: DocumentId, suffix: str, stat: os.stat_result
    ) -> FileInfo:
        return FileInfo(
            document_id,
            suffix,
            last_accessed=datetime.fromtimestamp(stat.st_atime),
            last_modified=datetime.fromtimestamp(stat.st_mtime),
            size_in_byte=stat.st_size,
        )
