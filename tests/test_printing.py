import os
import re
import uuid
from datetime import datetime
from decimal import Decimal

import pikepdf
import pytest

from squeak_api.frontpage import BillingEntry, BillingInformation, TaxType
from squeak_api.scalars import Money

from .utils.general import tempdir

MINIMAL_PDF = os.path.abspath(f"{__package__}/resources/minimal.pdf")
DOCUMENT_PDF = os.path.abspath(f"{__package__}/resources/document.pdf")

PRINTER_0 = uuid.uuid4()
PRINTER_1 = uuid.uuid4()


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


def test_create_frontpage():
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

        billing = BillingInformation(datetime.now(), [
            BillingEntry.print(Money(Decimal("1.20")), TaxType.FULL, 10, 100),
            BillingEntry.print(Money(Decimal(0)), TaxType.REDUCED, 0, 0),
            BillingEntry.deposit(Money(Decimal(5)), "Lineare Algebra I"),
            BillingEntry.donation(Money(Decimal("0.4"))),
        ])
        assert billing.sum() == Money(Decimal("6.60"))
        assert billing.taxes() == {TaxType.FULL: Money(Decimal("0.19"))}
        generator.create_frontpage("abc", "frontpage_3.pdf", billing)
