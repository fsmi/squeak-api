"""
This module defines the database schema that is expected by the application
and provides utility functions related to the database.
"""
import urllib.parse

import psycopg2  # type: ignore[import]
import sqlalchemy  # type: ignore[import]
import sqlalchemy.dialects.postgresql  # type: ignore[import]
from sqlalchemy.engine.base import Connection, Engine  # type: ignore[import]

_metadata = sqlalchemy.MetaData()

Enum = sqlalchemy.dialects.postgresql.ENUM
Table = sqlalchemy.Table
Column = sqlalchemy.Column
Integer = sqlalchemy.Integer
String = sqlalchemy.String
Uuid = sqlalchemy.dialects.postgresql.UUID
Timestamp = sqlalchemy.types.TIMESTAMP
now = sqlalchemy.func.now
ForeignKey = sqlalchemy.ForeignKey

order_state = Enum(
    "pending", "paid", "printed", metadata=_metadata, name="order_state"
)
document_type = Enum(
    "written",
    "written_test",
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
documents = Table("documents", _metadata)
faculties = Table("faculties", _metadata)
lectures = Table("lectures", _metadata)
examiners = Table("examiners", _metadata)
orders = Table("orders", _metadata)
deposits = Table("deposits", _metadata)
uploads = Table("uploads", _metadata)

# relation tables
deposit_lecture = Table("deposit_lecture", _metadata)
document_lecture = Table("document_lecture", _metadata)
lecture_alias = Table("lecture_alias", _metadata)
document_examiner = Table("document_examiner", _metadata)
order_document = Table("order_document", _metadata)

_engine: Engine


def initialize(dsn: str) -> None:
    """
    Initializes the database connection and loads the schema from the database.

    :param dsn: postgresql connection string for the database
    """

    initialize_connection(dsn)
    initialize_schema()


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

    all = [
        # basic tables
        "documents", "faculties", "lectures", "examiners", "orders",
        "deposits", "uploads",
        # relation tables
        "deposit_lecture", "document_lecture", "lecture_alias",
        "document_examiner", "order_document",
    ]

    for table_name in all:
        # this statement initializes the schema of the table/view
        # with the specified name by using database reflection
        table = Table(
            table_name, _metadata, autoload_with=_engine, extend_existing=True
        )

        # this is a workaround to set as_uuid=True for all UUID columns
        for column in table.c:
            if isinstance(column.type, Uuid):
                table.append_column(
                    Column(
                        column.name,
                        Uuid(as_uuid=True),
                        primary_key=column.primary_key,
                    ),
                    replace_existing=True,
                )


def connect() -> Connection:
    global _engine
    return _engine.connect()


def close() -> None:
    global _engine
    _engine.dispose()
