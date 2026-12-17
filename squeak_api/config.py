from __future__ import annotations

import decimal
import logging
import os
from configparser import ConfigParser, SectionProxy
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from importlib import import_module, resources
from typing import Any, Dict, Iterable, List, Optional, Set, Union, cast, TypedDict, Tuple
import json
import ipaddress
import re

from squeak_api.metadata_handling import MetadataHandler
from squeak_api.metadata_typing import MetaDefinition

from .accounting.cash_register import AbstractCashRegisterProvider
from .auth import UserRoles
from .auth_providers import AuthProvider
from .document import DocumentType
from .files import ORIGINAL, PREVIEW, PROCESSED, FileHandler
from .frontpage import FrontpageGenerator
from .permission import Permission
from .printing import PrinterConnection
from .rewards import UploadRewardPolicy
from .scalars import Language, Money
from .utils.general import (bool_from_str, check_value_non_empty,
                            str_to_enum_list, str_to_list, none_if_empty)
from .utils.gql_annotations import gql_enum, gql_field, gql_type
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

    def to_decimal_mode(self) -> str:
        if self == RoundingMode.AWAY_FROM_ZERO:
            return decimal.ROUND_UP
        elif self == RoundingMode.TOWARDS_ZERO:
            return decimal.ROUND_DOWN
        else:
            assert self == RoundingMode.HALF_AWAY_FROM_ZERO
            return decimal.ROUND_HALF_UP

    @classmethod
    def parse(cls, s: str) -> RoundingMode:
        return cls(s.upper().replace(" ", "_").replace("-", "_"))


@gql_type
class Prices:
    exams: Money
    deposits: Money
    donation: Money
    total: Money

    def __init__(self, exams: Money, donation: Money, total: Money):
        self.exams = exams
        self.deposits = total - exams - donation
        self.donation = donation
        self.total = total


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
    documents: DocumentsConfig
    rewards: RewardsConfig
    accounting: AccountingConfig
    files: FilesConfig
    printing: PrintingConfig
    cleanup: CleanupConfig
    auth: AuthConfig

    def __init__(self) -> None:
        self._init = False

    @property
    def initialized(self) -> bool:
        """
        Whether the configuration has been initialized
        """
        return self._init

    @staticmethod
    def _initialize_logging(
        filenames: Union[AnyPath, Iterable[AnyPath]], general: GeneralConfig
    ) -> None:
        logging.basicConfig(
            filename=general.log_file,
            level=general.log_level,
            format="%(asctime)s %(levelname)s(%(name)s):%(message)s",
        )

        # output first log message with location of config as early as possible
        if isinstance(filenames, (str, bytes, os.PathLike)):
            filenames = [filenames]
        logging.info(
            "Logging initialized. Reading config from: "
            f"{', '.join(str(os.path.abspath(f)) for f in filenames)}"
        )

        # ensure that no passwords are logged
        def filter_secrets(record: logging.LogRecord) -> bool:
            message = str(record.msg)
            return "login" not in message and "password" not in message

        logger = logging.getLogger("strawberry.execution")
        logger.addFilter(filter_secrets)

    def initialize(
        self, import_name: str, filenames: Union[AnyPath, Iterable[AnyPath]]
    ) -> None:
        """
        Initializes the configuration

        :param import_name: ``__name__``, used to locate the file containing
            the default configuration values
        :param filenames: file or list of files to load user configuration from
        """
        cfg = ConfigParser(delimiters=("=",),)
        with resources.files(import_name).joinpath(
            # for some reason, old mypy versions (wrongly) report an error here
            "defaults.cfg"  # type: ignore[arg-type]
        ).open("r") as defaults:
            cfg.read_file(defaults)
        cfg.read(filenames)

        general = GeneralConfig._parse(cfg)
        # initialize logger as early as possible, to allow e.g. logging in
        # plugin initialization
        self._initialize_logging(filenames, general)

        database = DatabaseConfig._parse(cfg)
        pricing = PricingConfig._parse(cfg)
        documents = DocumentsConfig._parse(cfg)
        rewards = RewardsConfig._parse(cfg)
        accounting = AccountingConfig._parse(cfg)
        files = FilesConfig._parse(cfg)
        printing = PrintingConfig._parse(cfg)
        auth = AuthConfig._parse(cfg)
        printing = PrintingConfig._parse(cfg)
        cleanup = CleanupConfig._parse(cfg)

        # Set config at the end, so that any parsing error will prevent the
        # config from being updated
        self.general = general
        self.database = database
        self.pricing = pricing
        self.documents = documents
        self.rewards = rewards
        self.accounting = accounting
        self.files = files
        self.printing = printing
        self.auth = auth
        self.printing = printing
        self.cleanup = cleanup
        self._init = True

        self.documents.initialize_plugin()


# It seems this can't be statically typed at the moment:
# https://github.com/python/mypy/issues/5374
def load_class_from_path(
    orig_path: str,
    cls: type,
    config: Union[SectionProxy, Dict[str, Any]],
    **kwargs
) -> Any:
    path, _, cls_name = orig_path.rpartition(".")
    mod = import_module(path)
    loaded_class = getattr(mod, cls_name)

    # we cast the config to a dict, so that plugins can assume they receive
    # a dict for initialization
    instance = loaded_class(dict(config), **kwargs)
    assert isinstance(instance, cls)

    return instance


def get_config_sections(name: str, cfg: ConfigParser) -> Dict[str, Any]:
    """
    Returns the config section with given name as well as
    all subsections (which are sections with the prefix 'name::')
    """
    s: Dict[str, Any] = dict(cfg.items(name))

    # find all subsections
    for sect_name, _ in cfg.items():
        if not sect_name.startswith(f"{name}::"):
            continue

        # remove parent section name
        sect_name_nopref = sect_name[(len(name) + 2):]

        # insert subsection content into s
        s[sect_name_nopref] = dict(cfg.items(sect_name))

    return s


@dataclass
class GeneralConfig:
    #: public name of the site this application is running for
    site_name: str

    #: base URL of the site
    base_url: str

    #: secret key used for signing data passed through untrusted hands
    #: (e.g. cookies)
    secret_key: str

    #: if true, perform database integrity check at startup
    integrity_check: bool

    #: log file (None means stderr)
    log_file: Optional[str]
    log_level: int

    def __init__(
        self, *,
        site_name: str,
        base_url: str,
        secret_key: str,
        integrity_check: bool,
        log_file: str,
        log_level: int,
    ):
        check_value_non_empty(secret_key, "general", "secret-key")
        self.site_name = site_name
        self.base_url = base_url
        self.secret_key = secret_key
        self.integrity_check = integrity_check
        if log_file == "":
            self.log_file = None
        else:
            self.log_file = log_file
        self.log_level = log_level

    @staticmethod
    def _parse(cfg: ConfigParser) -> GeneralConfig:
        s = cfg["general"]
        # this is actually how the python docs recommend parsing the log level
        # (https://docs.python.org/3/howto/logging.html)
        numeric_level = getattr(logging, s["log-level"].upper(), None)
        if not isinstance(numeric_level, int):
            raise ValueError(
                f"[general] log-level: invalid value: {s['log-level']} "
                "(use DEBUG, INFO or ERROR instead)"
            )
        integrity_check = bool_from_str(
            s["integrity-check-at-startup"], "general",
            "integrity-check-at-startup",
        )
        return GeneralConfig(
            site_name=s["site-name"],
            base_url=s["base-url"],
            secret_key=s["secret-key"],
            integrity_check=integrity_check,
            log_file=s.get("log-file", ""),
            log_level=numeric_level,
        )


@dataclass
class DatabaseConfig:
    #: psql connection string for the database
    url: str

    def __init__(
        self, *,
        url: str,
    ):
        check_value_non_empty(url, "database", "url")
        self.url = url

    @classmethod
    def _parse(cls, cfg: ConfigParser) -> DatabaseConfig:
        s = cfg["database"]
        return cls(url=s["url"])


@dataclass
class PricingConfig:
    currency: CurrencyConfig
    price: PriceConfig

    @classmethod
    def _parse(cls, cfg: ConfigParser) -> PricingConfig:
        s = cfg["pricing"]
        currency = CurrencyConfig(
            s["currency-code"],
            s["currency-symbol"],
            int(s["currency-minor-digits"]),
        )
        return cls(
            currency=currency,
            price=PriceConfig(
                Money(Decimal(s["price-order"])),
                Money(Decimal(s["price-document"])),
                Money(Decimal(s["price-page"])),
                Money(Decimal(s["price-oral-exam-deposit"])),
                RoundingMode.parse(s["rounding-mode"]),
                Money(Decimal(s["rounding-target"])),
                currency.minor_fraction,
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
    per_oral_exam_deposit: Money = gql_field(
        """Price of deposit that is taken for transcripts of oral exams."""
    )

    rounding_mode: RoundingMode
    rounding_target: Money = gql_field(
        """We round to a multiple of this value."""
    )

    def calculate_price(
        self,
        num_documents: int,
        num_pages: int,
        num_oral_exam_deposits: int,
        donation: Money = Money(Decimal(0)),
    ) -> Prices:
        exams = Money(
            self.per_page.value * num_pages
            + self.per_document.value * num_documents
            + (self.per_order.value if num_documents > 0 else 0)
        )
        total = exams + Money(
            self.per_oral_exam_deposit.value * num_oral_exam_deposits
        )
        return Prices(
            exams.round(self.rounding_target, self.rounding_mode),
            donation,
            total.round(self.rounding_target, self.rounding_mode) + donation,
        )

    def __init__(
        self,
        per_order: Money,
        per_document: Money,
        per_page: Money,
        per_oral_exam_deposit: Money,
        rounding_mode: RoundingMode,
        rounding_target: Money,
        currency_minor_fraction: int,
    ):
        if rounding_target.value <= 0:
            raise ValueError("[pricing] rounding-target must be positive")

        self.per_order = per_order
        self.per_document = per_document
        self.per_page = per_page
        self.per_oral_exam_deposit = per_oral_exam_deposit
        self.rounding_mode = rounding_mode
        self.rounding_target = rounding_target
        self.check_valid_prices(
            [per_order, per_document, per_page, per_oral_exam_deposit],
            currency_minor_fraction,
        )

    def check_valid_prices(
        self, prices: List[Money], currency_minor_fraction: int
    ) -> None:
        for p in prices:
            val = p.value * currency_minor_fraction * Money.FRACTION
            if val != val.to_integral_value():
                raise ValueError(
                    f"[pricing] price has too many digits: {p.value}"
                )


@gql_type
class DocumentsConfig:
    allowed_languages: List[Language] = gql_field(
        """Languages that are allowed for documents."""
    )
    allowed_upload_types: List[DocumentType] = gql_field(
        """Document types that are allowed for uploads."""
    )
    allowed_exam_request_types: List[DocumentType] = gql_field(
        """Document types that are allowed for exam requests."""
    )
    metadata_opt_out_allowed: bool = gql_field(
        """
        If true, it is allowed to create documents without any metadata
        although there are required metadata keys for the document type.
        """
    )

    @gql_field(name="metadataDefinition")
    def metadata_definition_gql(
        self, document_type: DocumentType
    ) -> List[MetaDefinition]:
        """
        The metadata definition for the specified document type (empty list if
        no metadata is supported).

        The definition is a list of key-value pairs, where some keys may be
        optional. For a document of this type, a value must be provided for
        each of the required keys (except if opt-out is allowed).

        Note: The types of the keys are only represented as strings and not
        really intended for dynamic interpretation. Instead, it is expected
        that clients either configure or hardcode which input is required for
        which key (based on this endpoint).

        See also: MetaDefinition, MetadataInput.
        """

        return list(self.metadata_definition(document_type).values())

    def __init__(
        self,
        allowed_languages: List[Language],
        allowed_upload_types: List[DocumentType],
        allowed_exam_request_types: List[DocumentType],
        metadata_opt_out_allowed: bool,
        metadata_require_description: bool,
        metadata_handler: MetadataHandler,
        metadata_prefix: str,
        metadata_value_max_size: int,
    ):
        check_value_non_empty(metadata_prefix, "documents", "metadata-prefix")
        self.allowed_languages = allowed_languages
        self.allowed_upload_types = allowed_upload_types
        self.allowed_exam_request_types = allowed_exam_request_types
        self.metadata_opt_out_allowed = metadata_opt_out_allowed
        self.metadata_require_description = metadata_require_description

        # not exposed through GQL:
        self.metadata_handler = metadata_handler
        self.metadata_prefix = metadata_prefix
        self.metadata_value_max_size = metadata_value_max_size

    def initialize_plugin(self) -> None:
        # we don't do this in __init__, so that the config parsing can be
        # completed before this is called
        defs = self.metadata_handler.parameter_definitions()
        self.metadata_defs: Dict[DocumentType, Dict[str, MetaDefinition]] = {
            d_type: {d.key: d for d in list} for d_type, list in defs.items()
        }
        # check consistency between different document types and whether
        # descriptions are present
        all_keys: Set[str] = set()
        for param_def in self.metadata_defs.values():
            all_keys.update(param_def)
            if self.metadata_require_description:
                for key, meta_datum in param_def.items():
                    if meta_datum.description.strip() == "":
                        raise ValueError(
                            f'No description for metadata key "{key}", but '
                            "the config requires a description for each key!"
                        )
        for key in all_keys:
            type = None
            for param_def in self.metadata_defs.values():
                if key in param_def and type is None:
                    type = param_def[key].type
                elif key in param_def and type != param_def[key].type:
                    raise ValueError(
                        f'Inkonsistent types for metadata key "{key}": {type},'
                        f" {param_def[key].type}. If the same key is used for"
                        " multiple document types, the type must be equal!"
                    )

    def metadata_definition(
        self, d_type: DocumentType
    ) -> Dict[str, MetaDefinition]:
        assert isinstance(d_type, DocumentType)
        return self.metadata_defs.get(d_type, {})

    @staticmethod
    def _parse(cfg: ConfigParser) -> DocumentsConfig:
        s = cfg["documents"]
        allowed_languages = str_to_list(
            s["allowed-languages"],
            error_msg='[documents] allowed-languagess must have the format '
            '["en", "de", ...]'
        )
        for lang in allowed_languages:
            normalized = Language.normalize(lang)
            if normalized != lang:
                raise ValueError(
                    f"Language tag \"{lang}\" is not normalized, "
                    f"please use \"{normalized}\" instead"
                )

        allowed_upload_types = str_to_enum_list(
            s["allowed-upload-types"], DocumentType,
            error_msg='[documents] allowed-upload-types must have the format '
            '["WRITTEN_EXAM", "WRITTEN_MOCK", ...]'
        )
        allowed_exam_request_types = str_to_enum_list(
            s["allowed-exam-request-types"], DocumentType,
            error_msg='[documents] allowed-exam-request-types must have the '
            'format ["WRITTEN_EXAM", "WRITTEN_MOCK", ...]'
        )
        metadata_handler = load_class_from_path(
            s["metadata-handler"], MetadataHandler, s
        )
        return DocumentsConfig(
            [Language(lang) for lang in allowed_languages],
            allowed_upload_types,
            allowed_exam_request_types,
            bool_from_str(
                s["metadata-opt-out-allowed"], "documents",
                "metadata-opt-out-allowed",
            ),
            bool_from_str(
                s["metadata-require-description"], "documents",
                "metadata-require-description",
            ),
            metadata_handler,
            s["metadata-db-prefix"],
            int(s["metadata-value-max-size"]),
        )


@dataclass
class RewardsConfig:
    reward_policy: UploadRewardPolicy

    def __init__(
        self,
        *,
        reward_policy: UploadRewardPolicy,
    ):
        self.reward_policy = reward_policy

    @staticmethod
    def _parse(cfg: ConfigParser) -> RewardsConfig:
        s = cfg["rewards"]

        reward_policy = load_class_from_path(
            s["reward-policy"], UploadRewardPolicy, s
        )

        return RewardsConfig(reward_policy=reward_policy)


@dataclass
class AccountingConfig:
    reduced_tax: Decimal
    full_tax: Decimal
    invoice_ttl: int
    deposit_confiscation_threshold: int
    cash_register: AbstractCashRegisterProvider

    def __init__(
        self,
        *,
        reduced_tax: Decimal,
        full_tax: Decimal,
        deposit_confiscation_threshold: int,
        cash_register: AbstractCashRegisterProvider,
        invoice_ttl: int
    ):
        self.reduced_tax = reduced_tax
        self.full_tax = full_tax
        self.deposit_confiscation_threshold = deposit_confiscation_threshold
        self.cash_register = cash_register
        self.invoice_ttl = invoice_ttl

    @classmethod
    def _parse(cls, cfg: ConfigParser) -> AccountingConfig:
        s = cfg["accounting"]
        s_cr = get_config_sections("accounting::cash_register", cfg)
        cash_register = load_class_from_path(
            s_cr["provider"], AbstractCashRegisterProvider, s_cr)

        return cls(
            reduced_tax=Decimal(s["reduced-tax"]),
            full_tax=Decimal(s["full-tax"]),
            deposit_confiscation_threshold=int(
                s["deposit-confiscation-threshold"]
            ),
            cash_register=cash_register,
            invoice_ttl=int(s["invoice-ttl"])
        )


@dataclass
class FilesConfig:
    #: maximum accepted file size (in bytes)
    max_size: int

    #: maximum accepted file size for uploads (in bytes)
    max_size_public_upload: int

    #: path for temporary files
    tmp_path: str

    #: handler for document files
    file_handler: FileHandler

    #: file serving via XSendfile
    xsendfile: Optional[XSendfileConfig]

    #: in which ip subnet the file can be served
    download_ip_whitelist: Optional[List[str]]

    def __init__(
        self,
        *,
        max_size: int,
        max_size_public_upload: int,
        tmp_path: str,
        file_handler: FileHandler,
        xsendfile: Optional[XSendfileConfig],
        download_ip_whitelist: Optional[List[ipaddress.IPv4Network | ipaddress.IPv6Network]],
    ):
        check_value_non_empty(tmp_path, "files", "tmp-path")
        self.max_size = max_size
        self.max_size_public_upload = max_size_public_upload
        self.tmp_path = tmp_path
        self.file_handler = file_handler
        self.xsendfile = xsendfile
        self.download_ip_whitelist = download_ip_whitelist

    @staticmethod
    def _parse(cfg: ConfigParser) -> FilesConfig:
        s = cfg["files"]

        file_handler = load_class_from_path(s["file-handler"], FileHandler, s)
        serve_via_xsendfile = bool_from_str(
            s["serve-via-xsendfile"], "files", "serve-via-xsendfile"
        )

        xsendfile = None
        if serve_via_xsendfile:
            xsendfile = XSendfileConfig._parse(cfg)

        if s.get("download-ip-whitelist", None) is not None: 
            download_ip_whitelist = [ipaddress.ip_network(subnet) for subnet in json.loads(s.get("download-ip-whitelist", None) or "[\"0.0.0.0/0\"]")]
        else:
            download_ip_whitelist = None


        return FilesConfig(
            max_size=1000 * int(s["max-size"]),
            max_size_public_upload=1000 * int(
                # default to max-size if no value is provided
                s.get("max-size-public-upload", s["max-size"])
            ),
            tmp_path=s["tmp-path"],
            file_handler=file_handler,
            xsendfile=xsendfile,
            download_ip_whitelist=download_ip_whitelist
        )


@dataclass
class XSendfileConfig:
    header: str
    path: str
    routes: Dict[str, str]

    def __init__(
        self,
        *,
        header: str,
        route: str,
        route_original: str,
        route_preview: str,
        path: str,
    ):
        check_value_non_empty(header, "files::xsendfile", "xsendfile-header")
        check_value_non_empty(route, "files::xsendfile", "xsendfile-route")
        check_value_non_empty(
            route_original, "files::xsendfile", "xsendfile-route-original"
        )
        check_value_non_empty(
            route_preview, "files::xsendfile", "xsendfile-route-preview"
        )
        check_value_non_empty(path, "files::xsendfile", "xsendfile-path")

        self.header = header
        self.path = path
        self.routes = {
            PROCESSED: route, ORIGINAL: route_original, PREVIEW: route_preview
        }

    @staticmethod
    def _parse(cfg: ConfigParser) -> XSendfileConfig:
        s = cfg["files::xsendfile"]
        xsendfile_header = s["xsendfile-header"]
        xsendfile_route = s["xsendfile-route"]
        xsendfile_route_original = s["xsendfile-route-original"]
        xsendfile_route_preview = s["xsendfile-route-preview"]
        xsendfile_path = s["xsendfile-path"]

        return XSendfileConfig(
            header=xsendfile_header,
            route=xsendfile_route,
            route_original=xsendfile_route_original,
            route_preview=xsendfile_route_preview,
            path=xsendfile_path,
        )


@gql_type
class PrintingConfig:
    printer_connection: PrinterConnection
    frontpage_generator: FrontpageGenerator
    print_frontpage: bool
    reverse_frontpage_orientation: bool
    print_billing: bool

    def __init__(
        self,
        *,
        printer_connection: PrinterConnection,
        frontpage_generator: FrontpageGenerator,
        print_frontpage: bool,
        reverse_frontpage_orientation: bool,
        print_billing: bool,
    ):
        if print_billing and not print_frontpage:
            raise ValueError(
                "[printing] print-billing implies print-frontpage"
            )

        self.printer_connection = printer_connection
        self.frontpage_generator = frontpage_generator
        self.print_frontpage = print_frontpage
        self.reverse_frontpage_orientation = reverse_frontpage_orientation
        self.print_billing = print_billing

    @staticmethod
    def _parse(cfg: ConfigParser) -> PrintingConfig:
        s = cfg["printing"]

        printer_connection = load_class_from_path(
            s["printer-connection"], PrinterConnection, s
        )
        frontpage_generator = load_class_from_path(
            s["frontpage-generator"], FrontpageGenerator, s
        )
        return PrintingConfig(
            printer_connection=printer_connection,
            frontpage_generator=frontpage_generator,
            print_frontpage=bool_from_str(
                s["print-frontpage"], "printing", "print-frontpage"
            ),
            reverse_frontpage_orientation=bool_from_str(
                s["reverse-frontpage-orientation"], "printing",
                "reverse-frontpage-orientation"
            ),
            print_billing=bool_from_str(
                s["print-billing"], "printing", "print-billing"
            ),
        )

class AuthProviderConfig(TypedDict):
    provider: AuthProvider
    user_data_max_size: int
    token_expiry: int
    mapping: Dict[str, Set[Permission]]

@dataclass
class AuthConfig:
    providers: Dict[str, AuthProviderConfig]
    default_permissions: Set[Permission]
    ip_based_permissions: List[Tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, Set[Permission]]]
    subsections: Dict[str, Dict[str, Any]]

    def __init__(
        self,
        *,
        providers: Dict[str, AuthProvider],
        default_permissions: Iterable[Permission],
        ip_based_permissions: List[Tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, Set[Permission]]],
        subsections: Dict[str, Dict[str, Any]] = dict()
    ):
        self.providers = providers
        self.default_permissions = set(default_permissions)
        self.subsections = subsections
        self.ip_based_permissions = ip_based_permissions

    def permissions_for_group(self, group: str, provider: str) -> Set[Permission]:
        return self.providers[provider]['mapping'][group] if group in self.providers[provider]['mapping'] else set()

    @staticmethod
    def _parse(cfg: ConfigParser) -> AuthConfig:
        s = get_config_sections("auth", cfg)
        provider_pattern = re.compile(r"provider::\w*$")
        providers: Dict[str, AuthProviderConfig] = {}
        ip_permissions = []
        for key, section in s.items():
            if key == "ip_permissions":
                print(f"{s!r}")
                for subnet, perms in (s[f"{key}"] or {}).items():
                    permissions = set(
                        str_to_enum_list(
                            perms, Permission,
                            error_msg=f"[auth::{key}::mapping] every line must be "
                            "formatted as follows: some-group = "
                            '["QUERY_DOCUMENTS", "QUERY_PRICE", ...]',
                        )
                    )
                    ip_permissions.append((ipaddress.ip_network(subnet, strict=False), permissions))
            elif provider_pattern.match(key) is not None:
                check_value_non_empty(section["role"], f"auth::{key}", "role")
                role = UserRoles.from_str(section["role"])
                name = key[10:]
                provider = load_class_from_path(
                    section["provider"], AuthProvider, section, role=role
                )
                mapping = dict()
                for group, perms in (s[f"{key}::mapping"] or {}).items():
                    mapping[group] = set(
                        str_to_enum_list(
                            perms, Permission,
                            error_msg=f"[auth::{key}::mapping] every line must be "
                            "formatted as follows: some-group = "
                            '["QUERY_DOCUMENTS", "QUERY_PRICE", ...]',
                        )
                    )
                providers[name] = {
                    "provider": provider,
                    "user_data_max_size": int(section["user-data-max-size"]),
                    "token_expiry": int(section["token-expiry"]),
                    "mapping": mapping
                }

        default_permissions: List[Permission] = str_to_enum_list(
            s["default-permissions"],
            Permission,
            error_msg='[auth] default_permissions must have the format '
            '["QUERY_DOCUMENTS", "QUERY_PRICE", ...]'
        )

        return AuthConfig(
            providers=providers,
            default_permissions=default_permissions,
            ip_based_permissions=ip_permissions
        )


@dataclass
class CleanupConfig:
    unvalidated_lectures: bool
    unvalidated_examiners: bool

    #: cleanup time in days after creation
    deleted_deposits: int
    pending_orders: int
    non_public_documents: int
    unreferenced_files: int

    #: cleanup time in days after last login
    user_data: int

    def __init__(
        self, *,
        unvalidated_lectures: bool,
        unvalidated_examiners: bool,
        deleted_deposits: int,
        pending_orders: int,
        non_public_documents: int,
        unreferenced_files: int,
        user_data: int,
    ):
        self.unvalidated_lectures = unvalidated_lectures
        self.unvalidated_examiners = unvalidated_examiners
        self.deleted_deposits = deleted_deposits
        self.pending_orders = pending_orders
        self.non_public_documents = non_public_documents
        self.unreferenced_files = unreferenced_files
        self.user_data = user_data

    @staticmethod
    def _parse(cfg: ConfigParser) -> CleanupConfig:
        s = cfg["cleanup"]

        return CleanupConfig(
            unvalidated_lectures=bool_from_str(
                s["unvalidated-lectures"], "cleanup", "unvalidated-lectures"
            ),
            unvalidated_examiners=bool_from_str(
                s["unvalidated-examiners"], "cleanup", "unvalidated-examiners"
            ),
            deleted_deposits=int(s["deleted-deposits"]),
            pending_orders=int(s["pending-orders"]),
            non_public_documents=int(s["non-public-documents"]),
            unreferenced_files=int(s["unreferenced-files"]),
            user_data=int(s["user-data"]),
        )
