import pytest
import os
from squeak_api import cfg, initialize_decimal_context

os.environ["VARIANT"] = "test"


@pytest.fixture(autouse=True, scope="session")
def init_config() -> None:
    initialize_decimal_context()
    cfg.initialize('squeak_api', "tests/config/minimal.cfg")
