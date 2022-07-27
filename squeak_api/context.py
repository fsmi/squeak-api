from dataclasses import dataclass
from typing import Iterable, List, Optional, Set, Tuple, Union

import jwt
from jwt.exceptions import PyJWTError  # type: ignore[import]
from starlette.requests import Request
from starlette.responses import Response
from starlette.websockets import WebSocket
from strawberry.asgi import GraphQL
from strawberry.dataloader import DataLoader

from . import (Deposit, DepositId, Document, DocumentId, Examiner, Faculty,
               Lecture, LectureId, OrderId, RequestId, UploadId, cfg, database)
from .document import DocumentType
from .loaders import (calculate_num_documents_and_pages_of_order,
                      load_aliases_of_lecture, load_deposit_of_upload,
                      load_document_of_request, load_document_of_upload,
                      load_documents_of_order, load_examiners_of_document,
                      load_examiners_of_order, load_faculty_of_lecture,
                      load_lectures_of_deposit, load_lectures_of_document,
                      load_lectures_of_order)
from .permission import Permission


class UserContext:
    """
    Information related to the user of the current query,
    specifically permissions.
    """

    permissions: Set[Permission]
    username: Optional[str]
    display_name: Optional[str]

    def __init__(
        self,
        permissions: Iterable[Permission] = [],
        username: Optional[str] = None,
        display_name: Optional[str] = None
    ) -> None:
        self.permissions = set(permissions)
        self.username = username
        self.display_name = display_name

    def has_permission(self, perm: Permission) -> bool:
        return perm in self.permissions


@dataclass
class GQLContext:
    """
    The context that is created for each request
    and enables lazy loading of values.
    """

    user: UserContext
    lectures_of_document: DataLoader[DocumentId, List[Lecture]]
    examiners_of_document: DataLoader[DocumentId, List[Examiner]]
    faculty_of_document: DataLoader[DocumentId, Faculty]
    aliases_of_lecture: DataLoader[LectureId, List[str]]
    faculty_of_lecture: DataLoader[LectureId, Faculty]
    rewards_of_lecture: DataLoader[LectureId, List[DocumentType]]
    documents_of_order: DataLoader[OrderId, List[Document]]
    lectures_of_order: DataLoader[OrderId, List[Lecture]]
    examiners_of_order: DataLoader[OrderId, List[Examiner]]
    num_documents_and_pages_of_order: DataLoader[OrderId, Tuple[int, int]]
    lectures_of_deposit: DataLoader[DepositId, List[Lecture]]
    document_of_upload: DataLoader[UploadId, Document]
    document_of_request: DataLoader[RequestId, Document]
    deposit_of_upload: DataLoader[UploadId, Optional[Deposit]]
    reward_available_for_upload: DataLoader[UploadId, bool]


def create_context(user: UserContext) -> GQLContext:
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
    async def load_reward_for_upload(
        keys: List[UploadId]
    ) -> List[bool]:
        with database.connect() as connection:
            result = cfg.rewards.reward_policy.reward_available(
                connection, keys
            )
            assert len(keys) == len(result)
            return result

    async def load_rewards_of_lecture(
        keys: List[LectureId]
    ) -> List[List[DocumentType]]:
        with database.connect() as connection:
            result = cfg.rewards.reward_policy.rewards_for_lectures(
                connection, keys
            )
            assert len(keys) == len(result)
            return result

    faculty_of_document = DataLoader(load_fn=load_faculty_of_document)
    reward_available_for_upload = DataLoader(load_fn=load_reward_for_upload)
    rewards_of_lecture = DataLoader(load_fn=load_rewards_of_lecture)

    return GQLContext(
        user,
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
        reward_available_for_upload,
    )


class GraphQLWithContext(GraphQL):
    """
    Respresents a GQL application. Modifies the :code:`GraphQL` base class to
    initialize our custom context for requests.
    """

    async def get_context(
        self,
        request: Union[Request, WebSocket],
        response: Optional[Response] = None,
    ) -> GQLContext:
        # initialize user context with default permissions (from config)
        user_context = UserContext(permissions=cfg.auth.default_permissions)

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

                    # Insert permissions from JWT payload into context.
                    user_context.permissions.update(
                        [Permission[p] for p in claims["permissions"]]
                    )
                    user_context.username = claims["username"]
                    user_context.display_name = claims["displayName"]
                except PyJWTError:
                    # Cannot decode JWT or it is expired, ignore it.
                    pass

        return create_context(user_context)
