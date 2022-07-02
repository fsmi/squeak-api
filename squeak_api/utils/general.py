"""Collection of general utility functions."""

import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List, Optional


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


def break_line(
    line: str, max_len: int, paranthese_indendation: bool = True
) -> str:
    """
    Breaks a line that exceeds the specified length into multiple lines at
    spaces. Has basic indentation awareness (spaces and parentheses).
    """

    return "\n".join(break_line_to_list(line, max_len, paranthese_indendation))


def break_line_to_list(
    line: str, max_len: int, paranthese_indendation: bool = True
) -> List[str]:
    if paranthese_indendation and "(" in line:
        indentation = line.find("(") + 1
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
