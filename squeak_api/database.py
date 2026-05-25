"""
This module defines the database schema that is expected by the application
and provides utility functions related to the database.
"""
import logging
from urllib.parse import quote, urlencode
from typing import Any, Dict, Iterator, List, Optional

import psycopg2
import sqlalchemy
from sqlalchemy.engine.base import Connection, Engine
from strawberry.extensions import SchemaExtension

from . import models

from typing import Optional

# Add aliases for backwards-compatibility reason in the code
# as codegen was added only later on
_metadata = models.Base.metadata
Table = sqlalchemy.Table

order_state = models.OrderState
document_type = models.DocumentType
rating = models.Rating

_documents = models.Documents.__table__ 
faculties = models.Faculties.__table__
lectures = models.Lectures.__table__
examiners = models.Examiners.__table__
orders = models.Orders.__table__
all_deposits = models.Deposits.__table__
uploads = models.Uploads.__table__
exam_requests = models.ExamRequests.__table__

deposit_lecture = models.t_deposit_lecture
document_lecture = models.t_document_lecture
lecture_alias = models.LectureAlias.__table__
document_examiner = models.t_document_examiner
order_document = models.t_order_document

_transactions = models.Transactions.__table__ 
billing_points = models.BillingPoints.__table__
printers = models.Printers.__table__
accounting_positions = models.AccountingPositions.__table__
printer_accounting_position = models.t_printer_accounting_position
payment_methods = models.PaymentMethods.__table__
accounting_position_payment_method = models.t_accounting_position_payment_method

users = models.Users.__table__

uploads_unified = models.t_uploads_unified
order_lecture = models.t_order_lecture
order_examiner = models.t_order_examiner
upload_lecture = models.t_upload_lecture

deposits = models.t_active_deposits
documents = models.t_documents_unified
transactions = models.t_transactions_net_val

_engine: Optional[Engine] = None
_schema_initialized = True

def create_connection_string(socket_dsn: Optional[str] = None, tcp_dsn: Optional[str] = None) -> str:
    if socket_dsn is not None:
        arguments = urlencode(
            psycopg2.extensions.parse_dsn(socket_dsn), doseq=True
        )
        return f"postgresql:///?{arguments}"
    else:
        dsn = psycopg2.extensions.parse_dsn(tcp_dsn)
        auth = ""
        if dsn['user']:
            auth = quote(dsn['user'])
            if dsn['password']:
                auth += f":{quote(dsn['password'])}"
            auth += "@"

        hostpart = dsn['host'] or ""
        if dsn['port']:
            hostpart += f":{dsn['port']}"

        path = f"/{quote(dsn['dbname'])}" if dsn['dbname'] else ""
        query = f"?{urlencode(dsn['params'])}" if "params" in dsn else ""
        return f"postgresql://{auth}{hostpart}{path}{query}"


def initialize_connection(socket_dsn: Optional[str] = None, tcp_dsn: Optional[str] = None, connection_string: Optional[str] = None) -> None:
    """
    Initializes the database connection.

    :param dsn: postgresql connection string for the database
    """
    global _engine
    print(f"Given: {socket_dsn}, {tcp_dsn}, {connection_string}")
    if connection_string is None:
        connection_string = create_connection_string(socket_dsn,tcp_dsn)
    print(f"using {connection_string}")
    _engine = sqlalchemy.create_engine(connection_string)
    print(f"Actual: {_engine}")
    


def initialize_schema() -> None:
    """
    Noop for backwards compatibility
    """
    logging.info("Database schema initialized (statically from models.py)")


def _initialize_schema_lazy() -> None:
    logging.info("Database schema lazily initialized (statically from models.py)")
    pass


def connect() -> Connection:
    print(f"Using database connection {_engine}")
    assert _engine is not None
    return _engine.connect()


def close() -> None:
    global _engine
    if _engine is not None:  # pragma: no cover
        _engine.dispose()
        _engine = None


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