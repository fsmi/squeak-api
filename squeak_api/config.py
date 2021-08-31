from __future__ import annotations

from configparser import ConfigParser
from dataclasses import dataclass
from importlib import resources
from typing import Iterable, Union

from .utils.typing import AnyPath


@dataclass
class Config:
    """
    Holds the application configuration.

    Access should generally occur through the instance at
    :data:`squeak_api.cfg`.

    Before an instance has been initialized only access to the
    :attr:`initialized` and :meth:`initialize` members are valid.
    This should only be a concern during application startup.
    """
    general: GeneralConfig
    database: DatabaseConfig

    def __init__(self) -> None:
        self._init = False

    @property
    def initialized(self) -> bool:
        """
        Whether the configuration has been initialized
        """
        return self._init

    def initialize(
        self, import_name: str, filenames: Union[AnyPath, Iterable[AnyPath]]
    ) -> None:
        """
        Initializes the configuration

        :param import_name: ``__name__``, used to locate the file containing
            the default configuration values
        :param filenames: file or list of files to load user configuration from
        """
        cfg = ConfigParser()
        with resources.open_text(import_name, "defaults.cfg") as defaults:
            cfg.read_file(defaults)
        cfg.read(filenames)

        general = GeneralConfig._parse(cfg)
        database = DatabaseConfig._parse(cfg)

        # Set config at the end, so that any parsing error will prevent the
        # config from being updated
        self.general = general
        self.database = database
        self._init = True


@dataclass
class GeneralConfig:
    #: public name of the site this application is running for
    site_name: str

    #: secret key used for signing data passed through untrusted hands
    #: (e.g. cookies)
    secret_key: str

    def __init__(
        self, *,
        site_name: str,
        secret_key: str,
    ):
        if not secret_key:
            raise ValueError("[general] secret-key: must not be empty.")

        self.site_name = site_name
        self.secret_key = secret_key

    @staticmethod
    def _parse(cfg: ConfigParser) -> GeneralConfig:
        s = cfg["general"]
        return GeneralConfig(
            site_name=s["site-name"],
            secret_key=s["secret-key"],
        )


@dataclass
class DatabaseConfig:
    #: psql connection string for the database
    dsn: str

    def __init__(
        self, *,
        dsn: str,
    ):
        if not dsn:
            raise ValueError("[database] dsn: must not be empty.")

        self.dsn = dsn

    @classmethod
    def _parse(cls, cfg: ConfigParser) -> DatabaseConfig:
        s = cfg["database"]
        return cls(dsn=s["dsn"])
