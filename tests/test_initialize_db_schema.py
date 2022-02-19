import strawberry

from squeak_api import database
from squeak_api.database import InitializeDBSchema

from .test_db import setup_db


@setup_db(dbname="test_initialize_db_schema", initialize_schema=False)
def test_db_definitions_usable_before_connection():
    query = ("{ testQuery }")

    @strawberry.type
    class Query:
        @strawberry.field
        def test_query(self) -> str:
            return str(database.documents.c.document_id)

    schema = strawberry.Schema(query=Query, extensions=[InitializeDBSchema])
    assert schema.execute_sync(query).data["testQuery"] is not None
