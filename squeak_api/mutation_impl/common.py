"""Common functionality shared among multiple different mutation endpoints."""

from uuid import UUID

from sqlalchemy.engine.base import Connection  # type: ignore[import]

from squeak_api.database import Table


def delete_by_id(
    connection: Connection,
    id: UUID,
    column_name: str,
    *tables: Table,
) -> None:
    for table in tables:
        connection.execute(table.delete(table.c[column_name] == id))
