import pytest

from squeak_api import cfg


@pytest.fixture(autouse=True, scope="session")
def init_config() -> None:
    cfg.initialize('squeak_api', "tests/config/minimal.cfg")
