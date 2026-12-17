from dataclasses import dataclass
from typing import Any, List, Optional, Tuple, Union, Iterable

import ipaddress
import jwt
from jwt.exceptions import PyJWTError  # type: ignore[import]
from starlette.requests import Request
from starlette.responses import Response
from starlette.websockets import WebSocket
from strawberry.asgi import GraphQL
from strawberry.dataloader import DataLoader
from strawberry.schema import Schema
from strawberry.subscriptions import MULTIPART_SUBSCRIPTION_PROTOCOL

from . import cfg, database
from .accounting import AccountingPosition, BillingPoint, PaymentMethod, Transaction
from .auth import Actor, User, UserData, UserRoles
from .document import Document, Examiner, Faculty, Lecture, RewardCategory
from .information_banner import InformationBannerText
from .loaders import (calculate_num_documents_and_pages_of_order,
                      load_accounting_position_of_transaction,
                      load_aliases_of_lecture,
                      load_billing_points_of_accounting_position,
                      load_deposit_of_upload, load_document_of_request,
                      load_document_of_upload, load_documents_of_order,
                      load_examiners_of_document, load_examiners_of_order,
                      load_faculty_of_lecture, load_lectures_of_deposit,
                      load_lectures_of_document, load_lectures_of_order,
                      load_user_data_from_username, load_texts_of_information_banner,
                      load_documents_of_print_job, load_transactions_of_print_job,
                      load_num_pages_of_print_job, load_user_of_order,
                      load_payment_method_of_transaction)
from .order import Deposit
from .permission import Permission
from .scalars import (AccountingPositionId, DepositId, DocumentId, LectureId,
                      OrderId, RequestId, UploadId, InformationBannerId, PrintJobId, UserId)
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from .print_management.client import PrintManagementClient
else:
    PrintManagementClient = Any


@dataclass
class GQLContext:
    """
    The context that is created for each request
    and enables lazy loading of values.
    """
    request: Request
    actor: Actor
    print_management: PrintManagementClient
    lectures_of_document: DataLoader[DocumentId, List[Lecture]]
    examiners_of_document: DataLoader[DocumentId, List[Examiner]]
    faculty_of_document: DataLoader[DocumentId, Faculty]
    aliases_of_lecture: DataLoader[LectureId, List[str]]
    faculty_of_lecture: DataLoader[LectureId, Faculty]
    rewards_of_lecture: DataLoader[LectureId, List[RewardCategory]]
    documents_of_order: DataLoader[OrderId, List[Document]]
    lectures_of_order: DataLoader[OrderId, List[Lecture]]
    examiners_of_order: DataLoader[OrderId, List[Examiner]]
    num_documents_and_pages_of_order: DataLoader[OrderId, Tuple[int, int]]
    lectures_of_deposit: DataLoader[DepositId, List[Lecture]]
    document_of_upload: DataLoader[UploadId, Document]
    document_of_request: DataLoader[RequestId, Document]
    deposit_of_upload: DataLoader[UploadId, Optional[Deposit]]
    accounting_position_of_transaction: DataLoader[int, AccountingPosition]
    payment_method_of_transaction: DataLoader[int, PaymentMethod]
    billing_points_of_accounting_position: DataLoader[
        AccountingPositionId, List[BillingPoint]
    ]
    user_data: DataLoader[str, UserData]
    texts_of_information_banner: DataLoader[InformationBannerId, List[InformationBannerText]]
    documents_of_print_job: DataLoader[PrintJobId, List[Document]]
    transactions_of_print_job: DataLoader[PrintJobId, List[Transaction]]
    num_pages_of_print_job: DataLoader[PrintJobId, int]
    order_user: DataLoader[OrderId, Optional[UserId]]

    def has_permissions(
        self,
        permissions: Union[Iterable[Permission], Permission],
    ) -> bool:
        try:
            ip = ipaddress.ip_address(self.request.client.host)
            if isinstance(permissions, Permission):
                _permissions = {permissions}
            else:
                _permissions = set(permissions)
            for (net, perms) in cfg.auth.ip_based_permissions:
                if ip in net and ip.version == net.version:
                    if _permissions.issubset(perms):
                        return True
        except ValueError:
            pass
        return self.actor.has_permissions(permissions)

def create_context(actor: Actor, request: Request, print_management: Optional[PrintManagementClient] = None) -> GQLContext:
    print_management = print_management or request.app.state.print_management
    lectures_of_document = DataLoader(load_fn=load_lectures_of_document)
    examiners_of_document = DataLoader(load_fn=load_examiners_of_document)
    aliases_of_lecture = DataLoader(load_fn=load_aliases_of_lecture)
    faculty_of_lecture = DataLoader(load_fn=load_faculty_of_lecture)
    documents_of_order = DataLoader(load_fn=load_documents_of_order)
    lectures_of_order = DataLoader(load_fn=load_lectures_of_order)
    examiners_of_order = DataLoader(load_fn=load_examiners_of_order)
    num_documents_and_pages_of_order = DataLoader(
        load_fn=calculate_num_documents_and_pages_of_order
    )
    lectures_of_deposit = DataLoader(load_fn=load_lectures_of_deposit)
    document_of_upload = DataLoader(load_fn=load_document_of_upload)
    document_of_request = DataLoader(load_fn=load_document_of_request)
    deposit_of_upload = DataLoader(load_fn=load_deposit_of_upload)
    accounting_position_of_transaction = DataLoader(
        load_fn=load_accounting_position_of_transaction
    )
    payment_method_of_transaction = DataLoader(
        load_fn=load_payment_method_of_transaction
    )
    billing_points_of_accounting_position = DataLoader(
        load_fn=load_billing_points_of_accounting_position
    )
    user_data = DataLoader(load_fn=load_user_data_from_username)
    texts_of_information_banner = DataLoader(load_fn=load_texts_of_information_banner)
    documents_of_print_job = DataLoader(load_fn=load_documents_of_print_job)
    transactions_of_print_job = DataLoader(load_fn=load_transactions_of_print_job)
    num_pages_of_print_job = DataLoader(load_fn=load_num_pages_of_print_job)
    order_user = DataLoader(load_fn=load_user_of_order)

    # the faculty of a document is not stored separately
    # but read from its lectures
    async def load_faculty_of_document(
        keys: List[DocumentId],
    ) -> List[Faculty]:
        return [
            await faculty_of_lecture.load(
                (await lectures_of_document.load(d_id))[0].id
            )
            for d_id in keys
        ]

    # available rewards are determined by the according plugin
    async def load_rewards_of_lecture(
        keys: List[LectureId]
    ) -> List[List[RewardCategory]]:
        with database.connect() as connection:
            result = cfg.rewards.reward_policy.rewards_for_lectures(
                connection, keys
            )
            assert len(keys) == len(result)
            return result

    faculty_of_document = DataLoader(load_fn=load_faculty_of_document)
    rewards_of_lecture = DataLoader(load_fn=load_rewards_of_lecture)

    return GQLContext(
        request,
        actor,
        print_management,
        lectures_of_document,
        examiners_of_document,
        faculty_of_document,
        aliases_of_lecture,
        faculty_of_lecture,
        rewards_of_lecture,
        documents_of_order,
        lectures_of_order,
        examiners_of_order,
        num_documents_and_pages_of_order,
        lectures_of_deposit,
        document_of_upload,
        document_of_request,
        deposit_of_upload,
        accounting_position_of_transaction,
        payment_method_of_transaction,
        billing_points_of_accounting_position,
        user_data,
        texts_of_information_banner,
        documents_of_print_job,
        transactions_of_print_job,
        num_pages_of_print_job,
        order_user
    )


def get_context_for_request(request: Union[Request, WebSocket], print_management:Optional[PrintManagementClient] = None) -> GQLContext:
    user = None
    provider = None
    if "authorization" in request.headers:
        header = request.headers["authorization"]

        token_bearer = "bearer "
        if header.lower().startswith(token_bearer):
            # remove 'Bearer ' prefix
            token = header[len(token_bearer):]

            try:
                claims = jwt.decode(
                    token, cfg.general.secret_key, algorithms=["HS256"]
                )
                provider = claims.get("provider", None)
                if provider is not None and provider in cfg.auth.providers:
                    user = User(
                        claims["id"],
                        claims["identifier"],
                        UserRoles.from_str(claims["role"]),
                        claims.get("displayName"),
                        claims["groups"],
                    )
            except PyJWTError:
                # Cannot decode JWT or it is expired, ignore it.
                pass

    return create_context(Actor(user, provider), request, print_management)


class GraphQLWithContext(GraphQL[GQLContext, Any]):
    """
    Represents a GQL application. Modifies the :code:`GraphQL` base class to
    initialize our custom context for requests.
    """
    print_management: Optional[PrintManagementClient]

    def __init__(self, schema: Schema, print_management: Optional[PrintManagementClient] = None):
        # Strawberrys GraphiQL is implemented through an html file
        # that loads external resources
        super().__init__(
            schema=schema, graphql_ide=None, multipart_uploads_enabled=True, subscription_protocols=[MULTIPART_SUBSCRIPTION_PROTOCOL]
        )
        self.print_management = print_management

    async def get_context(
        self,
        request: Union[Request, WebSocket],
        response: Union[Response, WebSocket],
    ) -> GQLContext:
        return get_context_for_request(request, print_management=self.print_management)
