import datetime
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Tuple
from uuid import UUID

from sqlalchemy import (and_, desc, func, or_, select,  # type: ignore[import]
                        text)
from sqlalchemy.engine import Row  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]

from squeak_api import database, models
from squeak_api.accounting import (Transaction, TransactionCursor,
                                   TransactionSummary, TransactionType)
from squeak_api.auth import Actor, UserData, UserRoles
from squeak_api.context import GQLContext
from squeak_api.database import (deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, exam_requests,
                                 lectures, order_examiner, order_lecture,
                                 orders, transactions, uploads_unified, users)
from squeak_api.document import Document, DocumentCursor
from squeak_api.error import APIPermissionError
from squeak_api.filters import (DepositFilter, DocumentFilter,
                                ExamRequestFilter, OrderFilter, TaskFilter,
                                TransactionFilter, UploadFilter, UserFilter, InformationBannerFilter,
                                OrderHistoryFilter)
from squeak_api.information_banner import InformationBanner, InformationBannerCursor
from squeak_api.order import (Deposit, DepositCursor, DocumentUpload,
                              ExamRequest, ExamRequestCursor, Order,
                              OrderCursor, Task, TaskCursor, UploadCursor)
from squeak_api.order_history import OrderHistory, OrderHistoryCursor
from squeak_api.permission import Permission
from squeak_api.scalars import Cursor, CursorKind, Money
from squeak_api.utils.db_filters import conjunction
from squeak_api.utils.mask_errors import ExplicitError


def _restrict_pagination_count(count: int) -> int:
    # our paginated endpoints never return more than 100 entries at once
    return max(min(count, 100), 0)


def _elements_after_cursor_clause(
    cursor: Cursor,
    expected_kind: CursorKind,
    timestamp_row: Any,
    id_row: Any,
) -> Any:
    """
    Used to implement pagination by restricting the result to elements
    after the given cursor.

    Returns:
        boolean SQL clause
    """

    assert cursor.kind and cursor.timestamp and cursor.id
    if cursor.kind != expected_kind:
        raise ExplicitError(
            f"cursor '{cursor}' invalid: "
            f"expected cursor of kind {expected_kind.name}"
        )
    return or_(
        timestamp_row < cursor.timestamp,
        and_(timestamp_row == cursor.timestamp, id_row > cursor.id),
    )


def _join_document_data(table_expr: Any) -> Any:
    """Applies joins to add data necessary to apply document filters."""

    return (
        table_expr.join(
            document_lecture,
            documents.c.document_id == document_lecture.c.document_id,
        )
        .join(
            document_examiner,
            documents.c.document_id == document_examiner.c.document_id,
        )
        .join(lectures, document_lecture.c.lecture_id == lectures.c.lecture_id)
    )


def _execute_with_count(
    connection: Connection, stmt: Any, limit: int
) -> Tuple[Iterable[Row], int]:
    stmt_with_count = (
        select(
            # use window function for counting, so we need only a single query
            func.count().over().label("count"),
            text("*"),
        )
        .select_from(stmt.subquery())
        .limit(limit)
    )
    rows = connection.execute(stmt_with_count).all()
    count = 0
    if len(rows) > 0:
        count = rows[0].count
    return rows, count

def _execute_orm_with_count(
    connection: Connection, stmt: Any, limit: int
) -> Tuple[Iterable[Row], int]:
    stmt_with_count = (
        stmt
        .add_columns(func.count().over().label("count"))
        .limit(limit)
    )
    rows = connection.execute(stmt_with_count).all()
    count = 0
    if len(rows) > 0:
        count = rows[0].count
    return rows, count



def documents_query(
    context: GQLContext,
    filters: List[DocumentFilter],
    cursor: Optional[Cursor] = None,
    count: int = 100,
) -> DocumentCursor:
    # check permissions
    if any(f.applies_to_metadata() for f in filters):
        perm = Permission.ACCESS_DOCUMENT_METADATA
        if not context.actor.has_permissions(perm):
            raise APIPermissionError(
                f"Access denied. Required permission: {perm.value}"
            )

    limit = _restrict_pagination_count(count)
    clauses = [f.transform() for f in filters]

    if cursor is not None:
        clauses.append(
            _elements_after_cursor_clause(
                cursor,
                CursorKind.DOCUMENT,
                documents.c.exam_date,
                documents.c.document_id,
            )
        )
    if not context.actor.has_permissions(
        Permission.QUERY_NON_PUBLIC_DOCUMENTS
    ):
        clauses.append(documents.c.public)
    condition = conjunction(clauses)

    with database.connect() as connection:
        tables = documents.outerjoin(
            uploads_unified,
            uploads_unified.c.document_id == documents.c.document_id,
        ).outerjoin(
            exam_requests,
            exam_requests.c.document_id == documents.c.document_id,
        )
        tables = _join_document_data(tables)
        stmt = (
            select(
                documents.c.document_id,
                documents.c.exam_date,
                documents.c.semester,
                documents.c.languages,
                documents.c.public_comment,
                documents.c.internal_comment,
                documents.c.document_type,
                documents.c.file_exists,
                documents.c.num_pages,
                documents.c.published_on,
                documents.c.downloadable,
                documents.c.rating,
                documents.c.last_updated,
                # hstore_to_json is needed to work around
                # an hstore parsing bug in sqlalchemy
                func.hstore_to_json(documents.c.data).label("data"),
            )
            # columns for DISTINCT ON must correspond to ORDER BY
            .distinct(documents.c.exam_date, documents.c.document_id)
            .select_from(tables)
            .where(condition)
            .order_by(desc(documents.c.exam_date), documents.c.document_id)
        )
        rows, count = _execute_with_count(connection, stmt, limit)
        result = [Document.from_db(row) for row in rows]

        cursor = None
        if count > limit:
            # we need to paginate the result, using the last row as cursor
            last = result[-1]
            date: datetime.date = last.date
            cursor = Cursor(
                CursorKind.DOCUMENT,
                datetime.datetime(date.year, date.month, date.day),
                last.id,
            )

    return DocumentCursor(result, cursor, count)


def orders_query(
    filters: List[OrderFilter],
    cursor: Optional[Cursor] = None,
    count: int = 100,
) -> OrderCursor:
    limit = _restrict_pagination_count(count)
    clauses = [f.transform() for f in filters]

    if cursor is not None:
        clauses.append(
            _elements_after_cursor_clause(
                cursor,
                CursorKind.ORDER,
                orders.c.last_updated,
                orders.c.order_id,
            )
        )
    condition = conjunction(clauses)

    with database.connect() as connection:
        stmt = (
            select(
                orders.c.order_id,
                orders.c.user_identifier,
                orders.c.state,
                orders.c.created,
                orders.c.last_updated,
            )
            # columns for DISTINCT ON must correspond to ORDER BY
            .distinct(orders.c.last_updated, orders.c.order_id)
            .select_from(
                orders.join(
                    order_lecture,
                    orders.c.order_id == order_lecture.c.order_id,
                ).join(
                    order_examiner,
                    orders.c.order_id == order_examiner.c.order_id,
                )
            )
            .where(condition)
            .order_by(desc(orders.c.last_updated), orders.c.order_id)
        )
        rows, count = _execute_with_count(connection, stmt, limit)
        result = [Order.from_db(row) for row in rows]

        cursor = None
        if count > limit:
            # we need to paginate the result, using the last row as cursor
            last = result[-1]
            cursor = Cursor(CursorKind.ORDER, last.last_updated, last.id)

    return OrderCursor(result, cursor, count)


def deposits_query(
    filters: List[DepositFilter],
    cursor: Optional[Cursor] = None,
    count: int = 100,
) -> DepositCursor:
    limit = _restrict_pagination_count(count)
    clauses = [f.transform() for f in filters]

    if cursor is not None:
        clauses.append(
            _elements_after_cursor_clause(
                cursor,
                CursorKind.DEPOSIT,
                deposits.c.created,
                deposits.c.deposit_id,
            )
        )
    condition = conjunction(clauses)

    with database.connect() as connection:
        stmt = (
            select(
                deposits.c.deposit_id,
                deposits.c.user_identifier,
                deposits.c.created,
                deposits.c.value,
                deposits.c.comment,
            )
            # columns for DISTINCT ON must correspond to ORDER BY
            .distinct(deposits.c.created, deposits.c.deposit_id)
            .select_from(
                deposits.join(
                    deposit_lecture,
                    deposits.c.deposit_id == deposit_lecture.c.deposit_id,
                )
            )
            .where(condition)
            .order_by(desc(deposits.c.created), deposits.c.deposit_id)
        )
        rows, count = _execute_with_count(connection, stmt, limit)
        result = [Deposit.from_db(row) for row in rows]

        cursor = None
        if count > limit:
            # we need to paginate the result, using the last row as cursor
            last = result[-1]
            cursor = Cursor(CursorKind.DEPOSIT, last.created, last.id)

    return DepositCursor(result, cursor, count)


def _get_uploads(
    connection: Connection,
    tables: Any,
    clauses: List[Any],
    cursor: Optional[Cursor],
    limit: int,
) -> Tuple[List[DocumentUpload], int]:
    if cursor is not None:
        clauses.append(
            _elements_after_cursor_clause(
                cursor,
                CursorKind.UPLOAD,
                uploads_unified.c.created,
                uploads_unified.c.upload_id,
            )
        )
    condition = conjunction(clauses)

    stmt = (
        select(
            uploads_unified.c.upload_id,
            uploads_unified.c.user_identifier,
            uploads_unified.c.state,
            uploads_unified.c.created,
            uploads_unified.c.deposit_available,
            uploads_unified.c.reward_available,
            uploads_unified.c.assigned_user,
        )
        # columns for DISTINCT ON must correspond to ORDER BY
        .distinct(
            uploads_unified.c.created, uploads_unified.c.upload_id
        )
        .select_from(tables)
        .outerjoin(users, uploads_unified.c.assigned_user == users.c.identifier)
        .where(condition)
        .where(
            or_(
                uploads_unified.c.assigned_user.is_(None),
                users.c.role == UserRoles.CLERK.to_db_str(),
            )
        )
        .order_by(
            desc(uploads_unified.c.created),
            uploads_unified.c.upload_id,
        )
    )
    rows, count = _execute_with_count(connection, stmt, limit)
    result = [DocumentUpload.from_db(row) for row in rows]
    return result, count


def uploads_query(
    context: GQLContext,
    filters: List[UploadFilter],
    cursor: Optional[Cursor] = None,
    count: int = 100,
) -> UploadCursor:
    # check permissions
    if any(f.assigned_user is not None for f in filters):
        perm = Permission.ACCESS_USER_DATA
        if not context.actor.has_permissions(perm):
            raise APIPermissionError(
                f"Access denied. Required permission: {perm.value}"
            )

    limit = _restrict_pagination_count(count)
    clauses = [f.transform() for f in filters]

    with database.connect() as connection:
        tables = uploads_unified.join(
            documents,
            uploads_unified.c.document_id == documents.c.document_id,
        ).outerjoin(
            exam_requests,
            exam_requests.c.document_id == documents.c.document_id,
        )
        tables = _join_document_data(tables)
        result, count = _get_uploads(
            connection, tables, clauses, cursor, limit
        )

    cursor = None
    if count > limit:
        # we need to paginate the result, using the last row as cursor
        last = result[-1]
        cursor = Cursor(CursorKind.UPLOAD, last.created, last.id)
    return UploadCursor(result, cursor, count)


def _get_exam_requests(
    connection: Connection,
    tables: Any,
    clauses: List[Any],
    cursor: Optional[Cursor],
    limit: int,
) -> Tuple[List[ExamRequest], int]:
    if cursor is not None:
        clauses.append(
            _elements_after_cursor_clause(
                cursor,
                CursorKind.REQUEST,
                exam_requests.c.created,
                exam_requests.c.request_id,
            )
        )
    condition = conjunction(clauses)

    stmt = (
        select(
            exam_requests.c.request_id,
            exam_requests.c.state,
            exam_requests.c.created,
            exam_requests.c.assigned_user,
            exam_requests.c.archived,
        )
        # columns for DISTINCT ON must correspond to ORDER BY
        .distinct(exam_requests.c.created, exam_requests.c.request_id)
        .select_from(tables)
        .outerjoin(users, exam_requests.c.assigned_user == users.c.identifier)
        .where(condition)
        .where(
            or_(
                exam_requests.c.assigned_user.is_(None),
                users.c.role == UserRoles.CLERK.to_db_str(),
            )
        )
        .order_by(
            desc(exam_requests.c.created),
            exam_requests.c.request_id,
        )
    )
    rows, count = _execute_with_count(connection, stmt, limit)
    result = [ExamRequest.from_db(row) for row in rows]
    return result, count


def exam_requests_query(
    context: GQLContext,
    filters: List[ExamRequestFilter],
    cursor: Optional[Cursor] = None,
    count: int = 100,
) -> ExamRequestCursor:
    # check permissions
    if any(f.assigned_user is not None for f in filters):
        perm = Permission.ACCESS_USER_DATA
        if not context.actor.has_permissions(perm):
            raise APIPermissionError(
                f"Access denied. Required permission: {perm.value}"
            )

    limit = _restrict_pagination_count(count)
    clauses = [f.transform() for f in filters]

    with database.connect() as connection:
        tables = exam_requests.join(
            documents,
            exam_requests.c.document_id == documents.c.document_id,
        ).outerjoin(
            uploads_unified,
            uploads_unified.c.document_id == documents.c.document_id,
        )
        tables = _join_document_data(tables)
        result, count = _get_exam_requests(
            connection, tables, clauses, cursor, limit
        )

    cursor = None
    if count > limit:
        # we need to paginate the result, using the last row as cursor
        last = result[-1]
        cursor = Cursor(CursorKind.REQUEST, last.created, last.id)
    return ExamRequestCursor(result, cursor, count)


def tasks_query(
    context: GQLContext,
    filters: List[TaskFilter],
    cursor: Optional[Cursor] = None,
    count: int = 100,
) -> TaskCursor:
    # check permissions
    if any(f.assigned_user is not None for f in filters):
        perm = Permission.ACCESS_USER_DATA
        if not context.actor.has_permissions(perm):
            raise APIPermissionError(
                f"Access denied. Required permission: {perm.value}"
            )

    limit = _restrict_pagination_count(count)
    upload_clauses = [f.transform_for_uploads() for f in filters]
    request_clauses = [f.transform_for_exam_requests() for f in filters]
    upload_cursor = None
    request_cursor = None
    if cursor is not None:
        [upload_cursor, request_cursor] = cursor.to_list()

    with database.connect() as connection:
        upload_list, upload_count = _get_uploads(
            connection, uploads_unified, upload_clauses, upload_cursor, limit
        )
        request_list, request_count = _get_exam_requests(
            connection, exam_requests, request_clauses, request_cursor, limit
        )

    @dataclass
    class TaskOrderingKey:
        """Implements the correct ordering for the tasks."""
        created: datetime.datetime
        id: UUID

        def __lt__(self, other: Any) -> bool:
            assert type(other) is type(self)
            if self.created > other.created:
                return True
            return bool(
                self.created == other.created and self.id < other.id
            )

    # combine and sort the results
    # (list comprehensions are necessary for type checking)
    result: List[Task] = [u for u in upload_list] + [e for e in request_list]
    result.sort(key=lambda t: TaskOrderingKey(t.created, t.id))

    cursor = None
    if len(result) >= limit:
        # Paginate the result, using the last of each type as (chained) cursor.
        # Note: Even if one of the lists is already traversed, we need to
        # keep a past the end cursor, so the chained cursor is valid (a null
        # cursor would return to the start). If no element is present, this is
        # achieved by keeping the input cursor
        result = result[:limit]
        found_upload = False
        found_request = False
        for element in reversed(result):
            if isinstance(element, DocumentUpload) and not found_upload:
                found_upload = True
                upload_cursor = Cursor(
                    CursorKind.UPLOAD, element.created, element.id
                )
            elif isinstance(element, ExamRequest) and not found_request:
                found_request = True
                request_cursor = Cursor(
                    CursorKind.REQUEST, element.created, element.id
                )
        cursor = Cursor.from_list([upload_cursor, request_cursor])
    return TaskCursor(result, cursor, upload_count + request_count)


def users_query(
    filters: List[UserFilter], count: Optional[int]
) -> List[UserData]:
    condition = conjunction(f.transform() for f in filters)
    with database.connect() as connection:
        stmt = (
            select(users.c.identifier, users.c.display_name)
            .select_from(users)
            .where(condition)
            .where(users.c.role==UserRoles.CLERK.to_db_str())
            # return users with recent login first
            .order_by(desc(users.c.last_login))
        )
        # Note: this endpoint is not paginated and returns all results if
        # count is null
        if count is not None:
            stmt = stmt.limit(max(count, 0))

        result = connection.execute(stmt)
        return [UserData.from_db(row) for row in result]


def _transactions_query_impl(
    filters: List[TransactionFilter],
    cursor: Optional[Cursor],
    count: int,
    enforced_user: Optional[str],
) -> TransactionCursor:
    limit = _restrict_pagination_count(count)
    clauses = [f.transform() for f in filters]

    if cursor is not None:
        clauses.append(
            _elements_after_cursor_clause(
                cursor,
                CursorKind.TRANSACTION,
                transactions.c.timestamp,
                transactions.c.public_id,
            )
        )
    if enforced_user is not None:
        clauses.append(transactions.c.username == enforced_user)
    condition = conjunction(clauses)

    with database.connect() as connection:
        stmt = (
            select(
                transactions.c.public_id,
                transactions.c.transaction_id,
                transactions.c.value,
                transactions.c.net_value,
                transactions.c.taxes,
                transactions.c.transaction_type,
                transactions.c.user_identifier,
                transactions.c.timestamp,
                transactions.c.undone,
                transactions.c.storno_id,
                transactions.c.username,
                transactions.c.comment,
            )
            # columns for DISTINCT ON must correspond to ORDER BY
            .distinct(transactions.c.timestamp, transactions.c.transaction_id)
            .select_from(transactions)
            .join(users, transactions.c.username == users.c.identifier)
            .where(condition)
            .where(users.c.role == UserRoles.CLERK.to_db_str())
            .order_by(
                desc(transactions.c.timestamp), transactions.c.transaction_id
            )
        )
        rows, count = _execute_with_count(connection, stmt, limit)
        result = [Transaction.from_db(row) for row in rows]

        cursor = None
        if count > limit:
            # we need to paginate the result, using the last row as cursor
            last = result[-1]
            cursor = Cursor(CursorKind.TRANSACTION, last.timestamp, last.id)

    return TransactionCursor(result, cursor, count)


def transactions_query(
    filters: List[TransactionFilter],
    cursor: Optional[Cursor] = None,
    count: int = 100,
) -> TransactionCursor:
    return _transactions_query_impl(filters, cursor, count, None)


def own_transactions_query(
    filters: List[TransactionFilter],
    actor: Actor,
    cursor: Optional[Cursor] = None,
    count: int = 100,
) -> TransactionCursor:
    assert isinstance(actor, Actor)
    if actor.user is None:
        raise ExplicitError(
            "Endpoint is only accessible for authenticated users."
        )
    username = actor.user.identifier
    return _transactions_query_impl(filters, cursor, count, username)


def transactions_summary(
    filters: List[TransactionFilter]
) -> TransactionSummary:
    condition = conjunction(f.transform() for f in filters)

    with database.connect() as connection:
        stmt = (
            select(
                func.sum(transactions.c.value),
                func.sum(transactions.c.net_value),
                transactions.c.taxes,
                transactions.c.transaction_type,
            )
            .select_from(transactions)
            .where(condition)
            .group_by(transactions.c.taxes, transactions.c.transaction_type)
        )
        result = connection.execute(stmt)

        zero = Money(Decimal(0))
        total_value = zero
        values_per_type: Dict[TransactionType, Tuple[Money, Money]] = {}
        # note: we can not just hardcode two kinds of taxes, since it is
        # possible that the tax value has changed between transactions
        tax_values: Dict[int, Money] = {}
        for val_db, net_val_db, taxes, type_str in result:
            val = Money.from_db(val_db)
            net_val = Money.from_db(net_val_db)

            # update total value and values for this type of transaction
            total_value += val
            type = TransactionType.from_db_str(type_str)
            (old_val, old_net) = values_per_type.get(type, (zero, zero))
            values_per_type[type] = (old_val + val, old_net + net_val)

            # update tax value
            tax_values[taxes] = tax_values.get(taxes, zero) + (val - net_val)

    return TransactionSummary(
        total_value,
        tax_values.items(),
        ((t, v, n) for t, (v, n) in values_per_type.items()),
    )

def _information_banner_query_impl(
    filters: List[InformationBannerFilter],
    cursor: Optional[Cursor],
    count: int,
) -> InformationBannerCursor:
    limit = _restrict_pagination_count(count)
    clauses = [f.transform() for f in filters]

    if cursor is not None:
        clauses.append(
            _elements_after_cursor_clause(
                cursor,
                CursorKind.INFORMATION_BANNER,
                models.InformationBanner.creation_time,
                models.InformationBanner.banner_id
            )
        )
    condition = conjunction(clauses)

    with database.connect() as connection:
        stmt = (
            select(models.InformationBanner)
            .select_from(models.InformationBanner)
            .where(condition)
            .order_by(
                desc(models.InformationBanner.start_time), desc(models.InformationBanner.start_time)
            )
        )
        rows, count = _execute_orm_with_count(connection, stmt, limit)
        result = [InformationBanner.from_db(row) for row in rows]

        cursor = None
        if count > limit:
            # we need to paginate the result, using the last row as cursor
            last = result[-1]
            cursor = Cursor(CursorKind.INFORMATION_BANNER, last.creation_time, last.id)

    return InformationBannerCursor(result, cursor, count)

def information_banner_query(
    filters: List[InformationBannerFilter],
    cursor: Optional[Cursor] = None,
    count: int = 100,
) -> InformationBannerCursor:
    return _information_banner_query_impl(filters, cursor, count)

def _order_history_query_impl(
    filters: List[OrderHistoryFilter],
    cursor: Optional[Cursor],
    count: int,
) -> OrderHistoryCursor:
    limit = _restrict_pagination_count(count)
    clauses = [f.transform() for f in filters]

    if cursor is not None:
        clauses.append(
            _elements_after_cursor_clause(
                cursor,
                CursorKind.ORDER_HISTORY,
                models.UserOrderHistory.bought_on,
                models.UserOrderHistory.order_history_id
            )
        )
    condition = conjunction(clauses)

    with database.connect() as connection:
        stmt = (
            select(models.UserOrderHistory)
            .select_from(models.UserOrderHistory)
            .where(condition)
            .order_by(
                desc(models.UserOrderHistory.bought_on)
            )
        )
        rows, count = _execute_orm_with_count(connection, stmt, limit)
        result = [OrderHistory.from_db(row) for row in rows]
        cursor = None
        if count > limit:
            # we need to paginate the result, using the last row as cursor
            last = result[-1]
            cursor = Cursor(CursorKind.ORDER_HISTORY, last.bought_on, last.id)

    return OrderHistoryCursor(result, cursor, count)

def order_history_query(
    filters: List[OrderHistoryFilter],
    cursor: Optional[Cursor] = None,
    count: int = 100,
) -> OrderHistoryCursor:
    return _order_history_query_impl(filters, cursor, count)

def own_orders(
    user_id: UUID,
    filters: List[OrderFilter],
    cursor: Optional[Cursor] = None,
    count: int = 100,
) -> OrderCursor:
    limit = _restrict_pagination_count(count)
    clauses = [f.transform() for f in filters]

    if cursor is not None:
        clauses.append(
            _elements_after_cursor_clause(
                cursor,
                CursorKind.ORDER,
                orders.c.last_updated,
                orders.c.order_id,
            )
        )
    condition = conjunction(clauses)

    with database.connect() as connection:
        stmt = (
            select(
                orders.c.order_id,
                orders.c.user_identifier,
                orders.c.state,
                orders.c.created,
                orders.c.last_updated,
            )
            # columns for DISTINCT ON must correspond to ORDER BY
            .distinct(orders.c.last_updated, orders.c.order_id)
            .select_from(
                orders.join(
                    order_lecture,
                    orders.c.order_id == order_lecture.c.order_id,
                ).join(
                    order_examiner,
                    orders.c.order_id == order_examiner.c.order_id,
                ).join(models.t_user_order_mapping, models.t_user_order_mapping.c.order_id == orders.c.order_id)
            )
            .where(condition, models.t_user_order_mapping.c.user_id == user_id)
            .order_by(desc(orders.c.last_updated), orders.c.order_id)
        )
        rows, count = _execute_with_count(connection, stmt, limit)
        result = [Order.from_db(row) for row in rows]

        cursor = None
        if count > limit:
            # we need to paginate the result, using the last row as cursor
            last = result[-1]
            cursor = Cursor(CursorKind.ORDER, last.last_updated, last.id)

    return OrderCursor(result, cursor, count)