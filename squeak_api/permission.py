from enum import Enum

import strawberry
from strawberry.schema_directive import Location


# note: @gql_enum can not be used here because of cyclic import issues
@strawberry.enum(description="Set of available permissions for users.")
class Permission(Enum):
    ACCESS_INTERNAL_DOCUMENT_DATA = "ACCESS_INTERNAL_DOCUMENT_DATA"
    QUERY_DOCUMENTS_BY_ID = "QUERY_DOCUMENTS_BY_ID"
    QUERY_DOCUMENTS = "QUERY_DOCUMENTS"
    QUERY_NON_PUBLIC_DOCUMENTS = "QUERY_NON_PUBLIC_DOCUMENTS"
    QUERY_ORDERS = "QUERY_ORDERS"
    QUERY_ORDERS_BY_ID = "QUERY_ORDERS_BY_ID"
    CREATE_ORDERS = "CREATE_ORDERS"
    UPDATE_ORDERS = "UPDATE_ORDERS"
    QUERY_DEPOSITS = "QUERY_DEPOSITS"
    QUERY_DEPOSITS_BY_ID = "QUERY_DEPOSITS_BY_ID"
    CREATE_DEPOSITS = "CREATE_DEPOSITS"
    RETURN_DEPOSITS = "RETURN_DEPOSITS"
    UPDATE_DEPOSITS = "UPDATE_DEPOSITS"
    PAYOUT_REWARDS = "PAYOUT_REWARDS"
    QUERY_UPLOADS = "QUERY_UPLOADS"
    QUERY_UPLOADS_BY_ID = "QUERY_UPLOADS_BY_ID"
    QUERY_PRICE = "QUERY_PRICE"
    CREATE_UNVALIDATED_DATA = "CREATE_UNVALIDATED_DATA"
    CREATE_DATA = "CREATE_DATA"
    UPDATE_DATA = "UPDATE_DATA"
    VALIDATE_DATA = "VALIDATE_DATA"
    DELETE_DATA = "DELETE_DATA"
    CREATE_EXAM_REQUESTS = "CREATE_EXAM_REQUESTS"
    UPDATE_EXAM_REQUESTS = "UPDATE_EXAM_REQUESTS"
    CREATE_UPLOADS = "CREATE_UPLOADS"
    UPDATE_UPLOADS = "UPDATE_UPLOADS"
    VALIDATE_UPLOADS = "VALIDATE_UPLOADS"
    DELETE_UPLOADS = "DELETE_UPLOADS"
    QUERY_REQUESTS = "QUERY_REQUESTS"
    QUERY_REQUESTS_BY_ID = "QUERY_REQUESTS_BY_ID"
    RECORD_TRANSACTIONS = "RECORD_TRANSACTIONS"
    UNDO_TRANSACTIONS = "UNDO_TRANSACTIONS"
    PRINT_DOCUMENTS = "PRINT_DOCUMENTS"

    def __str__(self) -> str:
        return self.value


@strawberry.schema_directive(locations=[Location.FIELD_DEFINITION])
class Access:
    """Directive that represents the required permission for a field."""

    permission: Permission

    def __init__(self, permission: Permission) -> None:
        self.permission = permission
