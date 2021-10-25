from typing import Optional, Union

from starlette.requests import Request
from starlette.responses import Response
from starlette.websockets import WebSocket
from strawberry.asgi import GraphQL

from . import initialize
from .context import GQLContext, create_context
from .schema import schema


class GraphQLWithContext(GraphQL):
    async def get_context(
        self,
        request: Union[Request, WebSocket],
        response: Optional[Response] = None,
    ) -> GQLContext:
        return create_context()


initialize()
application = GraphQLWithContext(
    schema,
    # Strawberrys GraphiQL is implemented through an html file
    # that loads external resources
    graphiql=False,
)
