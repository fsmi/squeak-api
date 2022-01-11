from __future__ import annotations

from os import PathLike
from typing import Union

AnyPath = Union[str, bytes, PathLike]

StrPath = Union[str, PathLike[str]]
