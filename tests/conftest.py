import pytest

from squeak_api import cfg, initialize_decimal_context


@pytest.fixture(autouse=True, scope="session")
def init_config() -> None:
    initialize_decimal_context()
    cfg.initialize('squeak_api', "tests/config/minimal.cfg")
