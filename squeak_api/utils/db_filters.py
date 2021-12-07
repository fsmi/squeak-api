from enum import Enum
from typing import Any, Callable, Iterable, List, Optional, TypeVar

import sqlalchemy  # type: ignore[import]
from sqlalchemy.sql.expression import not_, or_  # type: ignore[import]

from squeak_api.utils.mask_errors import ExplicitError

T = TypeVar("T")


class FilterOperator(Enum):
    EQUAL = "EQUAL"
    LESS_EQUAL = "LESS_EQUAL"
    GREATER_EQUAL = "GREATER_EQUAL"


class FilterClause:
    def __init__(self, val: Any):
        self.val = val


def comparisonClause(
    column: Any, value: Optional[T], operator: FilterOperator,
    transform: Callable[[T], Any] = lambda x: x
) -> Optional[FilterClause]:
    if value is not None:
        if operator == FilterOperator.EQUAL:
            return FilterClause(column == transform(value))
        elif operator == FilterOperator.LESS_EQUAL:
            return FilterClause(column <= transform(value))
        elif operator == FilterOperator.GREATER_EQUAL:
            return FilterClause(column >= transform(value))
        else:
            raise ValueError("Comparison operator not supported.")
    return None


def inListClause(
    column: Any,
    list: Optional[List[T]],
    transform: Callable[[T], Any] = lambda x: x,
) -> Optional[FilterClause]:
    if list is not None:
        return FilterClause(column.in_([transform(el) for el in list]))
    return None


def matchingClause(
    column: Any, pattern: Optional[str]
) -> Optional[FilterClause]:
    """Takes care of correctly escaping the provided pattern."""

    if pattern is not None:
        # use ~ as escape character
        escaped = (
            pattern.replace("~", "~~").replace("_", "~_").replace("%", "~%")
        )
        return FilterClause(column.ilike(f"%{escaped}%", escape="~"))
    return None


def withPrecondition(
    condition: Any, clause: Optional[FilterClause]
) -> Optional[FilterClause]:
    """
    Applies the clause only to elements that meet the specified condition.
    """

    if clause is not None:
        return FilterClause(or_(not_(condition), clause.val))
    return None


def createFilter(*clauses: Optional[FilterClause]) -> Any:
    """
    Creates an SQL clause for filtering, checking that exactly
    one filter clause is present.
    Raises an ExplicitError if this condition is not fulfilled.
    """

    result = None
    for cl in clauses:
        if cl is not None and result is None:
            result = cl
        elif cl is not None and result is not None:
            raise ExplicitError(
                "Invalid filter: "
                "only one non-null condition per filter allowed."
            )
    if result is None:
        raise ExplicitError(
            "Invalid filter: one non-null condition is required."
        )
    return result.val


def conjunction(clauses: Iterable[Any]) -> Any:
    return sqlalchemy.and_(True, *clauses)
