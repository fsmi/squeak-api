
from time import perf_counter

from prometheus_client import Counter, Histogram
from starlette.middleware.base import BaseHTTPMiddleware

HTTP_REQUESTS = Counter(
    "graphql_http_requests_total",
    "Total HTTP requests",
    ["method", "status"],
)

HTTP_REQUEST_DURATION = Histogram(
    "graphql_http_request_duration_seconds",
    "HTTP request duration",
    ["method"],
)

class PrometheusHTTPMiddleware(BaseHTTPMiddleware):

    async def dispatch(self, request, call_next):

        start = perf_counter()
        status = "500"

        try:
            response = await call_next(request)
            status = str(response.status_code)
            return response
        
        finally:
            HTTP_REQUESTS.labels(
                method=request.method,
                status=status,
            ).inc()

            HTTP_REQUEST_DURATION.labels(
                method=request.method,
            ).observe(perf_counter() - start)
