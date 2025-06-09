"""
Implements the GQL interface for metadata that is attached to a document.
The metadata can be used to generate the first page(s) of the PDF using Jinja
templates.

The metadata of a document is a set of key-value pairs where the key is a
string and the value is a `Metadata` object. To properly define which metadata
is accepted by a specific document type (e.g. ORAL_EXAM), we need metadata
types. For this, we implement a mini-language which supports primitive values,
lists and tuples (note that the GQL interface does not differentiate lists and
tuples). Values provided by the client are then type-checked against the
type that is specified for the key.
Basically, the GQL interface for the metadata is dynamically typed and type
checking is performed at each query. The types are not directly exposed through
GQL (except as string). Instead, it is expected that clients either configure
or hardcode which input is required for which key.

For example, the key "course_list" might have the type [(String, String, Int)].
Then, [("LA I", "Prof. A", 2022), ("LA II", "Prof. B", 2023)] would be a valid
value.

Note: Optional types are not supported. Furthermore, strings and lists must not
be empty (empty values are considered a type error).

Since we need/want to use different languages to speak to clients (GQL), the
database (JSON) and Jinja (Python values), we need some amount of data
transformations. The normalized form for all metadata is the `Metadata`
abstract class, which also is the GQL output type. Constructing `Metadata`
values from GQL or JSON involves a typecheck against the specification, thus
the results are guaranteed to have the correct type.

The following is an overview of our data flow:

                        typecheck   --->  Python value*  =>  Jinja template
                            |       |
                            v
Client  =>  MetadataInput  -->  Metadata  =>  Client

                                    ^
                                    |
                                    v

                   Database  <=>  JSON

*) "Python value" means a value which is actually a List/Tuple/str/int/...
"""
from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from datetime import date
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Tuple
from uuid import UUID

from .error import MetadataError, UserError
from .scalars import Semester
from .utils.general import none_if_empty, stripped
from .utils.gql_annotations import (gql_field, gql_input, gql_interface,
                                    gql_type)

if TYPE_CHECKING:
    from .document import DocumentType
    from .metadata_typing import MetaType


class MetadataTypeError(Exception):
    pass


@gql_input
class MetadataInputPair:
    key: str
    value: MetadataInput


@gql_input
class MetadataInput:
    """
    Metadata input value. Exactly one field must be non-null.

    A metadata input value must always correspond to type that is defined for
    this key (see config.documents). The list field is used to represent both
    lists and tuples.

    Note that empty strings/empty lists are considered as if no value was
    provided (i.e. they can be used instead of null for optional values, but
    empty strings/lists within another list cause a type error).
    """

    string: Optional[str]
    int: Optional[int]
    float: Optional[float]
    boolean: Optional[bool]
    semester: Optional[Semester]
    date: Optional[date]
    list: Optional[List[MetadataInput]]

    def __init__(
        self,
        string: Optional[str] = None,
        int: Optional[int] = None,  # type: ignore[valid-type]
        float: Optional[float] = None,  # type: ignore[valid-type]
        boolean: Optional[bool] = None,
        semester: Optional[Semester] = None,
        date: Optional[date] = None,  # type: ignore[valid-type]
        list: Optional[List[MetadataInput]] = None,
    ):
        self._check(string, int, float, boolean, semester, date, list)
        self.string = none_if_empty(stripped(string))
        self.int = int
        self.float = float
        self.boolean = boolean
        self.semester = semester
        self.date = date
        self.list = none_if_empty(list)

    def is_empty(self) -> bool:
        return (
            self.string is None
            and self.int is None
            and self.float is None
            and self.boolean is None
            and self.semester is None
            and self.date is None
            and self.list is None
        )

    def __str__(self) -> str:
        if self.string is not None:
            return repr(self.string)
        elif self.int is not None:
            return str(self.int)
        elif self.float is not None:
            return str(self.float)
        elif self.boolean is not None:
            return str(self.boolean).lower()
        elif self.semester is not None:
            return str(self.semester)
        elif self.date is not None:
            return self.date.isoformat()
        elif self.list is not None:
            return f"[{', '.join([str(val) for val in self.list])}]"
        else:
            return "<empty>"

    def _check(self, *args: Any) -> None:
        found: bool = False
        for arg in args:
            if arg is not None and found:
                raise ValueError("MetadataInput contains more than one value")
            elif arg is not None:
                found = True
        if not found:
            raise ValueError("MetadataInput contains no value")


@gql_type
class MetaDefinition:
    """Metadata is defined as pairs of keys and associated metadata values."""

    key: str
    optional: bool = gql_field(
        """If true, no value needs to be provided for this key."""
    )
    description: str = gql_field(
        """
        Description of the meaning of this metadatum. Can be used as
        placeholder in the UI if the client has no own description text.
        """
    )

    def __str__(self) -> str:
        type_str = self.type.gql_format()
        if self.optional:
            type_str = f"?{type_str}"
        return f"{self.key}: {type_str}"

    def __repr__(self) -> str:
        return f"MetaDefinition({self})"

    @gql_field
    def supports_comparison(self) -> bool:
        """
        Whether comparisons on this metadatum are supported.

        More precisely, if true, the fields `metadataLessEqual` and
        `metadataGreaterEqual` of `DocumentFilter` can be used with this key.
        """
        return self.type.supports_comparison

    @gql_field(name="type")
    def type_gql(self) -> str:
        """
        The type of values associated to this key. Represented as string with a
        similar syntax as the GraphQL type system uses.

        However, types never allow null, and lists and strings may not be empty
        (an empty list/string is considered as if the value is not present).
        Also, tuples are supported, e.g. (String, Int).
        """

        return self.type.gql_format()

    def __init__(
        self,
        key: str,
        optional: bool,
        type: MetaType,
        description: str = "",
    ):
        self.key = key
        self.optional = optional
        self.type = type
        self.description = description


@gql_type
class MetadataPair:
    key: str
    value: Metadata
    type: str

    def __init__(self, key: str, value: Metadata, type: str) -> None:
        self.key = key
        self.value = value
        self.type = type


@gql_interface
class Metadata(ABC):
    """A metadata value."""
    # Main class for representing metadata. Input should always be normalized
    # to this, using the `parse_input` or `parse_json` method of the MetaType.
    # Provides transformations into a Python or a JSON value.

    @gql_field
    def json(self) -> str:
        """Returns a JSON representation of the metadata."""
        return self.to_json()

    def to_json(self) -> str:
        return json.dumps(self._to_json_val())

    @abstractmethod
    def to_python_val(self) -> Any:
        pass

    def map_strings(self, mapping: Callable[[str], str]) -> Metadata:
        """
        Returns a new Metadata value with `mapping` applied to all contained
        strings (useful e.g. for escaping).
        """
        return self

    def _to_json_val(self) -> Any:
        return self.to_python_val()

    @staticmethod
    def _from_json(value: Any) -> Metadata:
        raise NotImplementedError()

    @staticmethod
    def _default_value() -> Metadata:
        raise NotImplementedError()


@gql_type
class MetadataString(Metadata):
    string: str

    def __init__(self, string: str):
        assert isinstance(string, str)
        self.string = string

    def to_python_val(self) -> str:
        return self.string

    def map_strings(self, mapping: Callable[[str], str]) -> MetadataString:
        return MetadataString(mapping(self.string))

    @staticmethod
    def _from_json(value: Any) -> MetadataString:
        if not isinstance(value, str):
            raise ValueError(f"Expected str, got: {type(value)}")
        return MetadataString(value)

    @staticmethod
    def _default_value() -> MetadataString:
        return MetadataString("")


@gql_type
class MetadataInt(Metadata):
    int_: int = gql_field("", name="int")

    def __init__(self, int_: int):
        assert isinstance(int_, int)
        self.int_ = int_

    def to_python_val(self) -> int:
        return self.int_

    @staticmethod
    def _from_json(value: Any) -> MetadataInt:
        if not isinstance(value, int):
            raise ValueError(f"Expected int, got: {type(value)}")
        return MetadataInt(value)

    @staticmethod
    def _default_value() -> MetadataInt:
        return MetadataInt(0)


@gql_type
class MetadataFloat(Metadata):
    float_: float = gql_field("", name="float")

    def __init__(self, float_: float):
        assert isinstance(float_, float)
        self.float_ = float_

    def to_python_val(self) -> float:
        return self.float_

    @staticmethod
    def _from_json(value: Any) -> MetadataFloat:
        if not isinstance(value, float):
            raise ValueError(f"Expected float, got: {type(value)}")
        return MetadataFloat(value)

    @staticmethod
    def _default_value() -> MetadataFloat:
        return MetadataFloat(0.0)


@gql_type
class MetadataBoolean(Metadata):
    boolean: bool

    def __init__(self, boolean: bool):
        assert isinstance(boolean, bool)
        self.boolean = boolean

    def to_python_val(self) -> bool:
        return self.boolean

    @staticmethod
    def _from_json(value: Any) -> MetadataBoolean:
        if not isinstance(value, bool):
            raise ValueError(f"Expected bool, got: {type(value)}")
        return MetadataBoolean(value)

    @staticmethod
    def _default_value() -> MetadataBoolean:
        return MetadataBoolean(False)


@gql_type
class MetadataSemester(Metadata):
    semester: Semester

    def __init__(self, semester: Semester):
        assert isinstance(semester, Semester)
        self.semester = semester

    def to_python_val(self) -> Semester:
        return self.semester

    def _to_json_val(self) -> str:
        return str(self.semester)

    @staticmethod
    def _from_json(value: Any) -> MetadataSemester:
        assert isinstance(value, str)
        return MetadataSemester(Semester.parse(value))

    @staticmethod
    def _default_value() -> MetadataSemester:
        return MetadataSemester(Semester.parse("SS1970"))


@gql_type
class MetadataDate(Metadata):
    date_: date = gql_field("", name="date")

    def __init__(self, date_: date):
        assert isinstance(date_, date)
        self.date_ = date_

    def to_python_val(self) -> date:
        return self.date_

    def _to_json_val(self) -> str:
        return self.date_.isoformat()

    @staticmethod
    def _from_json(value: Any) -> MetadataDate:
        assert isinstance(value, str)
        return MetadataDate(date.fromisoformat(value))

    @staticmethod
    def _default_value() -> MetadataDate:
        return MetadataDate(date.fromisoformat("1970-01-01"))


@gql_type
class MetadataList(Metadata):
    values: List[Metadata]

    def __init__(self, values: List[Metadata], is_tuple: bool):
        self.values = values
        self._is_tuple = is_tuple

    def to_python_val(self) -> Tuple[Any, ...] | List[Any]:
        vals = [val.to_python_val() for val in self.values]
        if self._is_tuple:
            return tuple(vals)
        else:
            return vals

    def map_strings(self, mapping: Callable[[str], str]) -> MetadataList:
        return MetadataList(
            [val.map_strings(mapping) for val in self.values], self._is_tuple
        )

    def _to_json_val(self) -> List[Any]:
        return [val._to_json_val() for val in self.values]


metadata_types: List[type] = [
    MetadataString, MetadataInt, MetadataFloat, MetadataBoolean,
    MetadataSemester, MetadataDate, MetadataList,
]


def metadata_from_input(
    type: DocumentType,
    input: List[MetadataInputPair],
    require_all_keys: bool = True,
) -> Dict[str, Metadata]:
    from . import cfg

    if len(input) == 0 and cfg.documents.metadata_opt_out_allowed:
        return {}

    param_def = cfg.documents.metadata_definition(type) or {}
    result = {}
    for m in input:
        if m.key not in param_def:
            raise UserError(MetadataError("METADATA_INVALID_KEY", m.key))
        definition = param_def[m.key]
        if not m.value.is_empty():
            try:
                result[m.key] = definition.type.parse_input(m.value)
            except MetadataTypeError:
                logging.debug(
                    f"Metadata type error: value={m.value}, "
                    f"type={definition.type}"
                )
                raise UserError(MetadataError(
                    "METADATA_TYPE_ERROR",
                    definition.key,
                    definition.type.gql_format(),
                ))

    if require_all_keys:
        for definition in param_def.values():
            if not definition.optional and definition.key not in result:
                raise UserError(MetadataError(
                    "METADATA_MISSING_KEY",
                    definition.key,
                    definition.type.gql_format(),
                ))
    return result


def metadata_from_db_as_result(
    id: UUID,
    d_type: DocumentType,
    data: Dict[str, str],
    allow_empty: bool = True,
    catch_exceptions: bool = False,
) -> Dict[str, Metadata] | MetadataError:
    from . import cfg

    prefix = cfg.documents.metadata_prefix
    data = {
        key[len(prefix):]: val  # strip prefix
        for key, val in data.items() if key.startswith(prefix)
    }
    if allow_empty and len(data) == 0:
        # document without metadata (allowed for already existing documents)
        return {}

    param_def = cfg.documents.metadata_definition(d_type)
    result = {}
    for definition in param_def.values():
        key = definition.key
        error = False
        if key in data and not catch_exceptions:
            result[key] = definition.type.parse_json(data[key])
        elif key in data and catch_exceptions:
            try:
                result[key] = definition.type.parse_json(data[key])
            except Exception:
                error = True
        elif not definition.optional:
            error = True
        if error:
            return MetadataError(
                "METADATA_MISSING_KEY",
                definition.key,
                definition.type.gql_format(),
            )
    return result


def metadata_from_db(
    id: UUID,
    d_type: DocumentType,
    data: Dict[str, str],
    allow_empty: bool = True,
) -> Dict[str, Metadata]:
    result = metadata_from_db_as_result(id, d_type, data, allow_empty)
    if isinstance(result, MetadataError):
        raise UserError(result)
    return result


def split_data(input: Dict[str, str]) -> Tuple[Dict[str, str], Dict[str, str]]:
    from . import cfg

    def filter(is_metadata: bool) -> Dict[str, str]:
        return {
            key: value for key, value in input.items()
            if key.startswith(cfg.documents.metadata_prefix) == is_metadata
        }

    return filter(False), filter(True)


def metadata_to_db(data: Dict[str, Metadata]) -> Dict[str, str]:
    from . import cfg

    def to_db(key: str, val: Metadata) -> str:
        json = val.to_json()
        if len(json) > cfg.documents.metadata_value_max_size:
            raise UserError(MetadataError("METADATA_TOO_LARGE", key))
        return json

    prefix = cfg.documents.metadata_prefix
    return {(prefix + key): to_db(key, val) for key, val in data.items()}
