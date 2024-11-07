import os.path
import re
from typing import Dict, List, Optional, Tuple

import strawberry

from squeak_api.error import ErrorInfo

from . import GQL_STMT_LINE_LENGTH
from .general import break_line, break_line_to_list


def generate_sdl(
    source_dir: str,
    target_dir: str,
    schema: strawberry.Schema,
    scalars_out_file: str = "scalars.gql",
    errors_out_file: Optional[str] = None,
    error_doc: str = "",
) -> None:
    """
    Outputs the schema using the GQL schema definition language and arranges
    the output as in the source code, mirroring the files and order of
    definitions (except for scalars that are handled separately).

    :param source_dir: directory containing the source code of the definitions
    :param target_dir: output path
    :param schema: the schema
    :param scalars_out_file: output file for all scalars
    """
    # let strawberry generate a schema (in alphabetical order)
    schema_str = str(schema)

    # we need to parse the schema to reorder it and split it in multiple files
    scalars, types = _parse_schema(schema_str)

    # collect the definitions in the source code
    outfile_to_result = {}
    for f in os.listdir(source_dir):
        name, extension = os.path.splitext(f)
        in_path = os.path.join(source_dir, f)
        out_path = os.path.join(target_dir, name + ".gql")
        if os.path.isfile(in_path) and extension == ".py":
            outfile_to_result[out_path] = _assemble_type_definitions(
                in_path, types
            )
        elif os.path.isdir(in_path) \
                and os.path.isfile(os.path.join(in_path, "__init__.py")):
            outfile_to_result[out_path] = _assemble_type_definitions(
                os.path.join(in_path, "__init__.py"), types
            )

    # raise error if some definition was not found
    if types != {}:
        error = "No definition found for the following GQL types: "
        for typename in types:
            error += f'"{typename}", '
        error += "\n"
        error += (
            "Are all required .py files contained in the specified directory?"
        )
        raise ValueError(error)

    # if no error occurred, write the results into files
    for out_path in outfile_to_result:
        result = outfile_to_result[out_path]
        if result != "":
            with open(out_path, "w") as out_file:
                if errors_out_file is not None and errors_out_file in out_path:
                    out_file.write(error_doc)
                    out_file.write("\n\n")

                out_file.write(result)

    with open(os.path.join(target_dir, scalars_out_file), "w") as out_file:
        for scalar_def in scalars:
            out_file.write(scalar_def + "\n")


def generate_error_documentation(errors: Dict[str, ErrorInfo]) -> str:
    error_codes = list(errors.keys())
    error_codes.sort()
    lines = ['"""']
    lines += ["Documentation of possible error codes (alphabetical order)"]
    lines += ["----------------------------------------------------------"]
    for e_code in error_codes:
        info = errors[e_code]
        lines += [""]
        lines += [f"{e_code}:"]
        lines += break_line_to_list(info.msg, 80, False)
        if info.client_notes != "":
            new_line = f"Note for clients: {info.client_notes}"
            lines += break_line_to_list(new_line, 80, False)
    lines += ['"""']
    return "\n".join(lines)


def _parse_schema(schema: str) -> Tuple[List[str], Dict[str, str]]:
    """
    Parses the schema to extract the type definitions

    :return: list of scalars and dict containing the remaining definitions
    """
    scalars: List[str] = []
    definitions: Dict[str, str] = {}

    in_type = False
    current = ""
    name = ""
    for line in schema.split("\n"):
        # type definitions can contain an empty line (e.g. before a docstring)
        if in_type or line.strip() != "":
            current += break_line(line, GQL_STMT_LINE_LENGTH) + "\n"
            in_type = True

            # when a type is fully parsed, append it to the list/dict
            if line.strip() == "}":
                definitions[name] = current
                current = ""
                in_type = False

        # parse the line with the name declaration
        if in_type and not line.startswith(" "):
            first_word = line.split(" ")[0]
            if first_word == "scalar":
                scalars.append(current)
                current = ""
                in_type = False
            elif first_word in ["type", "input", "interface", "enum"]:
                name = line.split(" ")[1]
            elif first_word == "union":
                name = line.split(" ")[1]
                definitions[name] = current
                current = ""
                in_type = False
            elif first_word == "directive":
                name = line.split(" ")[1].split("(")[0]
                name = name[1].upper() + name[2:]
                definitions[name] = line + "\n"
                current = ""
                in_type = False

    return (scalars, definitions)


def _assemble_type_definitions(in_filename: str, types: Dict[str, str]) -> str:
    result = ""
    is_gql_type = False
    with open(in_filename, "r") as in_file:
        for line in in_file:
            # this is a bit wonky: it assumes the decorator uses only one line
            if line.strip().startswith("@gql") or line.strip().startswith(
                "@strawberry"
            ):
                is_gql_type = True
            elif line.strip() == "":
                is_gql_type = False
            else:
                words = re.split(r"\W+", line.strip())
                type_name = None
                if len(words) >= 2 and words[0] == "class" and is_gql_type:
                    type_name = words[1]
                elif (
                    "union" in line or "Annotated[" in line
                ) and words[0] in types:
                    type_name = words[0]
                if type_name is not None and type_name in types:
                    # we found a type definition in the .py file
                    result += types[type_name]
                    result += "\n"
                    del types[type_name]
                    is_gql_type = False

    return result
