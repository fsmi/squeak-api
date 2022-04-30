"""Collection of general utility functions."""

import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional


def check_value_non_empty(value: str, section: str, key: str) -> None:
    if not value:
        raise ValueError(f"[{section}] {key}: must not be empty.")


def none_if_empty(val: str) -> Optional[str]:
    if val == "":
        return None
    return val


@contextmanager
def new_tmp_path() -> Iterator[str]:
    """
    Create a temporary file path for situations where a tmp file is not usable.
    The file at the returned path is removed afterwards.
    """
    from squeak_api import cfg

    path = tempfile.mktemp(dir=cfg.files.tmp_path)
    try:
        yield path
    finally:
        Path(path).unlink(missing_ok=True)
