import uuid
from datetime import date
from shutil import which

import pikepdf
import pytest

from squeak_api import database
from squeak_api.database import examiners, faculties, lectures
from squeak_api.document import DocumentType, DocumentUpdateInput
from squeak_api.metadata import (MetadataBoolean, MetadataInputPair,
                                 MetadataList, MetadataString, MetaDefinition)
from squeak_api.metadata_handling import DocumentBasicData
from squeak_api.metadata_typing import parse_meta_type
from squeak_api.scalars import Semester, SemesterKind
from squeak_api.utils.general import new_tmp_path
from tests.test_db import create_examiner, create_lecture, setup_db

FACULTY_0 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_tex_metadata")
def setup_data():
    with database.connect() as con:
        con.execute(
            faculties.insert(),
            [{"faculty_id": FACULTY_0, "name": "Info"}],
        )
        con.execute(
            lectures.insert(),
            [
                create_lecture(LECTURE_0, "GBI", FACULTY_0),
                create_lecture(LECTURE_1, "\\invalid", FACULTY_0),
            ],
        )
        con.execute(
            examiners.insert(),
            [
                create_examiner(
                    EXAMINER_0, "Worsch", prename="Thomas", institute="ITI"
                ),
                create_examiner(
                    EXAMINER_1,
                    "Evil Examiner",
                    prename="\\evil",
                    institute="\\none",
                ),
            ],
        )
        con.commit()


def test_tex_excaping():
    metadata = pytest.importorskip("squeak_api.metadata_handling.tex_metadata")
    escape_tex = metadata.escape_tex

    assert (
        escape_tex("\\#&_%$~{}^")
        == r"\textbackslash{}\#\&\_\%\$\textasciitilde{}\{\}\textasciicircum{}"
    )
    assert (
        escape_tex("\\input{somefile}\n \\mycmd \\\\")
        == "\\textbackslash{}input\\{somefile\\}\n "
        "\\textbackslash{}mycmd \\textbackslash{}\\textbackslash{}"
    )


def test_create_tex_pdf():
    # this test is only executed if latexmk is installed
    if which("latexmk") is None:
        pytest.skip("latexmk is not installed")

    metadata = pytest.importorskip("squeak_api.metadata_handling.tex_metadata")
    TexMetadata = metadata.TexMetadata

    generator = TexMetadata({})
    assert generator.parameter_definitions() == {}

    path = f"{__package__}/resources/tex_template/test_transcript.tex"
    generator = TexMetadata({"oral_exam": path})
    assert DocumentType.ORAL_EXAM in generator.parameter_definitions()
    defs = generator.parameter_definitions()[DocumentType.ORAL_EXAM]
    assert len(defs) == 4
    assert (
        MetaDefinition(
            "examiner", False, parse_meta_type("str"), "the examiner"
        ) in defs
    )
    assert MetaDefinition("grade", False, parse_meta_type("str")) in defs
    assert MetaDefinition(
        "grade_appropriate", True, parse_meta_type("str")
    ) in defs

    data = DocumentBasicData(
        date=date.today(),
        semester=Semester(SemesterKind.WS, 23),
        type=DocumentType.ORAL_EXAM,
        lecture_ids=[LECTURE_0],
        examiner_ids=[EXAMINER_0],
        metadata={
            "examiner": MetadataString("Prof. X"),
            "grade": MetadataString("1,7"),
            "grade_appropriate": MetadataString("Dont know."),
        },
    )
    assert generator.should_generate_pdf(data)
    assert not generator.should_update_pdf(data, DocumentUpdateInput())
    assert generator.should_update_pdf(
        data, DocumentUpdateInput(delete_old_metadata=True)
    )
    assert not generator.should_update_pdf(
        data, DocumentUpdateInput(delete_old_metadata=False)
    )
    pair = MetadataInputPair(
        key="examiner", value=MetadataString("Prof. X")
    )
    assert generator.should_update_pdf(
        data, DocumentUpdateInput(metadata=[pair])
    )
    assert generator.should_update_pdf(
        data, DocumentUpdateInput(date=date.today())
    )
    assert generator.should_update_pdf(
        data, DocumentUpdateInput(semester=Semester(SemesterKind.SS, 23))
    )

    with new_tmp_path() as tmp_path:
        generator.generate_pdf_from_metadata(data, tmp_path)
        # we can't really check that the output is correct, but we can ensure
        # that no exception is thrown and that the output exists and is a PDF
        with pikepdf.open(tmp_path) as pdf:
            assert len(pdf.pages) == 1

        del data.metadata["grade_appropriate"]
        generator.generate_pdf_from_metadata(data, tmp_path)
        with pikepdf.open(tmp_path) as pdf:
            assert len(pdf.pages) == 1

        # test string escaping
        data.metadata["examiner"] = MetadataString("^b~cde")
        data.metadata["grade"] = MetadataString("_{$}%")
        data.metadata["escape_test"] = MetadataList(
            [MetadataString("_a{b$c}d% \\invalid"), MetadataBoolean(True)],
            True,
        )
        data.examiner_ids = [EXAMINER_1]
        data.lecture_ids = [LECTURE_1]
        generator.generate_pdf_from_metadata(data, tmp_path)
        with pikepdf.open(tmp_path) as pdf:
            assert len(pdf.pages) == 1
