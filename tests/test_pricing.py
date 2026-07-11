import re
from decimal import Decimal

import pytest

from squeak_api import Money, cfg
from squeak_api.config import Config, RoundingMode
from squeak_api.error import UserError

from .schematest import schema
from .utils.config import override_config


@pytest.mark.parametrize(
    (
        "target,rounding_mode,num_documents,"
        "num_pages,num_oral_exam_deposits,result"
    ),
    [
        (Decimal(1), "AWAY_FROM_ZERO", 5, 1, 0, Decimal(2)),
        (Decimal(1), "AWAY_FROM_ZERO", 4, 10, 0, Decimal(1)),
        (Decimal("0.1"), "AWAY_FROM_ZERO", 1, 1, 1, Decimal("3.2")),
        (Decimal("0.1"), "AWAY_FROM_ZERO", 1, 0, 0, Decimal("0.6")),
        (Decimal("0.1"), "AWAY_FROM_ZERO", 10, 5, 0, Decimal("1.6")),
        (Decimal("0.1"), "AWAY_FROM_ZERO", 10, 1, 0, Decimal("1.6")),
        (Decimal("0.1"), "TOWARDS_ZERO", 10, 5, 0, Decimal("1.5")),
        (Decimal("0.1"), "TOWARDS_ZERO", 10, 9, 0, Decimal("1.5")),
        # with no documents the per_order flat price is not applied
        (Decimal("0.1"), "TOWARDS_ZERO", 0, 5, 2, Decimal("5.0")),
        (Decimal("0.1"), "TOWARDS_ZERO", 1, 5, 2, Decimal("5.6")),
        (Decimal("0.1"), "HALF_AWAY_FROM_ZERO", 10, 5, 0, Decimal("1.6")),
        (Decimal("0.1"), "HALF_AWAY_FROM_ZERO", 10, 6, 0, Decimal("1.6")),
        (Decimal("0.1"), "HALF_AWAY_FROM_ZERO", 10, 4, 0, Decimal("1.5")),
    ],
)
def test_calculate_price(
    target,
    rounding_mode,
    num_documents,
    num_pages,
    num_oral_exam_deposits,
    result,
):
    with override_config({
        "pricing.price.per_order": Money(Decimal("0.5")),
        "pricing.price.per_document": Money(Decimal("0.1")),
        "pricing.price.per_page": Money(Decimal("0.01")),
        "pricing.price.per_oral_exam_deposit": Money(Decimal("2.5")),
        "pricing.price.rounding_mode": RoundingMode.parse(rounding_mode),
        "pricing.price.rounding_target": Money(target)
    }):
        assert cfg.pricing.price.calculate_price(
            num_documents, num_pages, num_oral_exam_deposits
        ).total == Money(result)


def test_calculate_price_donation():
    with override_config({
        "pricing.price.per_order": Money(Decimal(0)),
        "pricing.price.per_document": Money(Decimal("0.1")),
        "pricing.price.per_page": Money(Decimal(0)),
        "pricing.price.per_oral_exam_deposit": Money(Decimal("2.5")),
        "pricing.price.rounding_mode": RoundingMode.parse(
            "HALF_AWAY_FROM_ZERO"
        ),
        "pricing.price.rounding_target": Money(Decimal("0.1"))
    }):
        assert cfg.pricing.price.calculate_price(
            1, 1, 0, Money(Decimal("0.01"))
        ).total == Money(Decimal("0.11"))
        assert cfg.pricing.price.calculate_price(
            1, 1, 0, Money(Decimal("0.01"))
        ).donation == Money(Decimal("0.01"))
        assert cfg.pricing.price.calculate_price(
            1, 1, 0, Money(Decimal("0.5"))
        ).total == Money(Decimal("0.6"))


@pytest.mark.parametrize(
    "digits,fraction",
    [
        (0, 1),
        (1, 10),
        (2, 100),
        (3, 1000),
        (4, 10000),
    ],
)
def test_config_minor_digits(digits, fraction):
    with override_config({
        "pricing.currency.minor_digits": digits,
    }):
        assert cfg.pricing.currency.minor_fraction == fraction

        money = Money(Decimal(10))
        value = 10 * 1000 * fraction
        assert money.serialize() == value
        assert Money.parse(value) == money


@pytest.mark.parametrize(
    "digits,dbval",
    [
        (0, 1),
        (1, 10),
        (2, 100),
        (3, 1000),
        (4, 10000),
    ],
)
def test_to_db(digits, dbval):
    with override_config({
        "pricing.currency.minor_digits": digits,
    }):
        assert Money.from_db(dbval) == Money(Decimal(1))


def test_to_db_invalid():
    with override_config({
        "pricing.currency.minor_digits": 2,
    }):
        with pytest.raises(UserError) as e:
            Money(Decimal("0.001")).to_db()
        assert e.value.error.error_code == "INVALID_MONETARY_VALUE"

        with pytest.raises(UserError) as e:
            Money(Decimal("2.001")).to_db()
        assert e.value.error.error_code == "INVALID_MONETARY_VALUE"


def test_config_symbol():
    with override_config({
        "pricing.currency.symbol": "!",
    }):
        assert str(Money(Decimal("0.1"))) == "! 0.1"


def test_config_negative_minor():
    cfg = Config()
    with pytest.raises(ValueError, match=re.escape(
        "[pricing] currency-minor-digits must not be negative"
    )):
        cfg.initialize("squeak_api", [
            "tests/config/minimal.cfg",
            "tests/config/negative_minor_digits.cfg",
        ])


def test_config_negative_or_zero_rounding_target():
    cfg = Config()
    with pytest.raises(ValueError, match=re.escape(
        "[pricing] rounding-target must be positive"
    )):
        cfg.initialize("squeak_api", [
            "tests/config/minimal.cfg",
            "tests/config/rounding_target_zero.cfg",
        ])


def test_query():
    with override_config({
        "pricing.currency.code": "USD",
        "pricing.currency.symbol": "US$",
        "pricing.currency.minor_digits": 2,
        "pricing.price.per_order": Money(Decimal("1")),
        "pricing.price.per_document": Money(Decimal("0.5")),
        "pricing.price.per_page": Money(Decimal("0.3")),
        "pricing.price.per_oral_exam_deposit": Money(Decimal("10")),
        "pricing.price.rounding_mode": RoundingMode.HALF_AWAY_FROM_ZERO,
        "pricing.price.rounding_target": Money(Decimal(1))
    }):
        result = schema.execute_sync(
            """
            {
                config {
                    currency {
                        code
                        symbol
                        minorDigits
                    }
                    price {
                        perOrder
                        perDocument
                        perPage
                        perOralExamDeposit
                        roundingMode
                        roundingTarget
                    }
                }
            }
            """
        ).data
        expected = {"config": {
            "currency": {
                "code": "USD",
                "symbol": "US$",
                "minorDigits": 2,
            },
            "price": {
                "perOrder": 100000,
                "perDocument": 50000,
                "perPage": 30000,
                "perOralExamDeposit": 1000000,
                "roundingMode": "HALF_AWAY_FROM_ZERO",
                "roundingTarget": 100000,
            },
        }}
        assert result == expected
