"""
GraphQL API implementation for Squeak.

We use Strawberry_ as library, which supports static typing.
The GraphQL definitions are generated from the corresponding Python classes
via decorators. The entrypoints for the API are the Query and Mutation classes.

.. _Strawberry: https://strawberry.rocks/
"""
import decimal

from . import database
from .config import Config
from .document import (Document, Examiner, Faculty, Lecture, OralExam,
                       OralExamCursor, OralExamState, OralExamType, Rating,
                       SolutionType, WrittenExam, WrittenExamCursor,
                       WrittenExamState, WrittenExamType)
from .order import (Deposit, DepositCursor, Order, OrderCursor, OrderState,
                    Upload, UploadCursor)
# The "Type"-suffix of the scalars is only due to a limitation of strawberry,
# so we remove it here
from .scalars import CursorKind
from .scalars import CursorType as Cursor
from .scalars import DepositIdType as DepositId
from .scalars import DocumentIdType as DocumentId
from .scalars import ExaminerIdType as ExaminerId
from .scalars import FacultyIdType as FacultyId
from .scalars import LectureIdType as LectureId
from .scalars import MoneyType as Money
from .scalars import OrderIdType as OrderId
from .scalars import SemesterKind
from .scalars import SemesterType as Semester
from .scalars import UploadIdType as UploadId
from .scalars import UrlType as Url

__version__ = "0.0"

# Reexports
__all__ = [
    "CursorKind", "Cursor", "DocumentId", "ExaminerId", "FacultyId",
    "LectureId", "Money", "OrderId", "SemesterKind", "Semester", "Url",
    "DepositId", "UploadId",
    "Document", "Examiner", "Faculty", "Lecture", "OralExam",
    "OralExamCursor", "OralExamState", "OralExamType",
    "Rating", "SolutionType", "WrittenExam", "WrittenExamCursor",
    "WrittenExamState", "WrittenExamType",
    "Deposit", "DepositCursor", "Order", "OrderCursor", "OrderState",
    "Upload", "UploadCursor"
]

__all__ += [
    "cfg"
]

#: Global :class:`.Config` instance holding the application config.
#:
#: Will be initialized on application startup by :func:`squeak_api.initialize`
cfg = Config()


def initialize() -> None:
    # Enable most decimal traps
    #
    # Causes exceptions to be raised under certain conditions.
    # See https://docs.python.org/3/library/decimal.html#signals
    decimal_context = decimal.getcontext()
    decimal_context.traps = decimal.BasicContext.traps.copy()
    decimal_context.traps[decimal.Inexact] = True

    cfg.initialize(__name__, "config.cfg")
    database.initialize_connection(cfg.database.dsn)
