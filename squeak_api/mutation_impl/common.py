"""Common functionality shared among multiple different mutation endpoints."""

from uuid import UUID

from sqlalchemy import and_, func  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]

from squeak_api.database import Table, documents, update_if_not_empty
from squeak_api.scalars import DocumentId


def delete_by_id(
    connection: Connection,
    id: UUID,
    column_name: str,
    *tables: Table,
) -> None:
    for table in tables:
        connection.execute(table.delete(table.c[column_name] == id))


def set_document_is_public(
    connection: Connection, document_id: DocumentId, public: bool
) -> None:
    if public:
        update_if_not_empty(
            connection, documents,
            and_(
                documents.c.document_id == document_id,
                documents.c.published_on == None,  # noqa: E711
            ),
            values={"published_on": func.now()},
        )
    else:
        update_if_not_empty(
            connection, documents,
            documents.c.document_id == document_id,
            values={"published_on": None},
        )
