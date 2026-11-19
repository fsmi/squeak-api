import os
import re
import uuid
from datetime import datetime
from decimal import Decimal

import pikepdf
import pytest

from squeak_api import database
from squeak_api.database import printers
from squeak_api.files.default_file_handler import DefaultFileHandler
from squeak_api.frontpage import (BillingEntry, BillingInformation, EntryType,
                                  TaxRate)
from squeak_api.scalars import Money

from .test_db import setup_db
from .utils.general import tempdir

MINIMAL_PDF = os.path.abspath(f"{__package__}/resources/minimal.pdf")
DOCUMENT_PDF = os.path.abspath(f"{__package__}/resources/document.pdf")
TEXTFILE = os.path.abspath(f"{__package__}/resources/textfile")

PRINTER_0 = uuid.uuid4()
PRINTER_1 = uuid.uuid4()
PRINTER_2 = uuid.uuid4()
PRINTER_3 = uuid.uuid4()


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_printing")
def setup_data():
    with database.connect() as con:
        con.execute(
            printers.insert(),
            [
                {"printer_id": PRINTER_0, "display_name": "Test1", "data": {}},
                {
                    "printer_id": PRINTER_1,
                    "display_name": "Test2",
                    "data": {"cups_name": "unavailable"}
                },
                {
                    "printer_id": PRINTER_2,
                    "display_name": "INVALID",
                    "data": {"cups_name": "invalid", "user_id": "-"},
                },
                {
                    "printer_id": PRINTER_3,
                    "display_name": "PDF",
                    "data": {
                        "cups_name": "PDF", "user_id": "0", "doc:TRAY": "TRAY1"
                    },
                },
            ],
        )
        con.commit()


def test_html_generator_invalid_config():
    # this test is only executed if pdfkit is installed
    # (which requires the wkhtmltopdf package)
    pytest.importorskip("pdfkit")
    from squeak_api.frontpage.html_generator import HTMLGenerator

    path = f"{__package__}/resources/frontpage"
    with pytest.raises(
        ValueError, match=re.escape("[printing] template-path")
    ):
        HTMLGenerator({"template-path": f"{path}/non_existing"})
    with pytest.raises(
        ValueError, match=re.escape("[printing] template-path")
    ):
        HTMLGenerator({"template-path": f"{path}/invalid_template"})


def test_create_frontpage_html():
    # this test is only executed if pdfkit is installed
    # (which requires the wkhtmltopdf package)
    pytest.importorskip("pdfkit")
    from squeak_api.frontpage.html_generator import HTMLGenerator

    generator = HTMLGenerator(
        {"template-path": f"{__package__}/resources/frontpage/frontpage.html"}
    )

    with tempdir():
        # we can't really check that the output is correct, but we can ensure
        # that no exception is thrown and that the output exists and is a PDF
        generator.create_frontpage("", "frontpage_1.pdf")
        pikepdf.open("frontpage_1.pdf")

        generator.create_frontpage(
            '<img src="/nonexisting_file">', "frontpage_2.pdf"
        )
        pikepdf.open("frontpage_2.pdf")

        zero = Money(Decimal(0))
        billing = BillingInformation(datetime.now(), [
            BillingEntry.print(
                Money(Decimal("1.20")),
                Money(Decimal("1.01")),
                TaxRate.FULL, 10, 100,
            ),
            BillingEntry.print(zero, zero, TaxRate.REDUCED, 0, 0),
            BillingEntry.general(
                EntryType.DEPOSIT,
                Money(Decimal(5)),
                Money(Decimal(5)),
                TaxRate.NONE,
                "Lineare Algebra I",
            ),
            BillingEntry.donation(Money(Decimal("0.4"))),
        ])
        assert billing.sum() == Money(Decimal("6.60"))
        assert billing.taxes() == {TaxRate.FULL: Money(Decimal("0.19"))}
        generator.create_frontpage("abc", "frontpage_3.pdf", billing)

def test_create_frontpage_latex():
    from squeak_api.frontpage.latex_generator import LatexGenerator

    generator = LatexGenerator(
        {"template-path": f"{__package__}/resources/frontpage/frontpage.tex"}
    )

    with tempdir():
        # we can't really check that the output is correct, but we can ensure
        # that no exception is thrown and that the output exists and is a PDF
        generator.create_frontpage("", "frontpage_1.pdf")
        pikepdf.open("frontpage_1.pdf")

        generator.create_frontpage(
            '\\textbf{HACKED}', "frontpage_2.pdf"
        )
        pikepdf.open("frontpage_2.pdf")

        zero = Money(Decimal(0))
        billing = BillingInformation(datetime.now(), [
            BillingEntry.print(
                Money(Decimal("1.20")),
                Money(Decimal("1.01")),
                TaxRate.FULL, 10, 100,
            ),
            BillingEntry.print(zero, zero, TaxRate.REDUCED, 0, 0),
            BillingEntry.general(
                EntryType.DEPOSIT,
                Money(Decimal(5)),
                Money(Decimal(5)),
                TaxRate.NONE,
                "Lineare Algebra I",
            ),
            BillingEntry.donation(Money(Decimal("0.4"))),
        ])
        assert billing.sum() == Money(Decimal("6.60"))
        assert billing.taxes() == {TaxRate.FULL: Money(Decimal("0.19"))}
        generator.create_frontpage("abc", "frontpage_3.pdf", billing)

def test_available():
    cups_pcl5 = pytest.importorskip("squeak_api.printing.cups_pcl5")

    cups_conn = cups_pcl5.CupsPCL5(
        {
            "options-prefix-frontpage": "",
            "options-prefix-documents": "",
            "duplex": "True",
        }
    )
    with pytest.raises(ValueError):
        cups_conn.printer_available(PRINTER_0)
    with pytest.raises(ValueError):
        cups_conn.printer_available(PRINTER_1)
    assert not cups_conn.printer_available(PRINTER_2)


def test_print_to_pdf():
    # this test is only executed if the cups-pdf package is installed and
    # configured such that a printer "PDF" is available (which is the default)
    cups_pcl5 = pytest.importorskip("squeak_api.printing.cups_pcl5")

    cups_conn = cups_pcl5.CupsPCL5(
        {
            "options-prefix-frontpage": "",
            "options-prefix-documents": "",
            "duplex": "True",
        }
    )
    if not cups_conn.printer_available(PRINTER_3):
        pytest.skip()

    with tempdir():
        file_handler = DefaultFileHandler({
            "file-path": ".", "media-base-url": ""
        })

        doc_1 = uuid.uuid4()
        doc_2 = uuid.uuid4()
        with open(MINIMAL_PDF, "rb") as minimal, open(
            DOCUMENT_PDF, "rb"
        ) as document:
            file_handler.set_file(doc_1, minimal.read())
            file_handler.set_file(doc_2, document.read())

        # we can't really check whether the output is correct, thus we only
        # ensure that there is no error
        cups_conn.print_exams(file_handler, PRINTER_3, "A", None, [doc_1])
        with open(MINIMAL_PDF, "rb") as minimal:
            cups_conn.print_exams(file_handler, PRINTER_3, "B", minimal, [])

        cups_conn = cups_pcl5.CupsPCL5(
            {
                "options-prefix-frontpage": "",
                "options-prefix-documents": "doc:",
                "duplex": "True",
            }
        )
        cups_conn.print_exams(
            file_handler, PRINTER_3, "C", None, [doc_1, doc_2]
        )

        # test cache invalidation
        file_handler.get_file(doc_2, cups_pcl5.CACHED_FILE)
        with open(MINIMAL_PDF, "rb") as minimal:
            file_handler.set_file(doc_2, minimal.read())
        cups_conn.document_updated(file_handler, doc_2)
        with pytest.raises(FileNotFoundError):
            file_handler.get_file(doc_2, cups_pcl5.CACHED_FILE)

        cups_conn.print_exams(file_handler, PRINTER_3, "D", None, [doc_2])

        with open(TEXTFILE, "rb") as txt, pytest.raises(ValueError):
            cups_conn.print_exams(file_handler, PRINTER_3, "Err", txt, [])

import time
def test_prepare_documents_for_printing():
    # this test is only executed if the cups-pdf package is installed and
    # configured such that a printer "PDF" is available (which is the default)
    cups_pcl5 = pytest.importorskip("squeak_api.printing.cups_pcl5")

    cups_conn = cups_pcl5.CupsPCL5(
        {
            "options-prefix-frontpage": "",
            "options-prefix-documents": "",
            "duplex": "True",
        }
    )

    with tempdir():
        file_handler = DefaultFileHandler({
            "file-path": ".", "media-base-url": ""
        })

        doc_1 = uuid.uuid4()
        doc_2 = uuid.uuid4()
        with open(MINIMAL_PDF, "rb") as minimal, open(
            DOCUMENT_PDF, "rb"
        ) as document:
            file_handler.set_file(doc_1, minimal.read())
            file_handler.set_file(doc_2, document.read())

        start_time = time.time_ns()
        cups_conn.prepare_document(file_handler, doc_1)
        time_1 = time.time_ns() - start_time
        cups_conn.prepare_document(file_handler, doc_2)

        start_time = time.time_ns()
        cups_conn.prepare_document(file_handler, doc_1)
        time_2 = time.time_ns() - start_time
        # in the last case, the file should already exist and be a lot faster
        assert time_1 / time_2 > 1.5