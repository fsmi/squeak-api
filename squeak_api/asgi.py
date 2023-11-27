import logging

from starlette.applications import Starlette
from starlette.routing import Route

from squeak_api.files import ORIGINAL, PREVIEW, PROCESSED

from . import cfg, initialize
from .context import GraphQLWithContext
from .schema import schema
from .xsendfile import xsendfile_route

initialize()
gql = GraphQLWithContext(
    schema,
    # Strawberrys GraphiQL is implemented through an html file
    # that loads external resources
    graphql_ide=None,
)

# set up GraphQL at / and XSendfile at the configured routes
routes = [Route('/', endpoint=gql)]
if cfg.files.xsendfile:
    routes += [
        xsendfile_route(PROCESSED),
        xsendfile_route(ORIGINAL),
        xsendfile_route(PREVIEW),
    ]
application = Starlette(routes=routes)

application.add_event_handler(
    "startup", lambda: logging.info("Startup complete")
)
application.add_event_handler(
    "shutdown", lambda: logging.info("Shutdown complete")
)
