import filecmp
import os.path
import re
from tempfile import TemporaryDirectory

import pytest
import strawberry

from squeak_api.error import Error, ErrorInfo, errors
from squeak_api.utils.general import break_line
from squeak_api.utils.generate_sdl import (_parse_schema,
                                           generate_error_documentation,
                                           generate_sdl)
from squeak_api.utils.gql_annotations import gql_type

from .generate_schema.query import schema as test_schema
from .schematest import schema

query = (
    'type Query {\n'
    '  scalarField: TestScalar!\n'
    '  unionField: U!\n'
    '\n'
    '  """Function docstring."""\n'
    '  testFn: X!\n'
    '}\n'
)

type_x = (
    '"""Type docstring."""\n'
    'type X implements Y {\n'
    '  testField1: Int!\n'
    '  testField2: E!\n'
    '}\n'
)

type_y = (
    'interface Y {\n'
    '  testField1: Int!\n'
    '}\n'
)

type_z = (
    'type Z {\n'
    '  dummy: Int!\n'
    '}\n'
)

test_scalar = (
    '"""Scalar description."""\n'
    'scalar TestScalar\n'
)

enum = (
    '"""Enum description."""\n'
    'enum E {\n'
    '  ZERO\n'
    '}\n'
)

union = ('union U = X | Z\n')

expected_error_doc = (
    '"""\n'
    'Documentation of possible error codes (alphabetical order)\n'
    '----------------------------------------------------------\n'
    '\n'
    'TEST:\n'
    'test_msg\n'
    '\n'
    'TEST_NOTES:\n'
    'xyz\n'
    'Note for clients: a rather long line that contains some important '
    'information\n(or so)\n'
    '"""'
)


def test_parse_schema():
    scalars, types = _parse_schema(str(test_schema))

    assert scalars == [test_scalar]
    assert types["Query"] == query
    assert types["X"] == type_x
    assert types["Y"] == type_y
    assert types["Z"] == type_z
    assert types["E"] == enum
    assert types["U"] == union
    assert len(types) == 6


def test_generate_schema():
    with TemporaryDirectory() as tmpdir:
        generate_sdl("tests/generate_schema", tmpdir, test_schema)
        assert len(os.listdir(tmpdir)) == 3
        for filename in ["query.gql", "other.gql", "scalars.gql"]:
            in_path = os.path.join("tests/generate_schema", filename)
            out_path = os.path.join(tmpdir, filename)
            assert os.path.isfile(out_path)
            assert filecmp.cmp(in_path, out_path, shallow=False)


def test_break_line():
    assert break_line("", 0) == ""
    assert break_line("abc def", 5) == "abc\ndef"
    assert break_line("  abc def", 6) == "  abc\n  def"
    assert break_line("a(b def)", 6) == "a(b\n  def)"
    assert break_line("a(b def)", 6, False) == "a(b\ndef)"
    assert break_line("abcdef", 3) == "abcdef"


def test_generate_error_doc():
    errors = {
        "TEST": ErrorInfo("test_msg", Error, ""),
        "TEST_NOTES": ErrorInfo(
            "xyz", Error,
            "a rather long line that contains some important information "
            "(or so)",
        ),
    }
    result = generate_error_documentation(errors)
    assert result == expected_error_doc


def test_def_not_found():
    @gql_type
    class NotFoundType:
        field: int

    error_schema = strawberry.Schema(NotFoundType)

    with TemporaryDirectory() as tmpdir:
        with pytest.raises(
            ValueError,
            match=re.escape("NotFoundType"),
        ):
            generate_sdl("tests/generate_schema", tmpdir, error_schema)


def test_generation_runs_without_error():
    with TemporaryDirectory() as tmpdir:
        generate_sdl("squeak_api", tmpdir, schema)

        error_doc = generate_error_documentation(errors)
        generate_sdl(
            "squeak_api",
            tmpdir,
            schema,
            errors_out_file="error.gql",
            error_doc=error_doc,
        )
