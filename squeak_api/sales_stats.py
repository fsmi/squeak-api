from squeak_api.utils.gql_annotations import gql_enum, gql_field, gql_type, gql_input, gql_enum_value
from enum import Enum

from sqlalchemy import func  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from strawberry.types import Info
from squeak_api import models, database
from squeak_api.scalars import Money
from sqlalchemy import func, select, literal, desc, or_, and_, cast   # type: ignore[import]



from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Tuple
# necessary to break cyclic dependency
if TYPE_CHECKING:
    from squeak_api.context import GQLContext
else:
    GQLContext = Any

@gql_enum
class SalesStatsTimePeriod(Enum):
    """
    Describes the time period used to calculate the sales stats for.
    """

    DAILY = gql_enum_value(
        "DAILY",
        """"""
    )

    WEEKLY = gql_enum_value(
        "WEEKLY",
        """"""
    )

    MONTHLY = gql_enum_value(
        "MONTHLY",
        """"""
    )

    YEARLY = gql_enum_value(
        "YEARLY",
        """"""
    )

@gql_input
class SalesStatsInput:
    time_period: SalesStatsTimePeriod

    def __init__(
        self, 
        time_period: SalesStatsTimePeriod,
    ):
        self.time_period = time_period

@gql_type
class SalesStats:
    username: str
    total_sales: Money

    @staticmethod
    def from_db(row: Any):
        return SalesStats(
            row.username,
            Money.from_db(row.total)
        )

    def __init__(
        self, 
        username: str,
        total_sales: Money
    ):
        self.username = username
        self.total_sales = total_sales
    
def query_sales_stats(input: SalesStatsInput) -> Optional[SalesStats]:
    with database.connect() as connection:
        if input.time_period == SalesStatsTimePeriod.DAILY:
            source = models.t_stats_fotd
        elif input.time_period == SalesStatsTimePeriod.WEEKLY:
            source = models.t_stats_fotw
        elif input.time_period == SalesStatsTimePeriod.MONTHLY:
            source = models.t_stats_fotm
        else:
            source = models.t_stats_foty
        stmt = select(source).order_by(desc(source.c.total)).limit(1)
        result = connection.execute(stmt).first()
        return None if result is None else SalesStats.from_db(result)