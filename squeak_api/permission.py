
from enum import Enum

import strawberry
from strawberry.schema_directive import Location


class Permission(Enum):
    ACCESS_INTERNAL_DOCUMENT_DATA = "access-internal-document-data"
    QUERY_DOCUMENTS_BY_ID = "query-documents-by-id"
    QUERY_DOCUMENTS = "query-documents"
    QUERY_NON_PUBLIC_DOCUMENTS = "query-non-public-documents"
    QUERY_ORDERS = "query-orders"
    QUERY_ORDERS_BY_ID = "query-orders-by-id"
    CREATE_ORDERS = "create-orders"
    UPDATE_ORDERS = "update-orders"
    QUERY_DEPOSITS = "query-deposits"
    QUERY_DEPOSITS_BY_ID = "query-deposits-by-id"
    CREATE_DEPOSITS = "create-deposits"
    RETURN_DEPOSITS = "return-deposits"
    UPDATE_DEPOSITS = "update-deposits"
    QUERY_UPLOADS = "query-uploads"
    QUERY_UPLOADS_BY_ID = "query-uploads-by-id"
    QUERY_PRICE = "query-price"
    CREATE_UNVALIDATED_DATA = "create-unvalidated-data"
    CREATE_DATA = "create-data"
    UPDATE_DATA = "update-data"
    VALIDATE_DATA = "validate-data"
    CREATE_UPLOADS = "create-uploads"
    UPDATE_UPLOADS = "update-uploads"
    QUERY_REQUESTS = "query-requests"
    QUERY_REQUESTS_BY_ID = "query-requests-by-id"
    RECORD_TRANSACTIONS = "record-transaction"
    UNDO_TRANSACTIONS = "undo-transactions"

    def __str__(self) -> str:
        return self.value


# Note: At the moment, the definition of the directive is not printed in
# the schema. See https://github.com/strawberry-graphql/strawberry/issues/1374
@strawberry.schema_directive(
    locations=[Location.FIELD_DEFINITION], name="access"
)
class Access:
    """Directive that represents the required permission for a field."""

    permission: str

    def __init__(self, permission: Permission) -> None:
        self.permission = str(permission)
