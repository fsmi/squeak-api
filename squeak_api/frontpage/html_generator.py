"""Frontpage rendering via HTML."""

import os
import shutil
from tempfile import TemporaryDirectory
from typing import Any, Dict, Optional

import pdfkit  # type: ignore[import]
from jinja2 import Environment, FileSystemLoader  # type: ignore[import]

from squeak_api.utils.general import check_value_non_empty

from . import BillingInformation, FrontpageGenerator, TaxType


class HTMLGenerator(FrontpageGenerator):
    """
    Creates a frontpage from a jinja2 HTML template (which is specified with
    the "template-path" config option).

    Anything regarding the actual content of the created frontpage is delegated
    to the template file. The generator only provides input variables for the
    template, renders it into an actual HTML file (in a temporary directory)
    and finally converts the HTML to PDF.
    """

    def __init__(self, config: Dict[str, str]):
        check_value_non_empty(
            config["template-path"], "printing", "template-path"
        )
        if not os.path.exists(config["template-path"]):
            raise ValueError("[printing] template-path: does not exist.")
        if not config["template-path"].endswith(".html"):
            raise ValueError("[printing] template-path: must be a HTML file.")

        self.template_dir = os.path.abspath(
            os.path.dirname(config["template-path"])
        )
        self.template_file = os.path.basename(config["template-path"])

        # we initialize a jinja template from the template file
        env = Environment(
            loader=FileSystemLoader(self.template_dir),
            autoescape=True,  # ensures that HTML is correctly escaped
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self.template = env.get_template(self.template_file)

    def create_frontpage(
        self,
        tag: str,
        output_path: str,
        billing: Optional[BillingInformation] = None,
    ) -> None:
        template_input: Dict[str, Any] = {"tag": tag}
        if billing:
            # collect template input variables for billing
            taxes = billing.taxes()
            billing_list = [
                {
                    "type": e.type.value,
                    "value": e.value,
                    "tax": e.tax.value,
                    "num_documents": e.num_documents,
                    "num_pages": e.num_pages,
                    "lecture": e.lecture,
                }
                for e in billing.entries
            ]
            template_input.update(
                billing=billing_list,
                date=billing.timestamp.date(),
                time=billing.timestamp.strftime("%H:%M"),
                full_tax=taxes.get(TaxType.FULL),
                reduced_tax=taxes.get(TaxType.REDUCED),
                sum=billing.sum(),
            )

        # we need to create a temporary directory because pdfkit can
        # unfortunately not access referenced files (such as images) when
        # directly rendering from a string
        with TemporaryDirectory() as tempdir:
            shutil.copytree(self.template_dir, tempdir, dirs_exist_ok=True)
            temp_path = os.path.join(tempdir, self.template_file)

            # render the template, providing all necessary data
            rendered = self.template.render(template_input)
            with open(temp_path, "w") as rendered_file:
                rendered_file.write(rendered)

            # create pdf from html file
            pdfkit.from_file(
                temp_path, output_path, options={"allow": tempdir}
            )
