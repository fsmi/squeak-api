from __future__ import annotations

from configparser import ConfigParser
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from importlib import resources
from typing import TYPE_CHECKING, Iterable, Union, cast

from .scalars import Money, MoneyType
from .utils.gql_annotations import gql_enum, gql_type
from .utils.typing import AnyPath


@gql_enum
class RoundingMode(Enum):
    """
    Available Rounding Modes.
    New modes might be added, so a client must handle the case, that it doesn't
    know about a rounding mode.
    """

    AWAY_FROM_ZERO = "AWAY_FROM_ZERO"
    TOWARDS_ZERO = "TOWARDS_ZERO"
    HALF_AWAY_FROM_ZERO = "HALF_AWAY_FROM_ZERO"

    @classmethod
    def parse(cls, s: str) -> RoundingMode:
        return cls(s.upper().replace(" ", "_").replace("-", "_"))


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
    pricing: PricingConfig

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
        pricing = PricingConfig._parse(cfg)

        # Set config at the end, so that any parsing error will prevent the
        # config from being updated
        self.general = general
        self.database = database
        self.pricing = pricing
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


@dataclass
class PricingConfig:
    currency: CurrencyConfig
    price: PriceConfig

    @classmethod
    def _parse(cls, cfg: ConfigParser) -> PricingConfig:
        s = cfg["pricing"]
        return cls(
            currency=CurrencyConfig(
                s["currency-code"],
                s["currency-symbol"],
                s.getint("currency-minor-digits"),
            ),
            price=PriceConfig(
                MoneyType(Decimal(s["price-order"])),
                MoneyType(Decimal(s["price-document"])),
                MoneyType(Decimal(s["price-page"])),
                RoundingMode.parse(s["rounding-mode"]),
                MoneyType(Decimal(s["rounding-target"])),
            ),
        )


@gql_type
class CurrencyConfig:
    code: str
    symbol: str
    minor_digits: int

    def __init__(self, code: str, symbol: str, minor_digits: int):
        if minor_digits < 0:
            raise ValueError(
                "[pricing] currency-minor-digits must not be negative"
            )

        self.code = code
        self.symbol = symbol
        self.minor_digits = minor_digits

    @property
    def minor_fraction(self) -> int:
        return cast(int, 10**self.minor_digits)


@gql_type
class PriceConfig:
    per_order: Money
    per_document: Money
    per_page: Money

    rounding_mode: RoundingMode
    rounding_target: Money

    if TYPE_CHECKING:
        def __init__(
            self,
            per_order: MoneyType,
            per_document: MoneyType,
            per_page: MoneyType,
            rounding_mode: RoundingMode,
            rounding_target: MoneyType,
        ): ...
