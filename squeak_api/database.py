"""
This module defines the database schema that is expected by the application
and provides utility functions related to the database.
"""
import urllib.parse

import psycopg2  # type: ignore[import]
import sqlalchemy
import sqlalchemy.dialects.postgresql
from sqlalchemy.engine.base import Connection, Engine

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
