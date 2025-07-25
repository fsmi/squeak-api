"""Collection of general utility functions."""

import json
import tempfile
from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterator, List, Optional, Type, TypeVar

# necessary to break cyclic dependency
if TYPE_CHECKING:
    from squeak_api.scalars import DocumentId, Url
else:
    DocumentId = Any
    Url = str


def check_value_non_empty(value: str, section: str, key: str) -> None:
    if not value:
        raise ValueError(f"[{section}] {key}: must not be empty.")


def bool_from_str(val: str, section: str, key: str) -> bool:
    if val in ["True", "true", "1"]:
        return True
    elif val in ["False", "false", "0"]:
        return False
    else:
        raise ValueError(f"[{section}] {key}: not a valid boolean value.")


T = TypeVar("T", str, List[Any])


def none_if_empty(val: Optional[T]) -> Optional[T]:
    if not val:
        return None
    return val


def stripped(val: Optional[str]) -> Optional[str]:
    if val is not None:
        return val.strip()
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


def break_line(
    line: str, max_len: int, symbol_indendation: bool = True
) -> str:
    """
    Breaks a line that exceeds the specified length into multiple lines at
    spaces. Has basic indentation awareness (spaces and parentheses/equal).
    """

    return "\n".join(break_line_to_list(line, max_len, symbol_indendation))


def break_line_to_list(
    line: str, max_len: int, symbol_indendation: bool = True
) -> List[str]:
    if symbol_indendation and "(" in line or "=" in line:
        if "(" in line:
            indentation = line.find("(") + 1
        else:
            indentation = line.find("=") + 2
    else:
        indentation = len(line) - len(line.lstrip())
    # prefix = #indentation spaces
    prefix = "".join([" " for _ in range(0, indentation)])

    result = []
    while len(line) > max_len:
        success = False
        for i in range(max_len, max_len // 3, -1):
            if line[i] == " ":
                result += [line[:i]]
                line = prefix + line[i + 1:]
                success = True
                break
        if not success:
            break
    result += [line]
    return result


def str_to_list(str_list: str, error_msg: str) -> List[str]:
    """
    Parses a string of format
      ["ELEMENT1", "ELEMENT2", ...]
    into a list of strings.
    Raises a ValueError with the specified message if the input is invalid.

    This is helpful for lists defined in the config file, as ConfigParser
    doesn't natively support lists.
    """

    try:
        parsed = json.loads(str_list)
        return [str(val) for val in parsed]
    except Exception:
        raise ValueError(error_msg)


E1 = TypeVar("E1", bound=Enum)


def str_to_enum_list(
    str_list: str, enum_type: Type[E1], *, error_msg: str
) -> List[E1]:
    """
    Parses a string of format
      ["ELEMENT1", "ELEMENT2", ...]
    into a list of given enum type.
    Raises a ValueError with the specified message if the input is invalid.
    The elements of the string list are converted into their corresponding enum
    values, therefore they must be valid values for the given enum type.

    This is helpful for lists defined in the config file, as ConfigParser
    doesn't natively support lists.
    """

    try:
        parsed = json.loads(str_list)
        return [enum_type[val] for val in parsed]
    except Exception:
        raise ValueError(error_msg)


def get_file_url(id: DocumentId, kind: str) -> Url:
    from squeak_api import cfg

    if cfg.files.xsendfile:
        return Url(join_urls(
            cfg.general.base_url,
            cfg.files.xsendfile.routes[kind],
            str(id),
        ))
    else:
        return Url(cfg.files.file_handler.get_url(id, kind))


def join_urls(*args: str) -> str:
    return "/".join(val.lstrip("/").rstrip("/") for val in args)
