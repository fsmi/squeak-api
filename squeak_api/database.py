"""
This module defines the database schema that is expected by the application
and provides utility functions related to the database.
"""
import urllib.parse

import psycopg2  # type: ignore[import]
import sqlalchemy
import sqlalchemy.dialects.postgresql
from sqlalchemy.engine.base import Connection, Engine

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
documents = sqlalchemy.Table(
    "documents",
    _metadata,
    Column(
        "document_id",
        Uuid(as_uuid=True),
        primary_key=True,
    ),
    Column("exam_date", Timestamp, nullable=False),
    Column("semester", String(6), nullable=False),
    Column("public_comment", String, default="", nullable=False),
    Column("internal_comment", String, default="", nullable=False),
    Column("document_type", document_type, nullable=False),
    Column("filename", String, nullable=False),
    Column("num_pages", Integer, nullable=False),
    Column("published_on", Timestamp),
    Column("downloadable", sqlalchemy.Boolean, default=False, nullable=False),
    Column("rating", rating, default="neutral", nullable=False),
    Column("last_updated", Timestamp, default=now(), nullable=False),
    Column("data", sqlalchemy.dialects.postgresql.HSTORE),
)

faculties = sqlalchemy.Table(
    "faculties",
    _metadata,
    Column(
        "faculty_id",
        Uuid(as_uuid=True),
        primary_key=True,
    ),
    Column("name", String, nullable=False),
)

document_lecture = sqlalchemy.Table(
    "document_lecture",
    _metadata,
    Column("document_id", ForeignKey("documents.document_id"), nullable=False),
    Column("lecture_id", ForeignKey("lectures.lecture_id"), nullable=False),
)

lectures = sqlalchemy.Table(
    "lectures",
    _metadata,
    Column(
        "lecture_id",
        Uuid(as_uuid=True),
        primary_key=True,
    ),
    Column("name", String, nullable=False),
    Column("comment", String, default="", nullable=False),
    Column("faculty_id", ForeignKey("faculties.faculty_id"), nullable=False),
)

lecture_alias = sqlalchemy.Table(
    "lecture_alias",
    _metadata,
    Column("lecture_id", ForeignKey("lectures.lecture_id"), nullable=False),
    Column("alias", String, nullable=False),
)

document_examiner = sqlalchemy.Table(
    "document_examiner",
    _metadata,
    Column("document_id", ForeignKey("documents.document_id"), nullable=False),
    Column("examiner_id", ForeignKey("examiners.examiner_id"), nullable=False),
)

examiners = sqlalchemy.Table(
    "examiners",
    _metadata,
    Column(
        "examiner_id",
        Uuid(as_uuid=True),
        primary_key=True,
    ),
    Column("name", String),
)

_engine: Engine


def initialize(dsn: str) -> None:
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


def connect() -> Connection:
    global _engine
    return _engine.connect()


def close() -> None:
    global _engine
    _engine.dispose()
