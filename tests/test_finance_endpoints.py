import datetime
import time
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

import pytest

from squeak_api import database
from squeak_api.accounting import TransactionType, _taxes_to_db
from squeak_api.accounting.cash_register.dummy import DummyProvider
from squeak_api.accounting.operations import (record_transaction,
                                              undo_transaction)
from squeak_api.auth import Actor, User, UserRoles
from squeak_api.database import (accounting_positions, deposit_lecture,
                                 deposits, faculties, lectures,
                                 payment_methods, users)
from squeak_api.permission import Permission
from squeak_api.scalars import Money
from tests.utils.config import override_config

from .schematest import schema
from .test_db import create_deposit, create_lecture, setup_db
from .test_gql import to_data
from .utils.auth import context_with_permissions

ACC_POS_0 = uuid.uuid4()
ACC_POS_1 = uuid.uuid4()
PAY_MET_0 = uuid.uuid4()
PAY_MET_1 = uuid.uuid4()
user = Actor(User(uuid.uuid4(), "user", UserRoles.CLERK, "Display User"))
user_abc = Actor(User(uuid.uuid4(), "abc", UserRoles.CLERK, "Display ABC"))
cash_register = DummyProvider(None)


def _future(**kwargs: int) -> datetime.datetime:
    return datetime.datetime.now() + datetime.timedelta(**kwargs)


def _restrict(
    input: List[Optional[Dict[str, Any]]], keys: List[str]
) -> List[Optional[Dict[str, Any]]]:
    """
    Returns new dicts containing only entries with one of the specified keys.
    """

    def mapping(dict):
        if dict is not None:
            return {k: dict[k] for k in keys}
        return None

    return list(map(mapping, input))


@pytest.fixture(scope="function", autouse=True)
@setup_db(dbname="test_finance_queries")
def setup_data():
    with database.connect() as con:
        con.execute(
            accounting_positions.insert(),
            [
                {
                    "accounting_position_id": ACC_POS_0,
                    "name": "pos0",
                    "is_default": True,
                    "data": {}
                },
                {
                    "accounting_position_id": ACC_POS_1,
                    "name": "pos1",
                    "is_default": False,
                    "data": {}
                }
            ],
        )
        con.execute(
            payment_methods.insert(),
            [
                {
                    "payment_method_id": PAY_MET_0,
                    "name": "pos0",
                    "is_default": True,
                    "data": {}
                },
                {
                    "payment_method_id": PAY_MET_1,
                    "name": "pos1",
                    "is_default": False,
                    "data": {}
                },
            ],
        )
        con.execute(
            users.insert(),
            [
                {"identifier": "user", "role": "clerk", "display_name": "Display User"},
                {"identifier": "abc", "role": "clerk", "display_name": "Display ABC"},
            ]
        )
        con.commit()


async def _accounting_positions_query():
    query = """
        {
            accountingPositions {
                id
                name
                billingPoints {
                    id
                }
            }
        }
        """
    return await schema.execute(
        query,
        context_value=context_with_permissions(Permission.QUERY_FINANCE_DATA)
    )


async def _payment_method_query():
    query = """
        {
            paymentMethods {
                id
                name
            }
        }
    """
    return await schema.execute(
        query,
        context_value=context_with_permissions(Permission.QUERY_FINANCE_DATA)
    )


def _transaction_filter_query(
    filter: str,
    count: int = 10,
    cursor="null",
    own_transactions=False,
    user=Actor(None),
):
    if own_transactions:
        endpoint = "ownTransactions"
    else:
        endpoint = "transactions"
    query = f"""
        {{
            {endpoint}(
                cursor: {cursor}, filters: [{filter}], count: {count}
            ) {{
                results {{
                    id
                    serialId
                    value
                    netValue
                }}
                cursor
                totalAvailable
            }}
        }}
        """
    permissions = [
        Permission.QUERY_FINANCE_DATA, Permission.QUERY_FINANCE_DATA_BY_ID
    ]
    return schema.execute_sync(
        query,
        context_value=context_with_permissions(permissions, user.user)
    )


def _transaction_summary_query(filter: str):
    query = f"""
        {{
            transactionsSummary(
                filters: [{filter}]
            ) {{
                totalValue
                perTax {{
                    taxes
                    value
                }}
                perType {{
                    transactionType
                    value
                    netValue
                }}
            }}
        }}
        """
    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(Permission.QUERY_FINANCE_DATA)
    ).data["transactionsSummary"]

    # transform in dict that is easier to compare
    result_dict = {"totalValue": result["totalValue"]}
    result_dict.update((d["taxes"], d["value"]) for d in result["perTax"])
    result_dict.update(
        (d["transactionType"], (d["value"], d["netValue"]))
        for d in result["perType"]
    )
    return result_dict


def _create_billing_point_query(
    accounting_position_id: UUID,
    timestamp: str = "null",
):
    query = f"""
        mutation {{
            createBillingPoint(
                accountingPositionId: "{accounting_position_id}",
                timestamp: {timestamp},
            ) {{
                ... on BillingPoint {{
                    id
                }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
            }}
        }}
        """
    return schema.execute_sync(
        query,
        context_value=context_with_permissions(Permission.MODIFY_FINANCE_DATA)
    )


async def _delete_billing_point_query(billing_point_id: UUID):
    query = f"""
        mutation {{
            deleteBillingPoint(
                billingPointId: "{billing_point_id}"
            ) {{
                ... on BillingPoint {{
                    id
                }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
            }}
        }}
        """
    return await schema.execute(
        query,
        context_value=context_with_permissions(Permission.MODIFY_FINANCE_DATA)
    )


def _money_val(input: str | int) -> int:
    return Money(Decimal(input)).serialize()


def test_transactions_by_id():
    invoice = cash_register.create_invoice(None, None)
    # test transaction query
    with override_config(
        {
            "accounting.reduced_tax": Decimal("0.1"),
            "accounting.full_tax": Decimal("0.2"),
        }
    ), database.connect() as con:
        # establish order: transaction result is sorted by timestamp
        transaction_0 = record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.EXAM_PRINTED,
            ACC_POS_0,
            PAY_MET_0,
            user,
        ).id
        record_transaction(  # not used
            con,
            invoice,
            Money(Decimal(5)),
            TransactionType.DEPOSIT_TAKEN,
            ACC_POS_1,
            PAY_MET_0,
            user,
        ).id
        transaction_2 = record_transaction(
            con,
            invoice,
            Money(Decimal(-1)),
            TransactionType.REWARD,
            ACC_POS_0,
            PAY_MET_0,
            user_abc,
            associated_tag="tag",
        ).id
        con.commit()

    query = f"""
        {{
            transactionsById(ids: ["{str(transaction_2)}",
                "{str(uuid.uuid4())}",
                "{str(transaction_0)}"]) {{
                id
                value
                netValue
                transactionType
                taxes
                associatedTag
                isUndone
                isStorno
            }}
        }}
        """

    result = schema.execute_sync(
        query,
        context_value=context_with_permissions(
            Permission.QUERY_FINANCE_DATA_BY_ID
        ),
    ).data["transactionsById"]

    assert result == [
        {
            "id": to_data(transaction_2),
            "value": to_data(Money(Decimal(-1))),
            "netValue": to_data(Money(Decimal("-0.91"))),
            "transactionType": to_data(TransactionType.REWARD),
            "taxes": 100,
            "associatedTag": "tag",
            "isUndone": False,
            "isStorno": False,
        },
        None,
        {
            "id": to_data(transaction_0),
            "value": to_data(Money(Decimal(1))),
            "netValue": to_data(Money(Decimal("0.91"))),
            "transactionType": to_data(TransactionType.EXAM_PRINTED),
            "taxes": 100,
            "associatedTag": None,
            "isUndone": False,
            "isStorno": False,
        },
    ]


async def test_accounting_positions_and_transactions():
    invoice = cash_register.create_invoice(None, None)
    # create some billing points
    result = _create_billing_point_query(ACC_POS_1)
    assert result.errors is None
    bp_0 = result.data["createBillingPoint"]["id"]
    time.sleep(0.01)
    result = _create_billing_point_query(ACC_POS_1)
    assert result.errors is None
    bp_1 = result.data["createBillingPoint"]["id"]
    new_id = uuid.uuid4()
    result = _create_billing_point_query(new_id)
    error = result.data["createBillingPoint"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "ACCOUNTING_POSITION"
    assert error["invalidId"] == str(new_id)

    # test accounting positions (we combine this in one test
    # since the test database is created per function)
    result = await _accounting_positions_query()
    acc_positions = result.data["accountingPositions"]
    expected = [
        {"id": str(ACC_POS_0), "name": "pos0", "billingPoints": []},
        {
            "id": str(ACC_POS_1),
            "name": "pos1",
            "billingPoints": [{"id": str(bp_1)}, {"id": str(bp_0)}],
        },
    ]
    assert (
        acc_positions == expected
        or acc_positions == [expected[1], expected[0]]
    )

    # test transaction query
    with override_config(
        {
            "accounting.reduced_tax": Decimal("0.1"),
            "accounting.full_tax": Decimal("0.2"),
        }
    ), database.connect() as con:
        # establish order: transaction result is sorted by timestamp
        time.sleep(0.01)
        transaction_0 = record_transaction(
            con,
            invoice,
            Money(Decimal(1)),
            TransactionType.EXAM_PRINTED,
            ACC_POS_0,
            PAY_MET_0,
            user,
        ).id
        con.commit()

        time.sleep(0.01)
        result = _create_billing_point_query(ACC_POS_0)
        assert result.errors is None
        bp_2 = result.data["createBillingPoint"]["id"]

        time.sleep(0.01)
        transaction_1 = record_transaction(
            con,
            invoice,
            Money(Decimal(5)),
            TransactionType.DEPOSIT_TAKEN,
            ACC_POS_1,
            PAY_MET_0,
            user,
        ).id
        con.commit()
        time.sleep(0.01)
        transaction_2 = record_transaction(
            con,
            invoice,
            Money(Decimal(-1)),
            TransactionType.REWARD,
            ACC_POS_0,
            PAY_MET_0,
            user_abc,
            associated_tag="tag",
        ).id
        con.commit()
        time.sleep(0.01)

    # basic filters
    result = _transaction_filter_query(
        f'{{accountingPositions: ["{ACC_POS_0}"]}}'
    )
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
        {"id": to_data(transaction_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 2

    result = _transaction_filter_query(
        '{withoutBillingPoint: true}'
    )
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
        {"id": to_data(transaction_1)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 2

    result = _create_billing_point_query(
        ACC_POS_0, f'"{_future(days=1).isoformat()}"'
    )
    assert result.errors is None
    bp_3 = result.data["createBillingPoint"]["id"]

    # billing point filter
    result = _transaction_filter_query(f'{{billingPoint: "{bp_0}"}}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == []
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 0

    result = _transaction_filter_query(f'{{billingPoint: "{bp_1}"}}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == []
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 0

    result = _transaction_filter_query(f'{{billingPoint: "{bp_2}"}}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 1

    result = _transaction_filter_query(f'{{billingPoint: "{bp_3}"}}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 1

    # deletion of billing point
    result = await _delete_billing_point_query(bp_2)
    assert result.errors is None

    result = _transaction_filter_query(f'{{billingPoint: "{bp_3}"}}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
        {"id": to_data(transaction_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 2

    result = await _delete_billing_point_query(bp_2)
    error = result.data["deleteBillingPoint"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "BILLING_POINT"
    assert error["invalidId"] == str(bp_2)

    # other filters
    result = _transaction_filter_query('{tag: "t"}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 1

    result = _transaction_filter_query('{username: "user"}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_1)},
        {"id": to_data(transaction_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 2

    result = _transaction_filter_query('{types: [EXAM_PRINTED, REWARD]}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
        {"id": to_data(transaction_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 2

    result = _transaction_filter_query('{taxes: [0, 100]}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
        {"id": to_data(transaction_1)},
        {"id": to_data(transaction_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 3

    result = _transaction_filter_query('{taxes: [0]}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_1)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 1

    result = _transaction_filter_query(
        f'{{createdBefore: "{_future(days=-1)}"}}'
    )
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == []
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 0

    result = _transaction_filter_query(
        f'{{createdAfter: "{_future(days=-1)}"}}'
    )
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
        {"id": to_data(transaction_1)},
        {"id": to_data(transaction_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 3

    result = _transaction_filter_query(
        f'{{valueLessEqual: "{_money_val(-1)}"}}'
    )
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 1

    result = _transaction_filter_query(
        f'{{valueGreaterEqual: "{_money_val(-1)}"}}'
    )
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
        {"id": to_data(transaction_1)},
        {"id": to_data(transaction_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 3

    # own transactions endpoint
    result = _transaction_filter_query(
        '{types: [EXAM_PRINTED, REWARD]}',
        own_transactions=True,
        user=user,
    )
    t_cursor = result.data["ownTransactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 1

    result = _transaction_filter_query(
        '{types: [EXAM_PRINTED, REWARD]}',
        own_transactions=True,
        user=user_abc,
    )
    t_cursor = result.data["ownTransactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 1

    result = _transaction_filter_query(
        '', own_transactions=True, user=Actor(None)
    )
    errors = result.errors
    assert errors is not None
    assert "only accessible for authenticated users" in errors[0].message

    # pagination
    result = _transaction_filter_query("", count=-1)
    # both returning an empty result or an error is acceptable behavior
    # when a negative count is provided, but no internal error should occur
    assert result.data is None or result.data["transactions"]["results"] == []
    assert (
        not result.errors or
        not str(result.errors[0]).startswith("Internal error")
    )

    result = _transaction_filter_query("", count=1)
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_2)},
    ]
    assert t_cursor["cursor"] is not None
    assert t_cursor["totalAvailable"] == 3
    cursor = t_cursor["cursor"]
    result = _transaction_filter_query("", cursor=f'"{cursor}"')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_1)},
        {"id": to_data(transaction_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 2

    # undo transactions
    with override_config(
        {
            "accounting.reduced_tax": Decimal("0.1"),
            "accounting.full_tax": Decimal("0.2"),
        }
    ), database.connect() as con:
        undo_transaction_id = undo_transaction(
            con, invoice, transaction_1, user_abc
        ).id
        con.commit()

    result = _transaction_filter_query('{isUndone: true}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(transaction_1)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 1

    result = _transaction_filter_query('{isUndone: false}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(undo_transaction_id)},
        {"id": to_data(transaction_2)},
        {"id": to_data(transaction_0)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 3

    result = _transaction_filter_query('{isStorno: true}')
    t_cursor = result.data["transactions"]
    assert _restrict(t_cursor["results"], ["id"]) == [
        {"id": to_data(undo_transaction_id)},
    ]
    assert t_cursor["cursor"] is None
    assert t_cursor["totalAvailable"] == 1


def test_transaction_summary_query():
    invoice = cash_register.create_invoice(None, None)
    with override_config(
        {
            "accounting.reduced_tax": Decimal("0.1"),
            "accounting.full_tax": Decimal("0.2"),
        }
    ), database.connect() as con:
        record_transaction(
            con,
            invoice,
            Money(Decimal("1.50")),
            TransactionType.EXAM_PRINTED,
            ACC_POS_0,
            PAY_MET_0,
            user,
        ).id
        con.commit()

        time.sleep(0.01)
        result = _create_billing_point_query(ACC_POS_0)
        assert result.errors is None
        bp = result.data["createBillingPoint"]["id"]

        time.sleep(0.01)
        record_transaction(
            con,
            invoice,
            Money(Decimal(5)),
            TransactionType.DEPOSIT_TAKEN,
            ACC_POS_0,
            PAY_MET_0,
            user,
        ).id
        con.commit()
        time.sleep(0.01)
        record_transaction(
            con,
            invoice,
            Money(Decimal(-1)),
            TransactionType.REWARD,
            ACC_POS_0,
            PAY_MET_0,
            user_abc,
            associated_tag="tag",
        ).id
        con.commit()

    result = _transaction_summary_query(
        f'{{accountingPositions: ["{ACC_POS_0}"]}}'
    )
    assert result["totalValue"] == _money_val("5.50")
    assert result[100] == _money_val("0.05")
    assert result["EXAM_PRINTED"] == (_money_val("1.50"), _money_val("1.36"))
    assert result["DEPOSIT_TAKEN"] == (_money_val(5), _money_val(5))
    assert result["REWARD"] == (_money_val(-1), _money_val("-0.91"))

    result = _transaction_summary_query(f'{{billingPoint: "{bp}"}}')
    assert result["totalValue"] == _money_val("1.50")
    assert result[100] == _money_val("0.14")
    assert result["EXAM_PRINTED"] == (_money_val("1.50"), _money_val("1.36"))
    assert "DEPOSIT_TAKEN" not in result
    assert "REWARD" not in result

    # let's get more mean and use different taxes
    with override_config(
        "accounting.reduced_tax", Decimal("0.25")
    ), database.connect() as con:
        record_transaction(
            con,
            invoice,
            Money(Decimal("2.50")),
            TransactionType.EXAM_PRINTED,
            ACC_POS_0,
            PAY_MET_0,
            user,
        ).id
        con.commit()

    result = _transaction_summary_query('{valueGreaterEqual: 0}')
    assert result["totalValue"] == _money_val(9)
    assert result[100] == _money_val("0.14")
    assert result[250] == _money_val("0.50")
    assert result["EXAM_PRINTED"] == (_money_val(4), _money_val("3.36"))
    assert result["DEPOSIT_TAKEN"] == (_money_val(5), _money_val(5))
    assert "REWARD" not in result


def _deposit_confiscation_query(
    commit: bool = False,
    threshold: Optional[int] = None,
    permissions=[Permission.QUERY_FINANCE_DATA],
):
    threshold_str = "null" if threshold is None else str(threshold)

    query = f"""
        mutation {{
            confiscateDeposits(
                commit: {str(commit).lower()},
                thresholdDays: {threshold_str},
            ) {{
                numberOfDeposits
                value
                netValue
                taxes
            }}
        }}
        """
    return schema.execute_sync(
        query, context_value=context_with_permissions(permissions)
    )


def test_deposit_confiscation():
    faculty_0 = uuid.uuid4()
    lecture_0 = uuid.uuid4()
    deposit_0 = uuid.uuid4()
    deposit_1 = uuid.uuid4()
    deposit_2 = uuid.uuid4()
    deposit_3 = uuid.uuid4()
    deposit_4 = uuid.uuid4()

    with database.connect() as con:
        con.execute(
            faculties.insert(), [{"faculty_id": faculty_0, "name": "Info"}]
        )
        con.execute(
            lectures.insert(), [create_lecture(lecture_0, "GBI", faculty_0)]
        )
        con.execute(
            deposits.insert(),
            [
                create_deposit(
                    deposit_0, None, "a", 100, created=_future(days=-1)
                ),
                create_deposit(
                    deposit_1, None, "b", 200, created=_future(days=-4)
                ),
                create_deposit(
                    deposit_2, None, "c", 300, created=_future(days=-6)
                ),
                create_deposit(
                    deposit_3, None, "d", 400, created=_future(days=-8)
                ),
                create_deposit(
                    deposit_4,
                    None,
                    "e",
                    50,
                    created=_future(days=-10),
                    deleted=_future(),
                ),
            ],
        )
        con.execute(
            deposit_lecture.insert(),
            [
                {"deposit_id": deposit_0, "lecture_id": lecture_0},
                {"deposit_id": deposit_1, "lecture_id": lecture_0},
                {"deposit_id": deposit_2, "lecture_id": lecture_0},
                {"deposit_id": deposit_3, "lecture_id": lecture_0},
                {"deposit_id": deposit_4, "lecture_id": lecture_0},
            ],
        )
        con.commit()

    with override_config({
        "accounting.reduced_tax": Decimal("0.1"),
        "accounting.deposit_confiscation_threshold": 5,
    }):
        result = _deposit_confiscation_query().data["confiscateDeposits"]
        assert result["numberOfDeposits"] == 2
        assert result["value"] == _money_val("7.00")
        assert result["netValue"] == _money_val("6.36")
        assert result["taxes"] == _taxes_to_db(Decimal("0.1"))

        result = _deposit_confiscation_query(commit=True)
        assert result.errors is not None
        assert str(result.errors[0]).startswith("Access denied.")

        permissions = [
            Permission.QUERY_FINANCE_DATA, Permission.MODIFY_FINANCE_DATA
        ]
        result = _deposit_confiscation_query(
            commit=True, permissions=permissions
        ).data["confiscateDeposits"]
        assert result["numberOfDeposits"] == 2
        assert result["value"] == _money_val("7.00")
        assert result["netValue"] == _money_val("6.36")
        assert result["taxes"] == _taxes_to_db(Decimal("0.1"))

        result = _deposit_confiscation_query().data["confiscateDeposits"]
        assert result["numberOfDeposits"] == 0
        assert result["value"] == _money_val("0")
        assert result["netValue"] == _money_val("0")
        assert result["taxes"] == _taxes_to_db(Decimal("0.1"))

        result = _deposit_confiscation_query(threshold=1).data[
            "confiscateDeposits"
        ]
        assert result["numberOfDeposits"] == 2
        assert result["value"] == _money_val("3.00")
        assert result["netValue"] == _money_val("2.73")
        assert result["taxes"] == _taxes_to_db(Decimal("0.1"))


async def test_payment_methods():
    result = await _payment_method_query()
    pay_methods = result.data["paymentMethods"]
    expected = [
        {"id": str(PAY_MET_0), "name": "pos0"},
        {
            "id": str(PAY_MET_1),
            "name": "pos1"
        },
    ]
    assert (
        pay_methods == expected
        or pay_methods == [expected[1], expected[0]]
    )


async def _default_payment_method_query():
    query = """
        {
            defaultPaymentMethod {
                id
            }
        }
    """
    return await schema.execute(
        query,
        context_value=context_with_permissions(Permission.QUERY_FINANCE_DATA)
    )


async def test_default_payment_method():
    result = await _default_payment_method_query()
    pay_methods = result.data["defaultPaymentMethod"]
    expected = {"id": str(PAY_MET_0)}
    assert (
        pay_methods == expected
    )
