import json
import re
from datetime import date

import pytest

from squeak_api.metadata import (MetadataBoolean, MetadataDate, MetadataFloat,
                                 MetadataInput, MetadataInt, MetadataList,
                                 MetadataSemester, MetadataString)
from squeak_api.metadata_typing import (MetadataTypeError, MetaListType,
                                        MetaParsingError, MetaPrimiveType,
                                        MetaTupleType, MetaTypeParsingError,
                                        _parse_parameters_from_lines,
                                        parse_meta_type,
                                        parse_parameter_definition)
from squeak_api.scalars import Semester, SemesterKind


def test_metadata_input():
    input = MetadataInput(string="test")
    assert not input.is_empty()
    input = MetadataInput(string="")
    assert input.is_empty()
    input = MetadataInput(list=[])
    assert input.is_empty()

    with pytest.raises(ValueError):
        MetadataInput(string="test", int=1)
    with pytest.raises(ValueError):
        MetadataInput()

    input = MetadataInput(list=[
        MetadataInput(string="a'b"),
        MetadataInput(int=0),
        MetadataInput(float=0.0),
        MetadataInput(boolean=False),
        MetadataInput(semester=Semester(SemesterKind.WS, 2022)),
        MetadataInput(date=date(2022, 4, 1)),
        MetadataInput(list=[MetadataInput(list=[])]),
    ])
    assert (
        str(input) == "[\"a'b\", 0, 0.0, false, WS 2022, "
        "2022-04-01, [<empty>]]"
    )


def test_metadata_conversion():
    test_semester = Semester(SemesterKind.WS, 2022)
    test_date = date(2022, 4, 1)
    value = MetadataList([
        MetadataString("a'b"),
        MetadataInt(0),
        MetadataFloat(1),
        MetadataBoolean(False),
        MetadataSemester(test_semester),
        MetadataDate(test_date),
        MetadataList([MetadataString("x"), MetadataString("y")], False),
    ], True)
    assert value._to_json_val() == [
        "a'b", 0, 1.0, False, "WS 2022", "2022-04-01", ["x", "y"]
    ]
    assert value._to_json_val() == json.loads(json.dumps(value._to_json_val()))
    assert value.to_python_val() == (
        "a'b", 0, 1.0, False, test_semester, test_date, ["x", "y"]
    )

    input = MetadataInput(list=[
        MetadataInput(string="a'b"),
        MetadataInput(int=0),
        MetadataInput(float=1.0),
        MetadataInput(boolean=False),
        MetadataInput(semester=Semester(SemesterKind.WS, 2022)),
        MetadataInput(date=date(2022, 4, 1)),
        MetadataInput(list=[MetadataString("x")]),
    ])
    type = parse_meta_type("Tuple[str,int,float,bool,Semester,date,List[str]]")
    normalized = type.parse_input(input)
    assert normalized.to_python_val() == type.parse_json(
        normalized.to_json()
    ).to_python_val()


def test_meta_primitive_type():
    p_type = MetaPrimiveType("str", "string", MetadataString)
    data = p_type.parse_input(MetadataInput(string="a'b"))
    assert data.to_python_val() == "a'b"
    data = p_type._get_value_from_json("a'b")
    assert data.to_python_val() == "a'b"
    with pytest.raises(MetadataTypeError):
        p_type.parse_input(MetadataInput(int=1))


def test_meta_list_type():
    l_type = MetaListType(MetaPrimiveType("str", "string", MetadataString))
    data = l_type.parse_input(
        MetadataInput(list=[MetadataInput(string="a'b")])
    )
    assert data.to_python_val() == ["a'b"]
    data = l_type._get_value_from_json(data._to_json_val())
    assert data.to_python_val() == ["a'b"]
    with pytest.raises(MetadataTypeError):
        data = l_type.parse_input(MetadataInput(list=[]))
        data = l_type.parse_input(MetadataInput(string="test"))


def test_meta_tuple_type():
    test_date = date(2022, 4, 1)
    t_type = MetaTupleType([
        MetaPrimiveType("str", "string", MetadataString),
        MetaPrimiveType("date", "date", MetadataDate),
    ])
    data = t_type.parse_input(
        MetadataInput(list=[
            MetadataInput(string="x"), MetadataInput(date=test_date)
        ])
    )
    assert data.to_python_val() == ("x", test_date)
    data = t_type._get_value_from_json(data._to_json_val())
    assert data.to_python_val() == ("x", test_date)
    with pytest.raises(MetadataTypeError):
        data = t_type.parse_input(
            MetadataInput(list=[MetadataInput(string="x")])
        )
        data = t_type.parse_input(MetadataInput(string="test"))


def test_meta_type_parsing():
    input = "bool"
    parse_meta_type(input).gql_format() == "Boolean"
    input = "Semester"
    parse_meta_type(input).gql_format() == "Semester"
    input = "List[ str ]"
    parse_meta_type(input).gql_format() == "[String]"
    input = "List[List[str,],]"
    parse_meta_type(input).gql_format() == "[[String]]"
    input = "List[Tuple[bool,date]]"
    parse_meta_type(input).gql_format() == "[(Boolean, Date)]"
    str(parse_meta_type(input)) == "List[Tuple[bool,date]]"

    with pytest.raises(
        MetaTypeParsingError,
        match=re.escape("found: []"),
    ):
        parse_meta_type("int[]")
    with pytest.raises(
        MetaTypeParsingError,
        match=re.escape("tuple must have length"),
    ):
        parse_meta_type("Tuple[str]")
    with pytest.raises(
        MetaTypeParsingError,
        match=re.escape("tuple must have length"),
    ):
        parse_meta_type("Tuple[]")
    with pytest.raises(
        MetaTypeParsingError,
        match=re.escape("found: abc"),
    ):
        parse_meta_type("abc")
    with pytest.raises(
        MetaTypeParsingError,
        match=re.escape("Expected: ,; found: str"),
    ):
        parse_meta_type("Tuple[strstr]")
    with pytest.raises(
        MetaTypeParsingError,
        match=re.escape("Expected: ]; found: "),
    ):
        parse_meta_type("Tuple[str")
    with pytest.raises(
        MetaTypeParsingError,
        match=re.escape("Expected: ]; found: str"),
    ):
        parse_meta_type("List[strstr")


def test_meta_parse_parameter():
    definition = parse_parameter_definition("key = str")
    assert definition.key == "key"
    assert not definition.optional
    assert definition.type.gql_format() == "String"
    definition = parse_parameter_definition("?test_123 = List[ int, ]")
    assert definition.key == "test_123"
    assert definition.optional
    assert definition.type.gql_format() == "[Int]"
    with pytest.raises(
        MetaTypeParsingError,
        match=re.escape("Expected: line format"),
    ):
        parse_parameter_definition("key ==")
    with pytest.raises(
        MetaTypeParsingError,
        match=re.escape("key must be a valid python identifier"),
    ):
        parse_parameter_definition("1key = str")


def test_meta_parse_from_jinja_file_invalid():
    with pytest.raises(
        MetaParsingError,
        match=re.escape("did not find parameter definition"),
    ):
        _parse_parameters_from_lines([], "test.py")
    with pytest.raises(MetaParsingError) as e:
        _parse_parameters_from_lines([
            "<BEGIN PARAMETERS>",
            "{#",
        ], "test.py")
    assert e.value.line == 1
    with pytest.raises(MetaParsingError) as e:
        _parse_parameters_from_lines([
            "{#",
            "<BEGIN PARAMETERS>",
            "#},",
            "<END PARAMETERS>",
        ], "test.py")
    assert e.value.line == 3
    with pytest.raises(MetaParsingError) as e:
        _parse_parameters_from_lines([
            "{#",
            "<END PARAMETERS>",
            "#},",
        ], "test.py")
    assert e.value.line == 2
    with pytest.raises(MetaParsingError) as e:
        _parse_parameters_from_lines([
            "<END PARAMETERS>",
            "{#",
            "#},",
        ], "test.py")
    assert e.value.line == 1
    with pytest.raises(MetaParsingError) as e:
        _parse_parameters_from_lines([
            "{#",
            "#}",
            "{# <BEGIN PARAMETERS>",
            "<END PARAMETERS> #},",
        ], "test.py")
    assert e.value.line == 2
    with pytest.raises(MetaParsingError) as e:
        _parse_parameters_from_lines([
            "{# <BEGIN PARAMETERS>",
            "key",
            "<END PARAMETERS> #},",
        ], "test.py")
    assert e.value.line == 2
    with pytest.raises(MetaParsingError) as e:
        _parse_parameters_from_lines([
            "{# <BEGIN PARAMETERS>",
            "key = Dict[str, Any]",
            "<END PARAMETERS> #},",
        ], "test.py")
    assert e.value.line == 2


def test_meta_parse_from_jinja_file_valid():
    result = _parse_parameters_from_lines([
        "{#",
        "<BEGIN PARAMETERS>",
        "",
        "<END PARAMETERS>",
        "#},",
    ], "test.py")
    assert result == []
    result = _parse_parameters_from_lines([
        "# some stuff",
        "{# <BEGIN PARAMETERS>",
        "first_key = str",
        "<END PARAMETERS> #},",
    ], "test.py")
    [def1] = result
    assert def1.key == "first_key"
    assert not def1.optional
    assert def1.type.gql_format() == "String"
    result = _parse_parameters_from_lines([
        "# some stuff",
        "{# <BEGIN PARAMETERS>",
        "first_key = str",
        "?opt_key = List[int]",
        "<END PARAMETERS> #},",
    ], "test.py")
    [def1, def2] = result
    assert def1.key == "first_key"
    assert not def1.optional
    assert def1.type.gql_format() == "String"
    assert def2.key == "opt_key"
    assert def2.optional
    assert def2.type.gql_format() == "[Int]"
