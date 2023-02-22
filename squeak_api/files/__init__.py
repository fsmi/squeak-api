"""
Provides file handling functionality, specifically including PDF processing.
"""

from abc import ABC, abstractmethod
from typing import IO, Dict

from squeak_api.scalars import DocumentId
from squeak_api.utils.typing import AnyPath

PROCESSED = ".pdf"
ORIGINAL = "-original.pdf"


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
