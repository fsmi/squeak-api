"""
Implements the metadata type system (see metadata.py).

Document types define a set of keys with an associated metadata types. Inputs
than must be checked against the specified type. Types are represented by the
`MetaType` class. With a given type, a GQL or JSON input can be parsed and type
checked.

The actual definition of the keys is provided at the beginning of the Jinja
template file. The type of each key is parsed from this definition. The module
provides a simple recursive descent parser for this.
"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Iterator, List, Optional, Type

from sqlalchemy import DATE, INTEGER, REAL  # type: ignore [import]

from .metadata import (Metadata, MetadataBoolean, MetadataDate, MetadataFloat,
                       MetadataInput, MetadataInt, MetadataList,
                       MetadataSemester, MetadataString, MetadataTypeError,
                       MetaDefinition)


class MetaTypeParsingError(Exception):
    def __init__(
        self, expected: str, input: str, msg: str = "Error parsing meta type."
    ) -> None:
        if len(input) > 10:
            found = f"{input[0:10]} ..."
        else:
            found = input
        self.expected = expected
        self.found = found
        super().__init__(f"{msg} Expected: {expected}; found: {found}")


class MetaParsingError(Exception):
    """
    Parsing error when parsing metadata definitions, includes file and line.
    """

    def __init__(self, msg: str, filename: str, line: int) -> None:
        self.filename = filename
        self.line = line
        super().__init__(f"{msg}\n{filename}, line {line}")


class MetaType(ABC):
    """
    Represents a metadata type. Using the type, we can parse GQL input or JSON
    into a metadata value of this type (or throw an error if the types don't
    match).
    """

    # fields that are required to construct filters for this type
    # (default values are provided as static class members)
    supports_comparison: bool = False
    sql_conversion: Optional[Any] = None

    def __str__(self) -> str:
        return self.python_format()

    def parse_json(self, input: str) -> Metadata:
        return self._get_value_from_json(json.loads(input))

    @abstractmethod
    def parse_input(self, input: MetadataInput) -> Metadata:
        pass

    @abstractmethod
    def python_format(self) -> str:
        pass

    @abstractmethod
    def default_value(self) -> Metadata:
        pass

    @abstractmethod
    def gql_format(self) -> str:
        pass

    @abstractmethod
    def _get_value_from_json(self, value: Any) -> Metadata:
        pass


@dataclass
class MetaPrimitiveType(MetaType):
    token: str
    gql_input_name: str
    gql_type: Type[Metadata]

    supports_comparison: bool
    sql_conversion: Optional[Any] = None

    def parse_input(self, input: MetadataInput) -> Metadata:
        value = getattr(input, self.gql_input_name)
        if value is not None:
            return self.gql_type(value)  # type: ignore[call-arg]
        raise MetadataTypeError()

    def _get_value_from_json(self, value: Any) -> Metadata:
        return self.gql_type._from_json(value)

    def python_format(self) -> str:
        return self.token

    def gql_format(self) -> str:
        val = self.gql_input_name
        # GQL types are capitalized
        return f"{val[0].upper()}{val[1:]}"

    def default_value(self) -> Metadata:
        return self.gql_type._default_value()


@dataclass
class MetaListType(MetaType):
    inner_type: MetaType

    def parse_input(self, input: MetadataInput) -> Metadata:
        if input.list is not None:
            return MetadataList([
                self.inner_type.parse_input(val) for val in input.list
            ], False)
        raise MetadataTypeError()

    def _get_value_from_json(self, value: Any) -> Metadata:
        assert isinstance(value, list)
        return MetadataList([
            self.inner_type._get_value_from_json(val) for val in value
        ], False)

    def python_format(self) -> str:
        return f"List[{self.inner_type.python_format()}]"

    def gql_format(self) -> str:
        return f"[{self.inner_type.gql_format()}]"

    def default_value(self) -> Metadata:
        return MetadataList([], False)


@dataclass
class MetaTupleType(MetaType):
    inner_types: List[MetaType]

    def parse_input(self, input: MetadataInput) -> Metadata:
        if input.list is not None and len(self.inner_types) == len(input.list):
            return MetadataList([
                inner.parse_input(val)
                for inner, val in zip(self.inner_types, input.list)
            ], True)
        raise MetadataTypeError()

    def _get_value_from_json(self, value: Any) -> Metadata:
        assert isinstance(value, list) and len(self.inner_types) == len(value)
        return MetadataList([
            inner._get_value_from_json(val)
            for inner, val in zip(self.inner_types, value)
        ], True)

    def python_format(self) -> str:
        return f"""Tuple[{
            ', '.join(t.python_format() for t in self.inner_types)
        }]"""

    def gql_format(self) -> str:
        return f"({', '.join(t.gql_format() for t in self.inner_types)})"

    def default_value(self) -> Metadata:
        return MetadataList(
            [t.default_value() for t in self.inner_types], True
        )


def parse_parameters_from_jinja_file(filename: str) -> List[MetaDefinition]:
    with open(filename, "r") as file:
        return _parse_parameters_from_lines(file, filename)


def _parse_parameters_from_lines(
    lines: Iterator[str], filename: str
) -> List[MetaDefinition]:
    line_num = 0
    result = None
    in_comment = False
    parameters = False
    for line in lines:
        line_num += 1
        if "{#" in line:
            in_comment = True
        if "<BEGIN PARAMETERS>" in line:
            if not in_comment:
                raise MetaParsingError(
                    "parameter definition must be within jinja comment "
                    "( {# ... #} )", filename, line_num
                )
            parameters = True
            result = []
        elif "<END PARAMETERS>" in line:
            if not parameters:
                raise MetaParsingError(
                    "<END PARAMETERS> without <BEGIN PARAMETERS>",
                    filename, line_num
                )
            break
        elif parameters and line.strip() != "":
            try:
                result.append(parse_parameter_definition(line))
            except MetaTypeParsingError as e:
                raise MetaParsingError(str(e), filename, line_num)
        if "#}" in line:
            break

    if result is None:
        raise MetaParsingError(
            "did not find parameter definition (note: must be within the "
            "first jinja comment and enclosed by <BEGIN PARAMETERS>/"
            "<END PARAMETERS>)",
            filename, line_num
        )
    return result


def parse_parameter_definition(line: str) -> MetaDefinition:
    parsing_error = MetaTypeParsingError(
        "line format '[?] KEY = TYPE [\"DESCRIPTION\"]'",
        line,
        "Error parsing parameter definition.",
    )

    split = line.strip().split("=")
    if len(split) != 2:
        raise parsing_error

    optional = False
    key = split[0].replace(" ", "")
    if key.startswith("?"):
        optional = True
        key = key[1:]
    if not key.isidentifier():
        raise MetaTypeParsingError(
            "key must be a valid python identifier", key, "Error parsing key."
        )

    if '"' in split[1]:
        # the definition includes a description
        type_and_description = split[1].strip().split('"')
        if len(type_and_description) != 3:
            raise parsing_error
        type = parse_meta_type(type_and_description[0])
        description = type_and_description[1].strip()
    else:
        type = parse_meta_type(split[1])
        description = ""

    return MetaDefinition(key, optional, type, description)


def parse_meta_type(input: str) -> MetaType:
    parser = MetaTypeParser(input)
    result = parser.parse_type()
    if (len(parser._remaining)) > 0:
        raise MetaTypeParsingError("end of type definition", parser._remaining)
    return result


class MetaTypeParser:
    """Simple recursive descent parser."""

    _primitive_types = [
        MetaPrimitiveType("str", "string", MetadataString, True),
        MetaPrimitiveType("int", "int", MetadataInt, True, INTEGER),
        MetaPrimitiveType(
            "float", "float", MetadataFloat, True, REAL
        ),
        MetaPrimitiveType("bool", "boolean", MetadataBoolean, False),
        MetaPrimitiveType("Semester", "semester", MetadataSemester, False),
        MetaPrimitiveType("date", "date", MetadataDate, True, DATE),
    ]

    def __init__(self, input: str):
        self._remaining = input.replace(" ", "")

    def _advance(self, n: int) -> None:
        assert len(self._remaining) >= n
        self._remaining = self._remaining[n:]

    def _matches(self, token: str) -> bool:
        return self._remaining.startswith(token)

    def _ignore(self, token: str) -> None:
        if self._matches(token):
            self._advance(len(token))

    def _expect(self, token: str) -> None:
        if not self._matches(token):
            raise MetaTypeParsingError(token, self._remaining)
        self._advance(len(token))

    def parse_type(self) -> MetaType:
        for pt in self._primitive_types:
            if self._matches(pt.token):
                self._advance(len(pt.token))
                return pt

        if self._matches("List["):
            self._advance(len("List["))
            inner_type = self.parse_type()
            self._ignore(",")
            self._expect("]")
            return MetaListType(inner_type)

        elif self._matches("Tuple["):
            self._advance(len("Tuple["))
            inner_types = []
            while not self._matches("]"):
                inner_types.append(self.parse_type())
                if len(self._remaining) == 0 or self._matches("]"):
                    break
                self._expect(",")
            self._expect("]")
            result = MetaTupleType(inner_types)
            if len(inner_types) < 2:
                raise MetaTypeParsingError(
                    "tuple must have length at least two",
                    result.python_format(),
                )
            return result

        else:
            pt_list = ", ".join(t.token for t in self._primitive_types)
            msg = "Not a valid meta type."
            exp = f"'List[', 'Tuple[' or a primitive type: {pt_list}"
            raise MetaTypeParsingError(exp, self._remaining, msg)
