from decimal import Decimal
from typing import Annotated, Any, List, Optional, Union, AsyncGenerator
import logging

from asyncio.queues import Queue
import strawberry
from sqlalchemy import func, select, literal, desc, or_, and_, cast   # type: ignore[import]
from sqlalchemy.sql.functions import coalesce
from strawberry.schema.config import StrawberryConfig
from strawberry.types import Info
from sqlalchemy.dialects.postgresql import INET

from .prometheus.graphql import PrometheusGraphQLExtension

from . import cfg, database, metadata
from .accounting import (AccountingPosition, PaymentMethod, Transaction,
                         TransactionCursor, TransactionSummary)
from .auth import Actor, UserData, UserRoles, AuthProviderInfo, Customer
from .config import CurrencyConfig, DocumentsConfig, PriceConfig, Prices
from .context import GQLContext
from .database import (InitializeDBSchema, accounting_positions, documents,
                       examiners, faculties, lectures, payment_methods,
                       printer_accounting_position, printers)
from . import models
from .document import (Document, DocumentCursor, Examiner, Faculty, Lecture,
                       OralExam, WrittenExam)
from .error import (DataKind, GeneralError, InvalidIdError, UserError,
                    map_error, possible_errors)
from .filters import (DepositFilter, DocumentFilter, ExamRequestFilter,
                      OrderFilter, TaskFilter, TransactionFilter, UploadFilter,
                      UserFilter, InformationBannerFilter, OrderHistoryFilter)
from .information_banner import InformationBanner, InformationBannerCursor
from .mutation import Mutation
from .mutation_impl.common import check_id_list_is_valid
from .order import (Deposit, DepositCursor, DocumentUpload, ExamRequest,
                    ExamRequestCursor, Order, OrderCursor, TaskCursor,
                    UploadCursor)
from .printing import PrintJob, PrintJobStateDescription, query_users_open_print_jobs
from .order_history import OrderHistoryCursor
from .permission import Permission
from .query_impl import filter_queries, id_queries
from .sales_stats import SalesStats, SalesStatsInput, query_sales_stats
from .scalars import (Cursor, DepositId, DocumentId, Money, OrderId, PrinterId,
                      RequestId, TransactionId, UploadId, PrintJobId, AuthProviderId, scalar_map)
from .utils.gql_annotations import gql_field, gql_type, gql_subscription
from .utils.mask_errors import MASK_ERRORS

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
def price_impl(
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

    @gql_field(perm=Permission.QUERY_PRICE, impl=price_impl)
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
        return price_impl(document_ids, num_oral_exam_deposits, donation)

    @gql_field(perm=Permission.ACCESS_USER_DATA)
    def users(
        self, filters: List[UserFilter], count: Optional[int] = 100
    ) -> List[UserData]:
        """
        Returns all registered users that satisfy every specified filter in the
        given list. The returned users are sorted by last login (recent first).

        Note: A user is registered after the first login.

        This endpoint is *not* paginated and returns all results if null is
        provided as count, but limits to 100 per default.
        """
        # It seems unnecessary to paginate here, since a user only consists of
        # to strings and no nested queries are supported (thus we have only a
        # single SQL query). It would also cause some complications with the
        # cursor, because the current cursors only support UUIDs as identifier
        return filter_queries.users_query(filters, count)

    @gql_field(perm=Permission.QUERY_DOCUMENTS_BY_ID)
    def documents_by_id(
        self, ids: List[DocumentId]
    ) -> List[Optional[Document]]:
        """
        Returns the documents with the specified ids. If no document
        with that id exists, the corresponding entry in the list is null.
        """
        return id_queries.documents_by_id(ids)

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
        return filter_queries.documents_query(
            info.context, filters, cursor, count
        )

    @gql_field(perm=Permission.QUERY_ORDERS_BY_ID)
    def orders_by_id(self, ids: List[OrderId]) -> List[Optional[Order]]:
        """
        Returns the orders with the specified ids. If no order
        with that id exists, the corresponding entry in the list is null.
        """
        return id_queries.orders_by_id(ids)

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
        return filter_queries.orders_query(filters, cursor, count)

    @gql_field(perm=Permission.QUERY_DEPOSITS_BY_ID)
    def deposits_by_id(self, ids: List[DepositId]) -> List[Optional[Deposit]]:
        """
        Returns the deposits with the specified ids. If no deposit
        with that id exists, the corresponding entry in the list is null.
        """
        return id_queries.deposits_by_id(ids)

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
        return filter_queries.deposits_query(filters, cursor, count)

    @gql_field(perm=Permission.QUERY_UPLOADS_BY_ID)
    def uploads_by_id(
        self, ids: List[UploadId]
    ) -> List[Optional[DocumentUpload]]:
        """
        Returns the uploads with the specified ids. If no upload
        with that id exists, the corresponding entry in the list is null.
        """
        return id_queries.uploads_by_id(ids)

    @gql_field(perm=Permission.QUERY_UPLOADS)
    def uploads(
        self,
        info: Info[GQLContext, Any],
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
        return filter_queries.uploads_query(
            info.context, filters, cursor, count
        )

    @gql_field(perm=Permission.QUERY_REQUESTS_BY_ID)
    def exam_requests_by_id(
        self, ids: List[RequestId]
    ) -> List[Optional[ExamRequest]]:
        """
        Returns the exam requests with the specified ids. If no request
        with that id exists, the corresponding entry in the list is null.
        """
        return id_queries.exam_requests_by_id(ids)

    @gql_field(perm=Permission.QUERY_REQUESTS)
    def exam_requests(
        self,
        info: Info[GQLContext, Any],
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
        return filter_queries.exam_requests_query(
            info.context, filters, cursor, count
        )

    @gql_field(perm=Permission.QUERY_TASKS)
    def tasks(
        self,
        info: Info[GQLContext, Any],
        filters: List[TaskFilter],
        cursor: Optional[Cursor] = None,
        count: int = 100,
    ) -> TaskCursor:
        """
        Returns all tasks that satisfy every specified filter in the given
        list. The returned tasks are sorted by time of creation (newest first).

        The endpoint is paginated, i.e. it returns at most 100 results at once.
        If there are more values available, the result contains a cursor object
        that can be used to query subsequent values. The client can
        additionally provide a number to further limit the number of returned
        results.
        """
        return filter_queries.tasks_query(
            info.context, filters, cursor, count
        )

    @gql_field
    def accounting_positions(self) -> List[AccountingPosition]:
        """Returns a list of all available accounting positions."""

        with database.connect() as connection:
            stmt = select(
                accounting_positions.c.accounting_position_id,
                accounting_positions.c.name,
            ).select_from(accounting_positions)

            result = connection.execute(stmt)
            return [AccountingPosition.from_db(row) for row in result]
        
    @gql_field
    def default_accounting_position(self, info: Info) -> Optional[AccountingPosition]:
        """Returns none or the default payment method the client should use."""

        with database.connect() as connection:

            client_ip = info.context.request.client.host
            stmt = (
                select(models.AccountingPositions)
                .join(
                    models.AccountingPositionsIpMapping,
                    models.AccountingPositions.accounting_position_id
                    == models.AccountingPositionsIpMapping.accounting_position_id,
                )
                .where(
                    cast(literal(client_ip), INET).op("<<=")(
                        models.AccountingPositionsIpMapping.ip_address
                    )
                )
                .order_by(
                    desc(func.masklen(models.AccountingPositionsIpMapping.ip_address))
                )
                .limit(1)
            )
            
            result = connection.execute(stmt).all()
            return AccountingPosition.from_db(result[0]) if not result == [] else None

    @gql_field
    def payment_methods(self) -> List[PaymentMethod]:
        """Returns a list of all available payment methods."""

        with database.connect() as connection:
            stmt = select(
                payment_methods.c.payment_method_id,
                payment_methods.c.name,
                payment_methods.c.can_payout,
                payment_methods.c.failure_prone,
            ).select_from(payment_methods)

            result = connection.execute(stmt)
            return [PaymentMethod.from_db(row) for row in result]

    @gql_field
    def default_payment_method(self) -> Optional[PaymentMethod]:
        """Return none or the default payment method."""

        with database.connect() as connection:

            stmt = select(
                payment_methods.c.payment_method_id,
                payment_methods.c.name,
                payment_methods.c.can_payout,
                payment_methods.c.failure_prone,
            ).select_from(payment_methods).where(payment_methods.c.is_default)

            result = connection.execute(stmt).first()

            return PaymentMethod.from_db(result) if result else None

    @gql_field(perm=Permission.QUERY_FINANCE_DATA_BY_ID)
    def transactions_by_id(
        self, ids: List[TransactionId]
    ) -> List[Optional[Transaction]]:
        """
        Returns the transactions with the specified ids. If no transaction
        with that id exists, the corresponding entry in the list is null.
        """
        return id_queries.transactions_by_id(ids)

    @gql_field(perm=Permission.QUERY_FINANCE_DATA)
    def transactions(
        self,
        filters: List[TransactionFilter],
        cursor: Optional[Cursor] = None,
        count: int = 100,
    ) -> TransactionCursor:
        """
        Returns all transactions that satisfy every specified filter in the
        given list. The returned transactions are sorted by time of creation
        (newest first).

        The endpoint is paginated, i.e. it returns at most 100 results at once.
        If there are more values available, the result contains a cursor object
        that can be used to query subsequent values. The client can
        additionally provide a number to further limit the number of returned
        results.
        """
        return filter_queries.transactions_query(filters, cursor, count)

    @gql_field(perm=Permission.QUERY_FINANCE_DATA_BY_ID)
    def own_transactions(
        self,
        info: Info[GQLContext, Any],
        filters: List[TransactionFilter],
        cursor: Optional[Cursor] = None,
        count: int = 100,
    ) -> TransactionCursor:
        """
        Equivalent to `transactions`, except that only transactions recorded
        by the currently authenticated user are returned.

        Returns the transactions that satisfy every specified filter in the
        given list. The returned transactions are sorted by time of creation
        (newest first).

        The endpoint is paginated, i.e. it returns at most 100 results at once.
        If there are more values available, the result contains a cursor object
        that can be used to query subsequent values. The client can
        additionally provide a number to further limit the number of returned
        results.
        """
        return filter_queries.own_transactions_query(
            filters, info.context.actor, cursor, count
        )

    @gql_field(perm=Permission.QUERY_FINANCE_DATA)
    def transactions_summary(
        self, filters: List[TransactionFilter]
    ) -> TransactionSummary:
        """
        Returns a financial summary of the transactions that satisfy every
        specified filter. The summary includes gross (brutto) as well as net
        (netto) values for each transaction type, as well as all applied taxes.
        """
        return filter_queries.transactions_summary(filters)
    
    @gql_field
    def active_information_banners(self) -> List[InformationBanner]:
        """Returns all currently active information banner, which should be shown."""

        with database.connect() as connection:

            stmt = (
                select(models.InformationBanner)
                .where(
                    coalesce(models.InformationBanner.visible_after, models.InformationBanner.start_time) <= func.now(),
                    or_(models.InformationBanner.end_time >= func.now(), models.InformationBanner.end_time == None))
                .order_by(
                    desc(models.InformationBanner.start_time), desc(models.InformationBanner.start_time)
                )
            )
            banners = connection.execute(stmt).all()
            return [InformationBanner.from_model(banner) for banner in banners]
        
    @gql_field
    def all_information_banners(
        self, 
        filters: List[InformationBannerFilter],
        cursor: Optional[Cursor] = None,
        count: int = 100,
    ) -> InformationBannerCursor:
        """
            Returns all information banner.
            
            The endpoint is paginated, i.e. it returns at most 100 results at once.
            If there are more values available, the result contains a cursor object
            that can be used to query subsequent values. The client can
            additionally provide a number to further limit the number of returned
            results.
        """

        return filter_queries.information_banner_query(filters, cursor, count)
    
    @gql_field
    def auth_providers(self) -> List[AuthProviderInfo]:
        """
            Returns all configured auth providers.
        """

        return [ AuthProviderInfo(key, cfg.auth.providers[key]['provider'].flow_type()) for key in cfg.auth.providers.keys() ]
    
    @gql_field(perm=Permission.QUERY_OWN_UPLOADS)
    def own_uploads(self, info: Info[GQLContext, Any]) -> List[DocumentUpload]:
        """
            Returns all uploads which are associated with the customer performing this request.
            This will fail if any other user not being a customer tries to query.
        """
        if cfg.auth.providers[info.context.actor.provider]["role"] != UserRoles.CUSTOMER:
            raise GeneralError("INVALID_USER_ROLE")

        customer_id = info.context.actor.user.identifier
        with database.connect() as connection:
            stmt = (
                select(models.Uploads)
                .select_from(models.t_customer_own_upload_mapping)
                .join(models.Uploads, models.t_customer_own_upload_mapping.c.upload_id == models.Uploads.upload_id)
                .where(models.t_customer_own_upload_mapping.c.customer_id == customer_id)
            )
            rows = connection.execute(stmt).all()
            return [DocumentUpload.from_db(row) for row in rows]
    
    @gql_field(perm=Permission.QUERY_OWN_ORDERS)
    def own_orders(
        self, 
        info: Info[GQLContext, Any],
        filters: List[OrderFilter] = [],
        cursor: Optional[Cursor] = None,
        count: int = 10
    ) -> OrderCursor:
        """
            Returns all uploads which are associated with the customer performing this request.
            This will fail if any other user not being a customer tries to query.

            The endpoint is paginated, i.e. it returns at most 100 results at once.
            If there are more values available, the result contains a cursor object
            that can be used to query subsequent values. The client can
            additionally provide a number to further limit the number of returned
            results.
        """
        if cfg.auth.providers[info.context.actor.provider]["role"] != UserRoles.CUSTOMER:
            return GeneralError("INVALID_USER_ROLE")

        customer_id = info.context.actor.user.identifier
        return filter_queries.own_orders(customer_id, filters, cursor, count)
        
    @gql_field(perm=Permission.QUERY_OWN_DEPOSITS)
    def own_deposits(self, info: Info[GQLContext, Any]) -> List[Deposit]:
        """
            Returns all uploads which are associated with the customer performing this request.
            This will fail if any other user not being a customer tries to query.
        """
        if cfg.auth.providers[info.context.actor.provider]["role"] != UserRoles.CUSTOMER:
            raise GeneralError("INVALID_USER_ROLE")

        customer_id = info.context.actor.user.identifier
        with database.connect() as connection:
            stmt = (
                select(models.Deposits)
                .select_from(models.t_customer_deposit_mapping)
                .join(models.Deposits, models.t_customer_deposit_mapping.c.deposit_id == models.Deposits.deposit_id)
                .where(models.t_customer_deposit_mapping.c.customer_id == customer_id)
            )
            rows = connection.execute(stmt).all()
            return [Deposit.from_db(row) for row in rows]
        
    @gql_field(perm=Permission.QUERY_OWN_ORDER_HISTORY)
    def own_order_history(
        self,
        filters: List[OrderHistoryFilter],
        cursor: Optional[Cursor] = None,
        count: int = 100,
    ) -> OrderHistoryCursor:
        """
        Returns all order history entries that satisfy every specified filter in the given
        list. The returned entries are sorted by time of the last update
        (newest first).

        The endpoint is paginated, i.e. it returns at most 100 results at once.
        If there are more values available, the result contains a cursor object
        that can be used to query subsequent values. The client can
        additionally provide a number to further limit the number of returned
        results.
        """
        return filter_queries.order_history_query(filters, cursor, count)

    @gql_field(perm=Permission.QUERY_SALES_STATS)
    def sales_stats(
        self, 
        input: SalesStatsInput
    ) -> Optional[SalesStats]:
        """
            Returns the sales stats corresonding to the specified input.
            May return nothing if no sales matching the  are recorded 
        """
        result = query_sales_stats(input)
        return result

    @gql_field(perm=Permission.PRINT_DOCUMENTS)
    def own_open_print_jobs(
        self,
        info: Info[GQLContext, Any],
    ) -> List[PrintJob]:
        """
            Returns all currently open print jobs of the user.
        """
        with database.connect() as connection:
            result = query_users_open_print_jobs(connection, info.context.actor.user.username)
        return result

@gql_type
class Subscription:
    @gql_subscription(perm=Permission.PRINT_DOCUMENTS)
    async def print_job_state(
        self,
        info: Info[GQLContext, Any],
        print_job_id: PrintJobId
    ) -> AsyncGenerator[Optional[PrintJobStateDescription]]:
        manager = info.context.print_management
        try:
            async for state in manager.subscribe(print_job_id):
                yield state
        except Exception as e:
            logging.error(f"could not subscribe to print_job {repr(e)}", exc_info=e)
            yield None

schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    subscription=Subscription,
    types=[WrittenExam, OralExam, Permission, Customer] + metadata.metadata_types,
    extensions=[MASK_ERRORS, InitializeDBSchema, PrometheusGraphQLExtension],
    config=StrawberryConfig(scalar_map=scalar_map),
)

