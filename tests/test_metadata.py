import json
import re
from datetime import date

import pytest

from squeak_api.document import DocumentType
from squeak_api.metadata import (MetadataBoolean, MetadataDate, MetadataFloat,
                                 MetadataInput, MetadataInt, MetadataList,
                                 MetadataSemester, MetadataString,
                                 MetaDefinition)
from squeak_api.metadata_handling.no_metadata import NoMetadata
from squeak_api.metadata_typing import (MetadataTypeError, MetaListType,
                                        MetaParsingError, MetaPrimitiveType,
                                        MetaTupleType, MetaTypeParsingError,
                                        _parse_parameters_from_lines,
                                        parse_meta_type,
                                        parse_parameter_definition)
from squeak_api.scalars import Semester, SemesterKind
from tests.test_db import setup_db
from tests.utils.config import override_config

from .schematest import schema


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_metadata")
def setup_data():
    pass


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
        MetadataFloat(1.0),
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
    p_type = MetaPrimitiveType("str", "string", MetadataString, True)
    data = p_type.parse_input(MetadataInput(string="a'b"))
    assert data.to_python_val() == "a'b"
    data = p_type._get_value_from_json("a'b")
    assert data.to_python_val() == "a'b"
    with pytest.raises(MetadataTypeError):
        p_type.parse_input(MetadataInput(int=1))


def test_meta_list_type():
    l_type = MetaListType(
        MetaPrimitiveType("str", "string", MetadataString, True)
    )
    data = l_type.parse_input(
        MetadataInput(list=[MetadataInput(string="a'b")])
    )
    assert data.to_python_val() == ["a'b"]
    data = l_type._get_value_from_json(data._to_json_val())
    assert data.to_python_val() == ["a'b"]
    assert l_type.python_format() == "List[str]"
    assert l_type.gql_format() == "[String]"
    with pytest.raises(MetadataTypeError):
        data = l_type.parse_input(MetadataInput(list=[]))
        data = l_type.parse_input(MetadataInput(string="test"))


def test_meta_tuple_type():
    test_date = date(2022, 4, 1)
    t_type = MetaTupleType([
        MetaPrimitiveType("str", "string", MetadataString, True),
        MetaPrimitiveType("date", "date", MetadataDate, True),
    ])
    data = t_type.parse_input(
        MetadataInput(list=[
            MetadataInput(string="x"), MetadataInput(date=test_date)
        ])
    )
    assert data.to_python_val() == ("x", test_date)
    data = t_type._get_value_from_json(data._to_json_val())
    assert data.to_python_val() == ("x", test_date)
    assert t_type.python_format() == "Tuple[str, date]"
    assert t_type.gql_format() == "(String, Date)"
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
    assert definition.description == ""
    assert str(definition) == "key: String"
    assert repr(definition) == "MetaDefinition(key: String)"
    definition = parse_parameter_definition('?test_123 = List[ int, ] "abc"')
    assert definition.key == "test_123"
    assert definition.optional
    assert definition.type.gql_format() == "[Int]"
    assert definition.description == "abc"
    with pytest.raises(
        MetaTypeParsingError,
        match=re.escape("Expected: line format"),
    ):
        parse_parameter_definition("key ==")
    with pytest.raises(
        MetaTypeParsingError,
        match=re.escape("Expected: line format"),
    ):
        parse_parameter_definition('key = str "xyz')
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


def test_metadata_inconsistent_definitions():
    defs = {
        DocumentType.ORAL_EXAM: [
            MetaDefinition("bool", False, parse_meta_type("bool")),
        ],
        DocumentType.ORAL_REEXAM: [
            MetaDefinition("bool", False, parse_meta_type("str")),
        ]
    }

    class MetadataTestHandler(NoMetadata):
        def parameter_definitions(self):
            return defs
    with pytest.raises(ValueError, match=re.escape("Inkonsistent types")):
        with override_config({
            "documents.metadata_handler": MetadataTestHandler(defs),
            "documents.metadata_require_description": False,
        }):
            pass


def test_metadata_no_description():
    defs = {
        DocumentType.ORAL_EXAM: [
            MetaDefinition("bool", False, parse_meta_type("bool")),
        ]
    }

    class MetadataTestHandler(NoMetadata):
        def parameter_definitions(self):
            return defs
    with pytest.raises(ValueError, match=re.escape("No description")):
        with override_config({
            "documents.metadata_handler": MetadataTestHandler(defs),
            "documents.metadata_require_description": True,
        }):
            pass


def test_definitions_endpoint():
    defs = {
        DocumentType.ORAL_EXAM: [
            MetaDefinition("k1", False, parse_meta_type("bool")),
            MetaDefinition("k2", False, parse_meta_type("int")),
        ]
    }

    class MetadataTestHandler(NoMetadata):
        def parameter_definitions(self):
            return defs

    with override_config({
        "documents.metadata_handler": MetadataTestHandler(defs),
        "documents.metadata_require_description": False,
    }):
        result = schema.execute_sync(
            """
            {
                config {
                    documents {
                        metadataDefinition(documentType: ORAL_EXAM) {
                            key
                            optional
                            supportsComparison
                            type
                        }
                    }
                }
            }
            """
        ).data["config"]["documents"]["metadataDefinition"]
        assert len(result) == 2
        assert {
            "key": "k1",
            "optional": False,
            "supportsComparison": False,
            "type": "Boolean"
        } in result
        assert {
            "key": "k2",
            "optional": False,
            "supportsComparison": True,
            "type": "Int"
        } in result
