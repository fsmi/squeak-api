import datetime
from decimal import Decimal
from typing import Annotated, Any, Iterable, List, Optional, Tuple, Union

import strawberry
from sqlalchemy import (and_, desc, func, or_, select,  # type: ignore[import]
                        text)
from sqlalchemy.engine import Row  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from strawberry.types import Info

from squeak_api.error import (DataKind, GeneralError, InvalidIdError,
                              UserError, map_error, possible_errors)
from squeak_api.mutation import Mutation
from squeak_api.mutation_impl.common import check_id_list_is_valid

from . import cfg, database, metadata
from .auth import Actor
from .config import CurrencyConfig, DocumentsConfig, PriceConfig, Prices
from .context import GQLContext
from .database import (InitializeDBSchema, accounting_positions,
                       deposit_lecture, deposits, document_examiner,
                       document_lecture, documents, exam_requests, examiners,
                       faculties, lectures, order_examiner, order_lecture,
                       orders, printer_accounting_position, printers,
                       uploads_unified)
from .document import (Document, DocumentCursor, Examiner, Faculty, Lecture,
                       OralExam, WrittenExam)
from .filters import (DepositFilter, DocumentFilter, ExamRequestFilter,
                      OrderFilter, UploadFilter)
from .order import (Deposit, DepositCursor, DocumentUpload, ExamRequest,
                    ExamRequestCursor, Order, OrderCursor, UploadCursor)
from .permission import Permission
from .scalars import (AccountingPositionId, Cursor, CursorKind, DepositId,
                      DocumentId, Money, OrderId, PrinterId, RequestId,
                      UploadId)
from .utils.db_filters import conjunction
from .utils.gql_annotations import gql_field, gql_type
from .utils.mask_errors import MASK_ERRORS, ExplicitError


def _elementsAfterCursorClause(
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

    if cursor.kind != expected_kind:
        raise ExplicitError(
            f"cursor '{cursor}' invalid: "
            f"expected cursor of kind {expected_kind.name}"
        )
    return or_(
        timestamp_row < cursor.timestamp,
        and_(timestamp_row == cursor.timestamp, id_row >= cursor.id),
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


@gql_type
class AccountingPosition:
    id: AccountingPositionId
    name: str

    def __init__(self, id: AccountingPositionId, name: str):
        self.id = id
        self.name = name


PriceResult: Any = Annotated[
    Union[Prices, InvalidIdError, GeneralError],
    strawberry.union("PriceResult"),
]


@gql_type
class Printer:
    id: PrinterId
    name: str
    accounting_positions: List[AccountingPosition] = gql_field(
        """Accounting positions that can be used with this printer."""
    )

    def __init__(
        self,
        id: PrinterId,
        name: str,
        accounting_positions: List[AccountingPosition],
    ):
        self.id = id
        self.name = name
        self.accounting_positions = accounting_positions


@gql_type
class Config:
    @gql_field
    def site_name(self) -> str:
        return cfg.general.site_name

    @gql_field
    def currency(self) -> CurrencyConfig:
        return cfg.pricing.currency

    @gql_field
    def price(self) -> PriceConfig:
        return cfg.pricing.price

    @gql_field
    def documents(self) -> DocumentsConfig:
        return cfg.documents

    @gql_field
    def printers(self) -> List[Printer]:
        # note: printers without an associated accounting position are not
        # returned - these are not usable anyway
        with database.connect() as connection:
            stmt = select(
                printers.c.printer_id,
                printers.c.display_name,
                func.array_agg(accounting_positions.c.accounting_position_id),
                func.array_agg(accounting_positions.c.name),
            ).select_from(
                printers.join(
                    printer_accounting_position,
                    printers.c.printer_id
                    == printer_accounting_position.c.printer_id,
                ).join(
                    accounting_positions,
                    printer_accounting_position.c.accounting_position_id
                    == accounting_positions.c.accounting_position_id,
                )
            ).group_by(printers.c.printer_id)

            result = connection.execute(stmt)
            printer_list = []
            for p_id, p_name, acc_ids, acc_names in result:
                acc_position_list = [
                    AccountingPosition(id, name)
                    for id, name in zip(acc_ids, acc_names)
                ]
                printer_list.append(Printer(p_id, p_name, acc_position_list))
            return printer_list


@possible_errors(error_codes=["INVALID_ID", "DUPLICATE_ID"])
def priceImpl(
    document_ids: List[DocumentId],
    num_oral_exam_deposits: int,
    donation: Money,
) -> PriceResult:
    with database.connect() as connection:
        stmt = (
            select(documents.c.document_id, documents.c.num_pages)
            .select_from(documents)
            .where(documents.c.document_id.in_(document_ids))
        )
        result = connection.execute(stmt).all()

        try:
            ids = [row.document_id for row in result]
            check_id_list_is_valid(ids, document_ids, DataKind.DOCUMENT)
        except UserError as e:
            return map_error(e, (InvalidIdError, GeneralError))

        num_pages = 0
        for row in result:
            num_pages += row.num_pages
        return cfg.pricing.price.calculate_price(
            len(document_ids), num_pages, num_oral_exam_deposits, donation
        )


@gql_type
class Query:
    @gql_field
    def config(self) -> Config:
        return Config()

    @gql_field
    def me(self, info: Info[GQLContext, Any]) -> Actor:
        return info.context.actor

    @gql_field
    def faculties(self) -> List[Faculty]:
        """Returns a list of all available faculties."""

        with database.connect() as connection:
            stmt = select(
                faculties.c.faculty_id, faculties.c.name
            ).select_from(faculties)

            result = connection.execute(stmt)
            return [Faculty.from_db(row) for row in result]

    @gql_field
    def lectures(self, validated: Optional[bool] = True) -> List[Lecture]:
        """
        Returns a list of all available lectures. It is possible to filter for
        lectures that are (not) validated. With null, no filter is applied.
        """

        with database.connect() as connection:
            stmt = select(
                lectures.c.lecture_id,
                lectures.c.name,
                lectures.c.validated,
                lectures.c.comment,
            ).select_from(lectures)

            if validated is not None:
                stmt = stmt.where(lectures.c.validated == validated)
            result = connection.execute(stmt)
            return [Lecture.from_db(row) for row in result]

    @gql_field
    def examiners(self, validated: Optional[bool] = True) -> List[Examiner]:
        """
        Returns a list of all available examiners. It is possible to filter
        for examiners that are (not) validated. With null, no filter is
        applied.
        """

        with database.connect() as connection:
            stmt = select(
                examiners.c.examiner_id,
                examiners.c.name,
                examiners.c.validated,
                examiners.c.prename,
                examiners.c.institute,
            ).select_from(examiners)

            if validated is not None:
                stmt = stmt.where(examiners.c.validated == validated)
            result = connection.execute(stmt)
            return [Examiner.from_db(row) for row in result]

    @gql_field(perm=Permission.QUERY_PRICE, impl=priceImpl)
    def price(
        self,
        document_ids: List[DocumentId],
        num_oral_exam_deposits: int = 0,
        donation: Money = Money(Decimal(0)),
    ) -> PriceResult:
        """
        Calculates the price for printing the specified list of documents.
        Also, a number of deposits can be added to the price.

        Returns the prices or an error, if one of the ids is invalid.
        """
        return priceImpl(document_ids, num_oral_exam_deposits, donation)

    @gql_field(perm=Permission.QUERY_DOCUMENTS_BY_ID)
    def documents_by_id(
        self, ids: List[DocumentId]
    ) -> List[Optional[Document]]:
        """
        Returns the documents with the specified ids. If no document
        with that id exists, the corresponding entry in the list is null.
        """

        with database.connect() as connection:
            stmt = (
                select(
                    documents.c.document_id,
                    documents.c.exam_date,
                    documents.c.semester,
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
                .select_from(documents)
                .where(documents.c.document_id.in_(ids))
            )
            result = connection.execute(stmt)

            mapping = {}
            for row in result:
                mapping[row.document_id] = Document.from_db(row)

        return [mapping.get(id) for id in ids]

    @gql_field(perm=Permission.QUERY_DOCUMENTS)
    def documents(
        self,
        info: Info[GQLContext, Any],
        filters: List[DocumentFilter],
        cursor: Optional[Cursor] = None,
        count: int = 100,
    ) -> DocumentCursor:
        """
        Returns all documents that satisfy every specified filter in the given
        list. The returned documents are sorted by exam date (recent first).

        Filters that are specific to the type of the document (e.g.
        writtenSolutionType) don't affect documents of another type.

        The endpoint is paginated, i.e. it returns at most 100 results at once.
        If there are more values available, the result contains a cursor object
        that can be used to query subsequent values. The client can
        additionally provide a number to further limit the number of returned
        results.

        Note that without special permissions, only public documents are
        returned.
        """
        # check permissions
        if any(f.applies_to_metadata() for f in filters):
            perm = Permission.ACCESS_DOCUMENT_METADATA
            if not info.context.actor.has_permissions(perm):
                raise PermissionError(
                    f"Access denied. Required permission: {perm.value}"
                )

        # never return more than 100, but add lookahead of 1 for pagination
        limit = min(count, 100) + 1
        clauses = [f.transform() for f in filters]

        if cursor is not None:
            clauses.append(
                _elementsAfterCursorClause(
                    cursor,
                    CursorKind.DOCUMENT,
                    documents.c.exam_date,
                    documents.c.document_id,
                )
            )
        if not info.context.actor.has_permissions(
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
            if len(result) == limit:
                # we need to paginate the result, using the last row as cursor
                last = result[-1]
                result = result[:-1]
                date: datetime.date = last.date
                cursor = Cursor(
                    CursorKind.DOCUMENT,
                    datetime.datetime(date.year, date.month, date.day),
                    last.id,
                )

        return DocumentCursor(result, cursor, count)

    @gql_field(perm=Permission.QUERY_ORDERS_BY_ID)
    def orders_by_id(self, ids: List[OrderId]) -> List[Optional[Order]]:
        """
        Returns the orders with the specified ids. If no order
        with that id exists, the corresponding entry in the list is null.
        """

        with database.connect() as connection:
            stmt = (
                select(
                    orders.c.order_id,
                    orders.c.user_identifier,
                    orders.c.state,
                    orders.c.created,
                    orders.c.last_updated,
                )
                .select_from(orders)
                .where(orders.c.order_id.in_(ids))
            )
            result = connection.execute(stmt)

            mapping = {}
            for row in result:
                mapping[row.order_id] = Order.from_db(row)

        return [mapping.get(id) for id in ids]

    @gql_field(perm=Permission.QUERY_ORDERS)
    def orders(
        self,
        filters: List[OrderFilter],
        cursor: Optional[Cursor] = None,
        count: int = 100,
    ) -> OrderCursor:
        """
        Returns all orders that satisfy every specified filter in the given
        list. The returned orders are sorted by time of the last update
        (newest first).

        The endpoint is paginated, i.e. it returns at most 100 results at once.
        If there are more values available, the result contains a cursor object
        that can be used to query subsequent values. The client can
        additionally provide a number to further limit the number of returned
        results.
        """
        # never return more than 100, but add lookahead of 1 for pagination
        limit = min(count, 100) + 1
        clauses = [f.transform() for f in filters]

        if cursor is not None:
            clauses.append(
                _elementsAfterCursorClause(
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
            if len(result) == limit:
                # we need to paginate the result, using the last row as cursor
                last = result[-1]
                result = result[:-1]
                cursor = Cursor(CursorKind.ORDER, last.last_updated, last.id)

        return OrderCursor(result, cursor, count)

    @gql_field(perm=Permission.QUERY_DEPOSITS_BY_ID)
    def deposits_by_id(self, ids: List[DepositId]) -> List[Optional[Deposit]]:
        """
        Returns the deposits with the specified ids. If no deposit
        with that id exists, the corresponding entry in the list is null.
        """

        with database.connect() as connection:
            stmt = (
                select(
                    deposits.c.deposit_id,
                    deposits.c.user_identifier,
                    deposits.c.created,
                    deposits.c.value,
                    deposits.c.comment,
                )
                .select_from(deposits)
                .where(deposits.c.deposit_id.in_(ids))
            )
            result = connection.execute(stmt)

            mapping = {}
            for row in result:
                mapping[row.deposit_id] = Deposit.from_db(row)

        return [mapping.get(id) for id in ids]

    @gql_field(perm=Permission.QUERY_DEPOSITS)
    def deposits(
        self,
        filters: List[DepositFilter],
        cursor: Optional[Cursor] = None,
        count: int = 100,
    ) -> DepositCursor:
        """
        Returns all deposits that satisfy every specified filter in the given
        list. The returned deposits are sorted by time of creation
        (newest first).

        The endpoint is paginated, i.e. it returns at most 100 results at once.
        If there are more values available, the result contains a cursor object
        that can be used to query subsequent values. The client can
        additionally provide a number to further limit the number of returned
        results.
        """
        # never return more than 100, but add lookahead of 1 for pagination
        limit = min(count, 100) + 1
        clauses = [f.transform() for f in filters]

        if cursor is not None:
            clauses.append(
                _elementsAfterCursorClause(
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
            if len(result) == limit:
                # we need to paginate the result, using the last row as cursor
                last = result[-1]
                result = result[:-1]
                cursor = Cursor(CursorKind.DEPOSIT, last.created, last.id)

        return DepositCursor(result, cursor, count)

    @gql_field(perm=Permission.QUERY_UPLOADS_BY_ID)
    def uploads_by_id(
        self, ids: List[UploadId]
    ) -> List[Optional[DocumentUpload]]:
        """
        Returns the uploads with the specified ids. If no upload
        with that id exists, the corresponding entry in the list is null.
        """

        with database.connect() as connection:
            stmt = (
                select(
                    uploads_unified.c.upload_id,
                    uploads_unified.c.user_identifier,
                    uploads_unified.c.state,
                    uploads_unified.c.created,
                    uploads_unified.c.deposit_available,
                    uploads_unified.c.reward_available,
                )
                .select_from(uploads_unified)
                .where(uploads_unified.c.upload_id.in_(ids))
            )
            result = connection.execute(stmt)

            mapping = {}
            for row in result:
                mapping[row.upload_id] = DocumentUpload.from_db(row)

        return [mapping.get(id) for id in ids]

    @gql_field(perm=Permission.QUERY_UPLOADS)
    def uploads(
        self,
        filters: List[UploadFilter],
        cursor: Optional[Cursor] = None,
        count: int = 100,
    ) -> UploadCursor:
        """
        Returns all uploads that satisfy every specified filter in the given
        list. The returned uploads are sorted by time of creation
        (newest first).

        The endpoint is paginated, i.e. it returns at most 100 results at once.
        If there are more values available, the result contains a cursor object
        that can be used to query subsequent values. The client can
        additionally provide a number to further limit the number of returned
        results.
        """
        # never return more than 100, but add lookahead of 1 for pagination
        limit = min(count, 100) + 1
        clauses = [f.transform() for f in filters]

        if cursor is not None:
            clauses.append(
                _elementsAfterCursorClause(
                    cursor,
                    CursorKind.UPLOAD,
                    uploads_unified.c.created,
                    uploads_unified.c.upload_id,
                )
            )
        condition = conjunction(clauses)

        with database.connect() as connection:
            tables = uploads_unified.join(
                documents,
                uploads_unified.c.document_id == documents.c.document_id,
            ).outerjoin(
                exam_requests,
                exam_requests.c.document_id == documents.c.document_id,
            )
            tables = _join_document_data(tables)
            stmt = (
                select(
                    uploads_unified.c.upload_id,
                    uploads_unified.c.user_identifier,
                    uploads_unified.c.state,
                    uploads_unified.c.created,
                    uploads_unified.c.deposit_available,
                    uploads_unified.c.reward_available,
                )
                # columns for DISTINCT ON must correspond to ORDER BY
                .distinct(
                    uploads_unified.c.created, uploads_unified.c.upload_id
                )
                .select_from(tables)
                .where(condition)
                .order_by(
                    desc(uploads_unified.c.created),
                    uploads_unified.c.upload_id,
                )
            )
            rows, count = _execute_with_count(connection, stmt, limit)
            result = [DocumentUpload.from_db(row) for row in rows]

            cursor = None
            if len(result) == limit:
                # we need to paginate the result, using the last row as cursor
                last = result[-1]
                result = result[:-1]
                cursor = Cursor(CursorKind.UPLOAD, last.created, last.id)

        return UploadCursor(result, cursor, count)

    @gql_field(perm=Permission.QUERY_REQUESTS_BY_ID)
    def exam_requests_by_id(
        self, ids: List[RequestId]
    ) -> List[Optional[ExamRequest]]:
        """
        Returns the exam requests with the specified ids. If no request
        with that id exists, the corresponding entry in the list is null.
        """

        with database.connect() as connection:
            stmt = (
                select(
                    exam_requests.c.request_id,
                    exam_requests.c.state,
                    exam_requests.c.created,
                )
                .select_from(exam_requests)
                .where(exam_requests.c.request_id.in_(ids))
            )
            result = connection.execute(stmt)

            mapping = {}
            for row in result:
                mapping[row.request_id] = ExamRequest.from_db(row)

        return [mapping.get(id) for id in ids]

    @gql_field(perm=Permission.QUERY_REQUESTS)
    def exam_requests(
        self,
        filters: List[ExamRequestFilter],
        cursor: Optional[Cursor] = None,
        count: int = 100,
    ) -> ExamRequestCursor:
        """
        Returns all exam requests that satisfy every specified filter in the
        given list. The returned exam requests are sorted by time of creation
        (newest first).

        The endpoint is paginated, i.e. it returns at most 100 results at once.
        If there are more values available, the result contains a cursor object
        that can be used to query subsequent values. The client can
        additionally provide a number to further limit the number of returned
        results.
        """
        # never return more than 100, but add lookahead of 1 for pagination
        limit = min(count, 100) + 1
        clauses = [f.transform() for f in filters]

        if cursor is not None:
            clauses.append(
                _elementsAfterCursorClause(
                    cursor,
                    CursorKind.REQUEST,
                    exam_requests.c.created,
                    exam_requests.c.request_id,
                )
            )
        condition = conjunction(clauses)

        with database.connect() as connection:
            tables = exam_requests.join(
                documents,
                exam_requests.c.document_id == documents.c.document_id,
            ).outerjoin(
                uploads_unified,
                uploads_unified.c.document_id == documents.c.document_id,
            )
            tables = _join_document_data(tables)
            stmt = (
                select(
                    exam_requests.c.request_id,
                    exam_requests.c.state,
                    exam_requests.c.created,
                )
                # columns for DISTINCT ON must correspond to ORDER BY
                .distinct(exam_requests.c.created, exam_requests.c.request_id)
                .select_from(tables)
                .where(condition)
                .order_by(
                    desc(exam_requests.c.created),
                    exam_requests.c.request_id,
                )
            )
            rows, count = _execute_with_count(connection, stmt, limit)
            result = [ExamRequest.from_db(row) for row in rows]

            cursor = None
            if len(result) == limit:
                # we need to paginate the result, using the last row as cursor
                last = result[-1]
                result = result[:-1]
                cursor = Cursor(CursorKind.REQUEST, last.created, last.id)

        return ExamRequestCursor(result, cursor, count)


schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    types=[WrittenExam, OralExam, Permission] + metadata.metadata_types,
    extensions=[MASK_ERRORS, InitializeDBSchema],
)
