from __future__ import annotations

from os import PathLike
from typing import Optional, Union

from starlette.datastructures import UploadFile

from squeak_api.scalars import Upload

from .mask_errors import ExplicitError

AnyPath = Union[str, bytes, PathLike[str]]

StrPath = Union[str, PathLike[str]]


# we need to manually call this at the moment, since `Upload` is not properly
# type-checked by strawberry:
# https://github.com/strawberry-graphql/strawberry/issues/2737
def check_upload_type(
    input: Optional[Upload], allow_none: bool = True
) -> None:
    if (
        not allow_none or input is not None
    ) and not isinstance(input, UploadFile):
        raise ExplicitError(f"Expected value of type 'Upload', found {input}")
