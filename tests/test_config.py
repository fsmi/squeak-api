import re

import pytest

from squeak_api.config import Config

from .utils.config import override_config


def test_initialize():
    cfg = Config()
    assert not cfg.initialized

    cfg.initialize("squeak_api", "tests/config/minimal.cfg")
    assert cfg.initialized
    assert cfg.general.site_name == "Squeak", "Defaults not set"
    assert cfg.general.secret_key == "minimal.cfg secret-key", (
        "Custom values not set"
    )


def test_not_enough_config():
    """
    Some values must be set in the config
    """
    cfg = Config()
    with pytest.raises(
        ValueError,
        match=re.escape("[general] secret-key: must not be empty."),
    ):
        cfg.initialize("squeak_api", "tests/config/empty.cfg")


def test_missing_dsn_in_config():
    """
    Some values must be set in the config
    """
    cfg = Config()
    with pytest.raises(
        ValueError,
        match=re.escape("[database] dsn: must not be empty."),
    ):
        cfg.initialize("squeak_api", "tests/config/secret_key.cfg")


def test_invalid_upload_types_in_config():
    """
    Invalid syntax for allowed upload types
    """
    cfg = Config()
    with pytest.raises(
        ValueError,
        match=re.escape("[documents] allowed-upload-types"),
    ):
        cfg.initialize(
            "squeak_api",
            [
                "tests/config/minimal.cfg",
                "tests/config/invalid_upload_types.cfg",
            ],
        )


def test_invalid_list_in_config():
    """
    Test invalid enum list of default permissions
    """
    cfg = Config()
    with pytest.raises(
        ValueError,
        match=re.escape("[auth] default_permissions must have the format"),
    ):
        cfg.initialize("squeak_api", [
            "tests/config/minimal.cfg",
            "tests/config/invalid_list.cfg",
        ])


def test_invalid_bool_in_config():
    """
    Test invalid bool in [printing]
    """
    cfg = Config()
    with pytest.raises(
        ValueError,
        match=re.escape("[printing] print-frontpage:"),
    ):
        cfg.initialize("squeak_api", [
            "tests/config/minimal.cfg",
            "tests/config/invalid_bool.cfg",
        ])


def test_invalid_log_level_in_config():
    cfg = Config()
    with pytest.raises(
        ValueError,
        match=re.escape("[general] log-level:"),
    ):
        cfg.initialize("squeak_api", [
            "tests/config/minimal.cfg",
            "tests/config/invalid_log_level.cfg",
        ])


def test_log_file():
    cfg = Config()
    cfg.initialize("squeak_api", [
        "tests/config/minimal.cfg",
        "tests/config/log_file.cfg",
    ])
    assert cfg.general.log_file == "logfile"


def test_invalid_printing_flags():
    """
    Test invalid flags in [printing]
    """
    cfg = Config()
    with pytest.raises(
        ValueError,
        match=re.escape("[printing] print-billing implies print-frontpage"),
    ):
        cfg.initialize("squeak_api", [
            "tests/config/minimal.cfg",
            "tests/config/invalid_printing_flags.cfg",
        ])


def test_config_check_prices():
    """
    Test invalid flags in [printing]
    """
    cfg = Config()
    cfg.initialize("squeak_api", [
        "tests/config/minimal.cfg",
        "tests/config/valid_price.cfg",
    ])
    with pytest.raises(
        ValueError,
        match=re.escape("[pricing] price has too many digits"),
    ):
        cfg.initialize("squeak_api", [
            "tests/config/minimal.cfg",
            "tests/config/invalid_price.cfg",
        ])


def test_no_config():
    """
    A config file that doesn't exist is not an error

    (But the missing secret-key still is)
    """
    cfg = Config()
    with pytest.raises(
        ValueError,
        match=re.escape("[general] secret-key: must not be empty."),
    ):
        cfg.initialize("squeak_api", "tests/config/nonexistent_file")


def test_multiple_config():
    """
    Multiple configuration files can be given.
    They might not exist
    """
    cfg = Config()
    cfg.initialize("squeak_api", [
        "tests/config/minimal.cfg",
        "tests/config/nonexistent_file",
        "tests/config/empty.cfg",
        "tests/config/sitename.cfg",
        "tests/not/even/a/folder/.cfg",
    ])
    assert cfg.initialized

    assert cfg.general.site_name == "Testsuite"
    assert cfg.general.secret_key == "minimal.cfg secret-key"


def test_overwrite_config():
    """
    Later files override earlier
    """
    cfg = Config()
    cfg.initialize("squeak_api", [
        "tests/config/minimal.cfg",
        "tests/config/advanced.cfg",
        "tests/config/sitename.cfg",
    ])

    assert cfg.general.site_name == "Testsuite"
    assert cfg.general.secret_key == "advanced.cfg secret-key"


class TestUtils:
    def test_override_config(self):
        from squeak_api import cfg

        assert cfg.general.site_name == "Squeak"
        with override_config({'general.site_name': "Override"}):
            assert cfg.general.site_name == "Override"
        assert cfg.general.site_name == "Squeak"

    def test_override_config_simple(self):
        from squeak_api import cfg

        assert cfg.general.site_name == "Squeak"
        with override_config('general.site_name', "Override"):
            assert cfg.general.site_name == "Override"
        assert cfg.general.site_name == "Squeak"
