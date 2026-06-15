import logging

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.middleware.cors import CORSMiddleware
from squeak_api.files import ORIGINAL, PREVIEW, PROCESSED

from . import cfg, initialize, integrity_check
from .context import GraphQLWithContext
from .schema import schema
from .xsendfile import xsendfile_route

initialize()
if cfg.general.integrity_check:
    logging.info(
        'Running integrity check for database and files '
        '(disable via "integrity-check-at-startup" config option)'
    )
    integrity_check()
else:
    logging.info(
        'Skipping integrity check '
        '(enable via "integrity-check-at-startup" config option)'
    )

gql = GraphQLWithContext(schema)

# set up GraphQL at / and XSendfile at the configured routes
routes = [Route('/', endpoint=gql)]
if cfg.files.xsendfile:
    routes += [
        xsendfile_route(PROCESSED),
        xsendfile_route(ORIGINAL),
        xsendfile_route(PREVIEW),
    ]
application = Starlette(routes=routes)
application.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# application.add_event_handler(
#     "startup", lambda: logging.info("Startup complete")
# )
# application.add_event_handler(
#     "shutdown", lambda: logging.info("Shutdown complete")
# )
