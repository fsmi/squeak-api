from typing import Dict, Optional

from . import BillingInformation, FrontpageGenerator


class InvalidGenerator(FrontpageGenerator):
    def __init__(self, config: Dict[str, str]):
        pass

    def create_frontpage(
        self,
        tag: str,
        output_path: str,
        billing: Optional[BillingInformation] = None
    ) -> None:
        raise NotImplementedError("Frontpage generation not supported.")
