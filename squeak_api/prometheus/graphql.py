from prometheus_client import Counter, Histogram
from strawberry.extensions import SchemaExtension

GRAPHQL_OPERATIONS = Counter(
    "graphql_operations_total",
    "Total number of GraphQL operations",
    ["operation_type", "operation_name"],
)

GRAPHQL_OPERATION_DURATION = Histogram(
    "graphql_operation_duration_seconds",
    "GraphQL operation execution duration",
    ["operation_type", "operation_name"],
)

GRAPHQL_ERRORS = Counter(
    "graphql_errors_total",
    "Total number of GraphQL errors",
    ["operation_type", "operation_name"],
)

class PrometheusGraphQLExtension(SchemaExtension):
    def on_execute(self):
        if self.execution_context.graphql_document is None:
            yield
            return

        operation_name = self.execution_context.operation_name or "anonymous"
        operation_type = self.execution_context.operation_type or "unknown"

        GRAPHQL_OPERATIONS.labels(operation_type, operation_name).inc()
        with GRAPHQL_OPERATION_DURATION.labels(operation_type, operation_name).time():
            yield

    def on_operation(self):
        yield

        result = self.execution_context.result
        if not result or not result.errors or self.execution_context.graphql_document is None:
            return

        operation_name = self.execution_context.operation_name or "anonymous"
        operation_type = self.execution_context.operation_type or "unknown"

        GRAPHQL_ERRORS.labels(
            operation_type=operation_type,
            operation_name=operation_name,
        ).inc(len(result.errors))
