"""
GraphQL API implementation for Squeak.

We use Strawberry_ as library, which supports static typing.
The GraphQL definitions are generated from the corresponding Python classes
via decorators. The entrypoints for the API are the Query and Mutation classes.

.. _Strawberry: https://strawberry.rocks/
"""
import decimal
import logging

from . import database
from .config import Config
from .document import (Document, Examiner, Faculty, Lecture, OralExam,
                       OralExamType, Rating, SolutionType, WrittenExam,
                       WrittenExamType)
from .order import (Deposit, DepositCursor, DocumentUpload, Order, OrderCursor,
                    OrderState, RequestState, UploadCursor, UploadState)
from .scalars import (Cursor, CursorKind, DepositId, DocumentId, ExaminerId,
                      FacultyId, Language, LectureId, Money, OrderId,
                      RequestId, Semester, SemesterKind, UploadId, Url)

__version__ = "0.0"

# Reexports
__all__ = [
    "CursorKind", "Cursor", "DocumentId", "ExaminerId", "FacultyId",
    "LectureId", "Money", "Language", "OrderId", "SemesterKind", "Semester",
    "Url", "DepositId", "UploadId", "RequestId",
    "Document", "Examiner", "Faculty", "Lecture", "OralExam",
    "UploadState", "OralExamType",
    "Rating", "SolutionType", "WrittenExam",
    "RequestState", "WrittenExamType",
    "Deposit", "DepositCursor", "Order", "OrderCursor", "OrderState",
    "DocumentUpload", "UploadCursor"
]

__all__ += [
    "cfg"
]

#: Global :class:`.Config` instance holding the application config.
#:
#: Will be initialized on application startup by :func:`squeak_api.initialize`
cfg = Config()


def initialize_decimal_context() -> None:
    # Enable most decimal traps
    #
    # Causes exceptions to be raised under certain conditions.
    # See https://docs.python.org/3/library/decimal.html#signals
    decimal_context = decimal.getcontext()
    decimal_context.traps = decimal.BasicContext.traps.copy()
    decimal_context.traps[decimal.Inexact] = True


def initialize(config: str = "config.cfg") -> None:
    initialize_decimal_context()
    cfg.initialize(__name__, config)
    logging.info(f"Initializing database connection [{cfg.database.url}]")
    database.initialize_connection(cfg.database.url)


def integrity_check() -> None:
    from .cli import check_impl

    try:
        database._initialize_schema_lazy()
    except Exception:
        logging.warning(
            "Skipping integrity check since database is not available"
        )
        return
    all_good = check_impl(False, False, logging.getLogger())
    if all_good:
        logging.info("Integrity check successful, no issue found")
