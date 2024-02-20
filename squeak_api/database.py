"""
This module defines the database schema that is expected by the application
and provides utility functions related to the database.
"""
import logging
import urllib.parse
from typing import Any, Dict, Iterator, List, Optional

import psycopg2  # type: ignore[import]
import sqlalchemy  # type: ignore[import]
import sqlalchemy.dialects.postgresql  # type: ignore[import]
from sqlalchemy.engine.base import Connection, Engine  # type: ignore[import]
from sqlalchemy.sql.functions import func  # type: ignore[import]
from strawberry.extensions import SchemaExtension

_metadata = sqlalchemy.MetaData()

Enum = sqlalchemy.dialects.postgresql.ENUM
Table = sqlalchemy.Table
Uuid = sqlalchemy.dialects.postgresql.UUID

order_state = Enum(
    "pending", "paid", "printed", metadata=_metadata, name="order_state"
)
document_type = Enum(
    "written",
    "written_mock",
    "oral",
    "oral_reexam",
    metadata=_metadata,
    name="document_type",
)
rating = Enum(
    "neutral",
    "excellent",
    "needs_improvement",
    metadata=_metadata,
    name="rating",
)

# basic tables
_documents = Table("documents", _metadata)  # not used
faculties = Table("faculties", _metadata)
lectures = Table("lectures", _metadata)
examiners = Table("examiners", _metadata)
orders = Table("orders", _metadata)
# rename table: we usually don't want deleted deposits
all_deposits = Table("deposits", _metadata)
uploads = Table("uploads", _metadata)
exam_requests = Table("exam_requests", _metadata)

# relation tables
deposit_lecture = Table("deposit_lecture", _metadata)
document_lecture = Table("document_lecture", _metadata)
lecture_alias = Table("lecture_alias", _metadata)
document_examiner = Table("document_examiner", _metadata)
order_document = Table("order_document", _metadata)

# accounting and printing
_transactions = Table("transactions", _metadata)  # not used
billing_points = Table("billing_points", _metadata)
printers = Table("printers", _metadata)
accounting_positions = Table("accounting_positions", _metadata)
printer_accounting_position = Table("printer_accounting_position", _metadata)
payment_methods = Table("payment_methods", _metadata)
accounting_position_payment_method = Table(
    "accounting_position_payment_method", _metadata)


# other tables
users = Table("users", _metadata)

# views
uploads_unified = Table("uploads_unified", _metadata)
order_lecture = Table("order_lecture", _metadata)
order_examiner = Table("order_examiner", _metadata)
upload_lecture = Table("upload_lecture", _metadata)

# Rename view: we usually don't want deleted deposits.
# Note that the view is updatable, thus we only need the original table
# when accessing deleted entries
deposits = Table("active_deposits", _metadata)

# this is actually a view that adds the `file_exists` and `public` columns
documents = Table("documents_unified", _metadata)

# view that adds the net value of a transaction
transactions = Table("transactions_net_val", _metadata)

_engine: Optional[Engine] = None
_schema_initialized = False


def initialize_connection(dsn: str) -> None:
    """
    Initializes the database connection.

    :param dsn: postgresql connection string for the database
    """

    global _engine
    arguments = urllib.parse.urlencode(
        psycopg2.extensions.parse_dsn(dsn), doseq=True
    )
    connection_string = f"postgresql:///?{arguments}"
    _engine = sqlalchemy.create_engine(connection_string, future=True)


def initialize_schema() -> None:
    """
    Initializes the database schema.
    Note: The connection needs to be already established.
    """

    for table_name in _metadata.tables.keys():
        # this statement initializes the schema of the table/view
        # with the specified name by using database reflection
        table = Table(
            table_name, _metadata, autoload_with=_engine, extend_existing=True
        )

        # this is a workaround to set as_uuid=True for all UUID columns
        #
        # Note: Probably, this will be resolved in sqlalchemy 2.0:
        # https://github.com/sqlalchemy/sqlalchemy/issues/7225
        for column in table.c:
            if isinstance(column.type, Uuid):
                default = None
                if column.primary_key:
                    default = func.gen_random_uuid()
                table.append_column(
                    sqlalchemy.Column(
                        column.name,
                        Uuid(as_uuid=True),
                        primary_key=column.primary_key,
                        default=default
                    ),
                    replace_existing=True,
                )
    logging.info("Database schema initialized")


def _initialize_schema_lazy() -> None:
    global _schema_initialized
    if not _schema_initialized:
        initialize_schema()
        _schema_initialized = True


def connect() -> Connection:
    assert _engine is not None
    return _engine.connect()


def close() -> None:
    if _engine is not None:  # pragma: no cover
        _engine.dispose()


def insert_if_not_empty(
    conn: Connection, table: Any, values: List[Dict[str, Any]]
) -> None:
    """
    Executes an insert statement if the list of values is not empty.
    This is needed to work around sqlalchemy's awkward behavior for empty
    lists (which consists of inserting a single row with default values).
    """

    if len(values) > 0:
        conn.execute(table.insert().values(values))


def update_if_not_empty(
    conn: Connection, table: Any, clause: Any, values: Dict[str, Any]
) -> None:
    """
    Executes an update statement if at least one column is updated.
    """

    if len(values) > 0:
        conn.execute(table.update().where(clause).values(**values))


class InitializeDBSchema(SchemaExtension):
    """Ensures that the DB schema is available when a request is handled."""

    def on_operation(self) -> Iterator[None]:
        _initialize_schema_lazy()
        yield
