import uuid
from decimal import Decimal

import pytest

from squeak_api import database
from squeak_api.accounting import TransactionType
from squeak_api.context import UserContext, create_context
from squeak_api.database import accounting_positions
from squeak_api.permission import Permission
from squeak_api.scalars import Money

from .schematest import schema
from .test_db import setup_db

ACCOUNTING_POSITION = uuid.uuid4()

_all_permissions = [p for p in Permission.__members__.values()]


def _context():
    return create_context(UserContext(_all_permissions, "user", "name"))


# use function scope to avoid interference of database values
@pytest.fixture(scope="function", autouse=True)
@setup_db(dbname="test_transactions")
def setup_data():
    with database.connect() as con:
        con.execute(
            accounting_positions.insert(),
            [{"accounting_position_id": ACCOUNTING_POSITION, "name": "POS"}],
        )
        con.commit()


async def donation_query(amount: Money):
    query = f"""
        mutation {{
            recordDonation(amount: "{amount.serialize()}",
              accountingPositionId: "{str(ACCOUNTING_POSITION)}") {{
                ... on Transaction {{
                    value
                    transactionType
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    return await schema.execute(query, context_value=_context())


async def acc_correction_query(amount: Money):
    query = f"""
        mutation {{
            recordAccountingCorrection(amount: "{amount.serialize()}",
              accountingPositionId: "{str(ACCOUNTING_POSITION)}") {{
                ... on Transaction {{
                    value
                    transactionType
                }}
                ... on Error {{
                    errorCode
                }}
            }}
        }}
    """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_donation_accounting_correction():
    response = await donation_query(Money(Decimal(1)))
    result = response.data["recordDonation"]
    assert result["value"] == Money(Decimal(1)).serialize()
    assert result["transactionType"] == TransactionType.DONATION.name

    response = await donation_query(Money(Decimal(-10.1)))
    result = response.data["recordDonation"]
    assert result["value"] == Money(Decimal(-10.1)).serialize()
    assert result["transactionType"] == TransactionType.DONATION.name

    response = await donation_query(Money(Decimal(3.1415)))
    error = response.data["recordDonation"]
    assert error["errorCode"] == "INVALID_MONETARY_VALUE"

    response = await acc_correction_query(Money(Decimal(1)))
    result = response.data["recordAccountingCorrection"]
    assert result["value"] == Money(Decimal(1)).serialize()
    assert (
        result["transactionType"] == TransactionType.ACCOUNTING_CORRECTION.name
    )

    response = await acc_correction_query(Money(Decimal(-10.1)))
    result = response.data["recordAccountingCorrection"]
    assert result["value"] == Money(Decimal(-10.1)).serialize()
    assert (
        result["transactionType"] == TransactionType.ACCOUNTING_CORRECTION.name
    )

    response = await acc_correction_query(Money(Decimal(3.1415)))
    error = response.data["recordAccountingCorrection"]
    assert error["errorCode"] == "INVALID_MONETARY_VALUE"
