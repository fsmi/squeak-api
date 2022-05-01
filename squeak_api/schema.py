import datetime
from typing import Any, List, Optional

import strawberry
from sqlalchemy import and_, desc, or_, select  # type: ignore[import]
from strawberry.types.info import Info

from squeak_api.mutation import Mutation

from . import cfg, database
from .config import CurrencyConfig, PriceConfig
from .context import GQLContext
from .database import (InitializeDBSchema, deposit_lecture, deposits,
                       document_examiner, document_lecture, documents,
                       exam_requests, examiners, faculties, lectures,
                       order_examiner, order_lecture, orders, uploads_unified)
from .document import (DocumentCursor, DocumentFilter, Examiner, Faculty,
                       Lecture, OralExam, WrittenExam)
from .loaders import document_from_db_values
from .order import (Deposit, DepositCursor, DepositFilter, DocumentUpload,
                    ExamRequest, ExamRequestCursor, ExamRequestFilter, Order,
                    OrderCursor, OrderFilter, UploadCursor, UploadFilter)
from .permission import Permission
from .scalars import (Cursor, CursorKind, DepositId, DocumentId, Money,
                      OrderId, RequestId, UploadId)
from .utils.db_filters import conjunction
from .utils.gql_annotations import gql_field, gql_type
from .utils.mask_errors import ExplicitError, MaskErrors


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


@gql_type
class Query:
    @gql_field
    def config(self) -> Config:
        return Config()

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

    @gql_field(perm=Permission.QUERY_PRICE)
    def price(
        self, documents: List[DocumentId], num_oral_exam_deposits: int = 0
    ) -> Optional[Money]:
        """
        Calculates the price for printing the specified list of documents.
        Also, a number of deposits can be added to the price.

        Returns the price or null, if one of the ids is invalid.
        """
        # Note: There might be cases where it would be better to return which
        # ID exactly is invalid in the error case. However, the natural way of
        # expressing this via an union of the result and an error does not
        # work here, because scalars are not allowed in unions.
        # Thus we would need to return a wrapper type, which would make the
        # API rather cumbersome to use.

        with database.connect() as connection:
            db_documents = database.documents
            stmt = (
                select(db_documents.c.num_pages)
                .select_from(db_documents)
                .where(db_documents.c.document_id.in_(documents))
            )
            result = connection.execute(stmt)

            if result.rowcount < len(documents):
                return None

            num_pages = 0
            for row in result:
                num_pages += row.num_pages
            return cfg.pricing.price.calculate_price(
                len(documents), num_pages, num_oral_exam_deposits
            )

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
        if not info.context.user.has_permission(
            Permission.QUERY_NON_PUBLIC_DOCUMENTS
        ):
            # map to boolean value (sqlalchemy overloads the != operator)
            clauses.append(documents.c.published_on != None)  # noqa: E711
        condition = conjunction(clauses)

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
                    documents.c.data,
                )
                # columns for DISTINCT ON must correspond to ORDER BY
                .distinct(documents.c.exam_date, documents.c.document_id)
                .select_from(
                    documents.join(
                        document_lecture,
                        documents.c.document_id
                        == document_lecture.c.document_id,
                    )
                    .join(
                        document_examiner,
                        documents.c.document_id
                        == document_examiner.c.document_id,
                    )
                    .join(
                        lectures,
                        document_lecture.c.lecture_id == lectures.c.lecture_id,
                    )
                )
                .where(condition)
                .order_by(desc(documents.c.exam_date), documents.c.document_id)
                .limit(limit)
            )
            cursor = None
            result = [
                document_from_db_values(
                    row.document_id, row.exam_date, row.semester,
                    row.public_comment, row.internal_comment,
                    row.document_type, row.file_exists, row.num_pages,
                    row.published_on, row.downloadable,
                    row.rating, row.last_updated, row.data,
                )
                for row in connection.execute(stmt)
            ]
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

        return DocumentCursor(result, cursor)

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
        list. The returned orders are sorted by time of creation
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
                    orders.c.created,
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
                )
                # columns for DISTINCT ON must correspond to ORDER BY
                .distinct(orders.c.created, orders.c.order_id)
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
                .order_by(desc(orders.c.created), orders.c.order_id)
                .limit(limit)
            )
            cursor = None
            result = [Order.from_db(row) for row in connection.execute(stmt)]
            if len(result) == limit:
                # we need to paginate the result, using the last row as cursor
                last = result[-1]
                result = result[:-1]
                cursor = Cursor(CursorKind.ORDER, last.created, last.id)

        return OrderCursor(result, cursor)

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
                .limit(limit)
            )
            cursor = None
            result = [Deposit.from_db(row) for row in connection.execute(stmt)]
            if len(result) == limit:
                # we need to paginate the result, using the last row as cursor
                last = result[-1]
                result = result[:-1]
                cursor = Cursor(CursorKind.DEPOSIT, last.created, last.id)

        return DepositCursor(result, cursor)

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
            stmt = (
                select(
                    uploads_unified.c.upload_id,
                    uploads_unified.c.user_identifier,
                    uploads_unified.c.state,
                    uploads_unified.c.created,
                )
                # columns for DISTINCT ON must correspond to ORDER BY
                .distinct(
                    uploads_unified.c.created, uploads_unified.c.upload_id
                )
                .select_from(
                    uploads_unified.join(
                        documents,
                        uploads_unified.c.document_id
                        == documents.c.document_id,
                    )
                    .join(
                        document_lecture,
                        documents.c.document_id
                        == document_lecture.c.document_id,
                    )
                    .join(
                        document_examiner,
                        documents.c.document_id
                        == document_examiner.c.document_id,
                    )
                    .join(
                        lectures,
                        document_lecture.c.lecture_id == lectures.c.lecture_id,
                    )
                )
                .where(condition)
                .order_by(
                    desc(uploads_unified.c.created),
                    uploads_unified.c.upload_id,
                )
                .limit(limit)
            )
            cursor = None
            result = [
                DocumentUpload.from_db(row) for row in connection.execute(stmt)
            ]
            if len(result) == limit:
                # we need to paginate the result, using the last row as cursor
                last = result[-1]
                result = result[:-1]
                cursor = Cursor(CursorKind.UPLOAD, last.created, last.id)

        return UploadCursor(result, cursor)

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
            stmt = (
                select(
                    exam_requests.c.request_id,
                    exam_requests.c.state,
                    exam_requests.c.created,
                )
                # columns for DISTINCT ON must correspond to ORDER BY
                .distinct(
                    exam_requests.c.created, exam_requests.c.request_id
                )
                .select_from(
                    exam_requests.join(
                        documents,
                        exam_requests.c.document_id
                        == documents.c.document_id,
                    )
                    .join(
                        document_lecture,
                        documents.c.document_id
                        == document_lecture.c.document_id,
                    )
                    .join(
                        document_examiner,
                        documents.c.document_id
                        == document_examiner.c.document_id,
                    )
                    .join(
                        lectures,
                        document_lecture.c.lecture_id == lectures.c.lecture_id,
                    )
                )
                .where(condition)
                .order_by(
                    desc(exam_requests.c.created),
                    exam_requests.c.request_id,
                )
                .limit(limit)
            )
            cursor = None
            result = [
                ExamRequest.from_db(row) for row in connection.execute(stmt)
            ]
            if len(result) == limit:
                # we need to paginate the result, using the last row as cursor
                last = result[-1]
                result = result[:-1]
                cursor = Cursor(CursorKind.REQUEST, last.created, last.id)

        return ExamRequestCursor(result, cursor)


schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    types=[WrittenExam, OralExam],
    extensions=[MaskErrors, InitializeDBSchema],
)
