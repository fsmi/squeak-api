"""Frontpage rendering via HTML."""

import logging
import re
import shutil
import subprocess
from os import path
from tempfile import TemporaryDirectory
from typing import Dict, List, Optional, Tuple

from jinja2 import (Environment, FileSystemLoader,  # type: ignore[import]
                    Template, Undefined)
from sqlalchemy import select  # type: ignore[import]

from squeak_api import database
from squeak_api.database import examiners, lectures
from squeak_api.document import DocumentType
from squeak_api.metadata import MetaDefinition
from squeak_api.metadata_typing import \
    parse_parameters_from_jinja_file  # type: ignore[import]
from squeak_api.utils.general import check_value_non_empty

from . import DocumentBasicData, MetadataHandler, UpdateInput

# functionality for escaping tex special characters
_tex_special_chars = r"~^\\#&_%${}"
_tex_replacements = {
    "~": "\\textasciitilde{}",
    "^": "\\textasciicircum{}",
    "\\": "\\textbackslash{}",
}
for c in _tex_special_chars:
    if c not in _tex_replacements:
        _tex_replacements[c] = f"\\{c}"
_TEX_SPECIAL_CHARS_REGEX = re.compile(f"[{_tex_special_chars}]")


def escape_tex(input: str) -> str:
    def replace(match: re.Match[str]) -> str:
        return _tex_replacements[match.group()]

    return _TEX_SPECIAL_CHARS_REGEX.sub(replace, input)


class TexMetadata(MetadataHandler):
    def __init__(self, config: Dict[str, str]):
        self.definition: Optional[
            Dict[DocumentType, List[MetaDefinition]]
        ] = None
        self.logger = logging.getLogger("TexMetadata")
        self.templates: Dict[DocumentType, Tuple[str, str, Template]] = {}
        for d_type in DocumentType.__members__.values():
            key = d_type.value.lower()
            if key in config:
                self.logger.debug(
                    f"Reading template file for {d_type.value}: {config[key]}"
                )

                check_value_non_empty(config[key], "documents", key)
                template_dir = path.abspath(path.dirname(config[key]))
                template_file = path.basename(config[key])

                # we initialize a jinja template from the template file
                env = Environment(
                    loader=FileSystemLoader(template_dir),
                    autoescape=False,  # input is not HTML
                    trim_blocks=True,
                    lstrip_blocks=True,
                    undefined=Undefined,
                )
                self.templates[d_type] = (
                    template_dir,
                    template_file,
                    env.get_template(template_file),
                )
        
        paths = [dir + file for (dir, file, _) in self.templates.values()]
        self.logger.info(
            f"Successfully read template files: {', '.join(paths)}"
        )

    def parameter_definitions(
        self,
    ) -> Dict[DocumentType, List[MetaDefinition]]:
        if self.definition is None:
            self.definition = {
                type: parse_parameters_from_jinja_file(path.join(dir, file))
                for type, (dir, file, _) in self.templates.items()
            }
            self.logger.info("Initialized parameter definitions")
            for d_type, params in self.definition.items():
                self.logger.debug(
                    f"{d_type.value}: [{', '.join(str(p) for p in params)}]"
                )
        return self.definition

    def should_generate_pdf(self, data: DocumentBasicData) -> bool:
        logging.debug(f"metadata templates: {str(self.templates.keys())}; len data.metadata: {len(data.metadata)}")
        return data.type in self.templates and len(data.metadata) > 0

    def should_update_pdf(
        self, old_data: DocumentBasicData, update: UpdateInput
    ) -> bool:
        return (
            update.type is not None
            or len(update.metadata or []) > 0
            or update.delete_old_metadata
            or (
                len(old_data.metadata) > 0
                and (
                    update.date is not None
                    or update.semester is not None
                    or update.examiner_ids is not None
                    or update.lecture_ids is not None
                )
            )
        )

    def generate_pdf_from_metadata(
        self,
        data: DocumentBasicData,
        output_path: str,
    ) -> None:
        (template_dir, template_file, template) = self.templates[data.type]
        # we need to create a temporary directory to run latexmk
        with TemporaryDirectory(delete=False) as tempdir:
            self.logger.debug("tex metadata tempdir: ", tempdir)
            shutil.copytree(template_dir, tempdir, dirs_exist_ok=True)
            temp_path = path.join(tempdir, template_file)

            with database.connect() as connection:
                stmt = (
                    select(lectures.c.name)
                    .select_from(lectures)
                    .where(lectures.c.lecture_id.in_(data.lecture_ids))
                )
                lecture_list = [
                    escape_tex(lec)
                    for lec in connection.execute(stmt).scalars()
                ]
                stmt = (
                    select(examiners.c.name, examiners.c.prename)
                    .select_from(examiners)
                    .where(examiners.c.examiner_id.in_(data.examiner_ids))
                )
                examiner_list = [
                    escape_tex(f"{row.prename} {row.name}").strip()
                    for row in connection.execute(stmt)
                ]
                assert len(lecture_list) > 0 and len(examiner_list) > 0

            # render the template, providing all necessary data
            rendered = template.render(
                date=data.date,
                semester=data.semester,
                examiners=examiner_list,
                lectures=lecture_list,
                # we need to escape all strings
                **{key: val.map_strings(escape_tex).to_python_val()
                   for key, val in data.metadata.items()},
            )
            with open(temp_path, "w") as rendered_file:
                rendered_file.write(rendered)
            filename = "output"
            latexmk_args = [
                "latexmk", "-pdf", "-f", "-silent",
                f"-jobname={filename}", template_file
            ]
            self.logger.debug(
                f"Calling latexmk: {subprocess.list2cmdline(latexmk_args)}"
            )
            tex_proc = subprocess.Popen(latexmk_args, cwd=tempdir)
            if tex_proc.wait() != 0:
                raise RuntimeError(  # pragma: no cover
                    "error generating PDF via latexmk"
                )
            shutil.move(path.join(tempdir, f"{filename}.pdf"), output_path)
