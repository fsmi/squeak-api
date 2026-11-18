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


def from_optional(
    val: Optional[T], transform: Callable[[T], Any]
) -> Optional[FilterClause]:
    if val is not None:
        return FilterClause(transform(val))
    return None


def possibly_negated(
    flag: Optional[bool], input: Optional[FilterClause]
) -> Optional[FilterClause]:
    if input is not None and flag is not None:
        if flag:
            return input
        else:
            return FilterClause(sqlalchemy.not_(input.val))
    return None


def comparison_clause(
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


def in_list_clause(
    column: Any,
    list: Optional[List[T]],
    transform: Callable[[T], Any] = lambda x: x,
) -> Optional[FilterClause]:
    if list is not None:
        new_list = [transform(el) for el in list if transform(el) is not None]
        clause = column.in_(new_list)
        if len(new_list) < len(list):
            # we need a special case if the list contains a None
            # (in_ does not work here): we check for null explicitly
            clause = sqlalchemy.or_(clause, column == None)  # noqa: E711
        return FilterClause(clause)
    return None

def contains_any_clause(
    column: Any,
    list: Optional[List[T]],
    transform: Callable[[T], Any] = lambda x: x,
) -> Optional[FilterClause]:
    if list is not None:
        new_list = [transform(el) for el in list if transform(el) is not None]
        clause = column.overlap(new_list)
        if len(new_list) < len(list):
            # Handle None explicitly, since SQL array containment
            # does not treat NULL elements as ordinary values.
            clause = sqlalchemy.or_(clause, column == None)  # noqa: E711
        return FilterClause(clause)
    return None

def matching_clause(
    column: Any, pattern: Optional[str]
) -> Optional[FilterClause]:
    """Takes care of correctly escaping the provided pattern."""

    if pattern == "":
        return FilterClause(column != None)  # noqa: E711
    elif pattern is not None:
        # use ~ as escape character
        escaped = (
            pattern.replace("~", "~~").replace("_", "~_").replace("%", "~%")
        )
        return FilterClause(column.ilike(f"%{escaped}%", escape="~"))
    return None


def with_precondition(
    condition: Any, clause: Optional[FilterClause]
) -> Optional[FilterClause]:
    """
    Applies the clause only to elements that meet the specified condition.
    """

    if clause is not None:
        return FilterClause(or_(not_(condition), clause.val))
    return None


def create_filter(*clauses: Optional[FilterClause]) -> Any:
    """
    Creates an SQL clause for filtering, checking that at least
    one filter clause is present (raising an ExplicitError otherwise).
    The filters are combined with OR semantic.
    """

    list = [c.val for c in clauses if c is not None]
    if len(list) == 0:
        raise ExplicitError(
            "Invalid filter: one non-null condition is required."
        )
    return sqlalchemy.or_(*list)


def conjunction(clauses: Iterable[Any]) -> Any:
    return sqlalchemy.and_(True, *clauses)
