import logging

from prometheus_client import make_asgi_app
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.middleware.cors import CORSMiddleware
from squeak_api.files import ORIGINAL, PREVIEW, PROCESSED
from squeak_api.prometheus.http import PrometheusHTTPMiddleware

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
application.mount("/metrics", make_asgi_app())
application.add_middleware(PrometheusHTTPMiddleware)

# application.add_event_handler(
#     "startup", lambda: logging.info("Startup complete")
# )
# application.add_event_handler(
#     "shutdown", lambda: logging.info("Shutdown complete")
# )
