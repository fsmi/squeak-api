"""
Providers for generating a frontpage.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional, Tuple

from squeak_api.scalars import Money


class FrontpageGenerator(ABC):
    """
    Abstract base class for generating a frontpage.
    """

    @abstractmethod
    def __init__(self, config: Dict[str, str]):
        """
        The __init__ function is passed the [printing] section of the config.
        """
        pass

    @abstractmethod
    def create_frontpage(
        self,
        tag: str,
        output_path: str,
        billing: Optional[BillingInformation] = None,
    ) -> None:
        """
        Creates a frontpage with the provided data as PDF and writes it to the
        specified path.
        """
        pass


@dataclass
class BillingInformation:
    """Provides the information required to print a sales slip."""

    timestamp: datetime
    entries: List[BillingEntry]

    def sum(self) -> Money:
        result = Decimal(0)
        for entry in self.entries:
            result += entry.value.value
        return Money(result)

    def taxes(self) -> Dict[TaxType, Money]:
        """
        Returns a dict containing an entry for each tax type where the sum is
        not zero.
        """

        zero = Money(Decimal(0))
        mapping: Dict[TaxType, Tuple[Money, Money]] = {}
        for entry in self.entries:
            (old_val, old_net) = mapping.get(entry.tax, (zero, zero))
            mapping[entry.tax] = (
                old_val + entry.value, old_net + entry.net_value
            )
        taxes = {}
        for tax, (value, net_value) in mapping.items():
            tax_val = value - net_value
            if tax_val.value != 0:
                taxes[tax] = tax_val
        return taxes


@dataclass
class BillingEntry:
    type: EntryType
    value: Money
    net_value: Money
    tax: TaxType
    num_documents: Optional[int]
    num_pages: Optional[int]
    lecture: Optional[str]

    @staticmethod
    def print(
        value: Money,
        net_value: Money,
        tax: TaxType,
        num_documents: int,
        num_pages: int
    ) -> BillingEntry:
        return BillingEntry(
            EntryType.PRINT,
            value,
            net_value,
            tax,
            num_documents,
            num_pages,
            None,
        )

    @staticmethod
    def deposit(value: Money, lecture: str) -> BillingEntry:
        return BillingEntry(
            EntryType.DEPOSIT, value, value, TaxType.NONE, None, None, lecture
        )

    @staticmethod
    def donation(value: Money) -> BillingEntry:
        return BillingEntry(
            EntryType.DONATION, value, value, TaxType.NONE, None, None, None
        )


class EntryType(Enum):
    PRINT = "PRINT"
    DEPOSIT = "DEPOSIT"
    DONATION = "DONATION"


class TaxType(Enum):
    FULL = "FULL"
    REDUCED = "REDUCED"
    NONE = "NONE"

    def factor(self) -> Decimal:
        from squeak_api import cfg

        if self == TaxType.FULL:
            return cfg.accounting.full_tax
        elif self == TaxType.REDUCED:
            return cfg.accounting.reduced_tax
        else:
            return Decimal(0)
