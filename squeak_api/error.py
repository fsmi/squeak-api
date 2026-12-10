"""
Responsible for representing GQL error types, as returned e.g. by mutations.
Contains definitions of all our client-facing errors, which are based on
error codes. Errors that contain additional information are defined as a more
specific GQL type with additional fields.
"""

from __future__ import annotations

import logging
from enum import Enum
from inspect import iscoroutinefunction
from typing import (Any, Callable, Dict, List, Optional, Tuple, Type, TypeVar,
                    overload)
from uuid import UUID

import sqlalchemy  # type: ignore[import]
from graphql import GraphQLError

from .error_mapper import DatabaseErrorMapper
from .scalars import Money, PrintJobId
from .utils.gql_annotations import gql_enum, gql_field, gql_interface, gql_type

from typing import TYPE_CHECKING, Annotated
import strawberry
if TYPE_CHECKING:
    # prevent circular import issues as we need those imports only for type checking
    # use strawberry lazy type imports using annotated to resolve those types later on.
    from squeak_api.accounting import Transaction, PaymentMethodId, PreparedUndoTransaction


class ErrorInfo:
    def __init__(self, msg: str, e_type: type, client_notes: str):
        self.msg = msg
        self.type = e_type
        self.client_notes = client_notes


#: Defines available errors by error code, message and error type.
#: This is used to ensure that no error code is used twice and
#: that always the same error type is used for a specific error code.
errors: Dict[str, ErrorInfo] = {}


@gql_interface
class Error:
    """
    Common interface for all error types in the GQL API. Usually, mutations
    return an union of all possible errors for the endpoint, where each error
    implements this interface. The `errorCode` field is used to specify the
    exact kind of error that occurred. Additionally, a message is provided
    that describes the error. Generally, clients should map the error code to
    a client-defined message they want to display to the user. However,
    the provided message can be used as a fallback in case the client does not
    know the error code.

    Important note for clients:
    This interface allows to add a catch-all when querying the return value of
    a mutation, by adding "... on Error { ... }" to the query. Because the set
    of possible errors might change in the future, it is recommandable to do
    this for all queries (instead of e.g. querying `GeneralError`).
    """

    error_code: str
    msg: str

    def __init__(self, error_code: str):
        assert type(self) is errors[error_code].type
        self.error_code = error_code
        self.msg = errors[error_code].msg


@gql_type
class GeneralError(Error):
    """General error without specific fields."""

    def __init__(self, error_code: str):
        super().__init__(error_code)

@gql_type
class TransactionAbortedError(Error):
    """
        A general error happened after a transaction was already committed, e.g. after printing some documents during the print process,
        causing transactions to be undone immediately, possibly with a different payment method.
    """
    reason: Optional[Error] = gql_field(
        """The underlying error"""
    )
    error_message: Optional[str] = gql_field(
        """The error message if no further reason is specified"""
    )
    aborted_transactions: List[Annotated["Transaction", strawberry.lazy("squeak_api.accounting")]] = gql_field(
        """The already created, but undone transactions"""
    )
    undo_transactions: List[Annotated["PreparedUndoTransaction", strawberry.lazy("squeak_api.accounting")]] = gql_field(
        """The transactions created to undo the previously created ones"""
    )
    payment_method_id: Annotated["PaymentMethodId", strawberry.lazy("squeak_api.accounting")] = gql_field(
        """The payment method used to pay the original transactions."""
    )
    undo_payment_method_id: Annotated["PaymentMethodId", strawberry.lazy("squeak_api.accounting")] = gql_field(
        """The payment method used to undo the transactions. May differ from the original one and the user should be made aware of this."""
    )
    print_job_id: PrintJobId = gql_field("The associated print job id usable to revert the invoice instead of undoing it.")

    def __init__(
        self,
        print_job_id: PrintJobId,
        aborted_transactions: List[Transaction],
        undo_transactions: List[Transaction],
        payment_method_id: PaymentMethodId,
        undo_payment_method_id: PaymentMethodId,
        reason: Optional[Error] = None,
        error_message: Optional[str] = None
    ):
        super().__init__("CRITICAL_PRINTING_ERROR")
        self.print_job_id = print_job_id
        self.reason = reason
        self.error_message = error_message
        self.aborted_transactions = aborted_transactions
        self.undo_transactions = undo_transactions
        self.payment_method_id = payment_method_id
        self.undo_payment_method_id = undo_payment_method_id

    def __reduce__(self):
        return (self.__class__, (
                self.print_job_id,
                self.print_job_id,
                self.aborted_transactions,
                self.undo_transactions,
                self.payment_method_id,
                self.undo_payment_method_id,
                self.reason,
                self.error_message,
            ))

@gql_type
class InvalidIdError(Error):
    """This error occurs if a provided UUID is not known to the server."""

    data_kind: DataKind = gql_field(
        """
        Describes the kind of data referenced by the invalid UUID
        (e.g. a document).
        """
    )

    invalid_id: UUID = gql_field("""The offending UUID.""")

    def __init__(self, data_kind: DataKind, invalid_id: UUID):
        super().__init__("INVALID_ID")
        self.data_kind = data_kind
        self.invalid_id = invalid_id


@gql_type
class StringTooLargeError(Error):
    """
    This error occurs if a provided (list of) string(s) is longer than allowed.
    """

    maximum_num_chars: int = gql_field(
        """Maximum allowed number of chars for this input."""
    )

    def __init__(self, maximum_num_chars: int):
        super().__init__("STRING_TOO_LARGE")
        self.maximum_num_chars = maximum_num_chars


@gql_type
class FileTooLargeError(Error):
    """
    The uploaded file is too large and thus rejected by the server.
    """

    maximum_file_size: int = gql_field(
        """Maximum allowed file size in kilobytes."""
    )

    def __init__(self, maximum_file_size_in_kb: int):
        super().__init__("FILE_TOO_LARGE")
        self.maximum_file_size = maximum_file_size_in_kb


@gql_type
class PriceError(Error):
    """Returned by print endpoints if the provided price is wrong."""

    correct_price: Money

    def __init__(self, correct_price: Money):
        super().__init__("INCORRECT_PRICE")
        self.correct_price = correct_price

@gql_type
class PaymentMethodNegativePriceError(Error):
    """Returned by print endpoints if the used payment method cannot handle negative prices and the price is negative."""

    def __init__(self):
        super().__init__("PAYMENT_METHOD_NEGATIVE_PRICE")

@gql_type
class CashRegisterError(Error):
    """Error that indicates a problem signaled by cash register."""

    enduser_message: str = gql_field(
        """Message that should be displayed to the end user."""
    )

    def __init__(self, enduser_message: str):
        super().__init__("CASH_REGISTER_FAIL")
        self.enduser_message = enduser_message


@gql_type
class MetadataError(Error):
    """Error that indicates invalid metadata input."""

    key: str = gql_field(
        """The erroneous key."""
    )
    expected_type: Optional[str] = gql_field(
        """Only present if it makes sense for the specific error."""
    )

    def __init__(
        self,
        error_code: str,
        key: str,
        expected_type: Optional[str] = None
    ):
        super().__init__(error_code)
        self.key = key
        self.expected_type = expected_type

@gql_type
class RevertInvoicePrintJobError(Error):
    print_job_id: UUID = gql_field("""The id of the print job.""")

    def __init__(self, print_job_id: UUID):
        super().__init__("REVERT_INVOICE_PREFERRED")
        self.print_job_id = print_job_id

@gql_enum
class DataKind(Enum):
    """Different kinds of data that can be referenced in the API."""

    DOCUMENT = "DOCUMENT"
    FACULTY = "FACULTY"
    LECTURE = "LECTURE"
    EXAMINER = "EXAMINER"
    ORDER = "ORDER"
    UPLOAD = "UPLOAD"
    EXAM_REQUEST = "EXAM_REQUEST"
    DEPOSIT = "DEPOSIT"
    PRINTER = "PRINTER"
    ACCOUNTING_POSITION = "ACCOUNTING_POSITION"
    PAYMENT_METHOD = "PAYMENT_METHOD"
    BILLING_POINT = "BILLING_POINT"
    INFORMATION_BANNER = "INFORMATION_BANNER"
    PRINT_JOB = "PRINT_JOB"
    USER = "USER"


class ExplicitError(Exception):
    """
    Error that is not masked and thus displayed to the client.
    This is for direct GraphQL errors (not API-defined error types).
    """

    def __init__(self, msg: str) -> None:
        super().__init__(msg)


class UserError(Exception):
    """
    Wrapper for our GQL error type. This allows to raise an error as an
    exception. If raised within a mutation endpoint, the `UserError` is
    converted to the underlying error and the error is returned to the client.
    """

    error: Error

    def __init__(self, error: Error) -> None:
        super().__init__(error.msg)
        self.error = error

    
    def __reduce__(self):
        return (self.__class__, (self.error,))


class APIPermissionError(GraphQLError):
    """Our permission error type."""
    pass


def define_error(
    error_code: str, error_type: type, msg: str, client_notes: str = ""
) -> None:
    """
    Defines a new error by assigning a type and a message to the specified
    error code. Each error code can be assigned at most once.
    """

    assert error_code not in errors
    errors[error_code] = ErrorInfo(msg, error_type, client_notes)


define_error(
    "CRITICAL_PRINTING_ERROR",
    TransactionAbortedError,
    "Some unrecoverable error occured during printing, causing a best-effort attempt on recovering a valid financial state."
    "Inspect the made transactions for outstanding financial issues such as paying back using another payment method as mentioned."
)
define_error(
    "INVALID_ID",
    InvalidIdError,
    "The object with the specified id does not exist. "
    "Possibly, it was deleted.",
    client_notes="This error most likely indicates (except for bugs in the "
    "client) stale data, i.e. some entity has been deleted since the last "
    "request. The client should thus re-query all data that is currently "
    "displayed."
)
define_error(
    "DUPLICATE_ID",
    GeneralError,
    "A list that is supposed to consist of different ids contains an id "
    "twice (e.g. the lectures of a document or a deposit)."
)
define_error(
    "EMPTY_TAG",
    GeneralError,
    "Empty tag (user identifier): at least one character required",
)
define_error(
    "EMPTY_NAME",
    GeneralError,
    "Name for lecture or examiner may not be empty",
)
define_error(
    "INVALID_MONETARY_VALUE",
    GeneralError,
    "Value is a fraction of a minor currency unit, "
    "but an integer value is required here.",
)
define_error(
    "NO_LECTURE_PROVIDED",
    GeneralError,
    "No lecture provided for the given document or deposit",
)
define_error(
    "NO_EXAMINER_PROVIDED",
    GeneralError,
    "No examiner provided for the given document",
)
define_error(
    "NO_DOCUMENT_PROVIDED",
    GeneralError,
    "No document provided for the given order or print request",
)
define_error(
    "DUPLICATE_NAME",
    GeneralError,
    "Name (or alias) for lecture or examiner already exists",
    client_notes="For examiners, it is sufficient if the combination of "
    "name, prename and institute is unique."
)

define_error(
    "LECTURE_STILL_REFERENCED",
    GeneralError,
    "The lecture is referenced by a document or deposit and thus can not be "
    "deleted.",
)
define_error(
    "EXAMINER_STILL_REFERENCED",
    GeneralError,
    "The examiner is referenced by a document and thus can not be deleted.",
)
define_error(
    "DOCUMENT_STILL_REFERENCED",
    GeneralError,
    "The document is contained in an order and thus is not deleted.",
    client_notes="Set `deleteFromOrders` to true if it should be deleted "
    "anyway."
)

define_error(
    "PDF_PROCESSING",
    GeneralError,
    "Error in PDF processing. Is the file a valid PDF?",
)
define_error(
    "FILE_TOO_LARGE",
    FileTooLargeError,
    "The uploaded file exceeds the maximum allowed file size.",
)
define_error(
    "STRING_TOO_LARGE",
    StringTooLargeError,
    "The input string is longer than allowed.",
)
define_error(
    "FILE_HANDLING",
    GeneralError,
    "Internal error during file handling. For example, "
    "the server might be out of disk space.",
)

define_error(
    "PAYMENT_METHOD_NEGATIVE_PRICE",
    PaymentMethodNegativePriceError,
    "Returned by print endpoints if the used payment method cannot handle negative prices"
    "and the price is negative"
)
define_error(
    "INCORRECT_PRICE",
    PriceError,
    "Returned by print endpoints if the provided price is wrong (including a "
    "donation with negative value). The goal is to avoid that the actually "
    "paid money is different from the price recorded in the database. Also "
    "contains the correct price.",
    client_notes="Use the price() endpoint to query the price beforehand or "
    "use the values provided in the config to calculate it yourself. "
    "For correcting donations (via a donation with negative value) use the "
    "recordDonation endpoint."
)
define_error(
    "PRINTER_UNAVAILABLE",
    GeneralError,
    "The specified printer is not available at the moment (e.g. it might be "
    "turned off)."
)
define_error(
    "ACCOUNTING_POSITION_NOT_AVAILABLE",
    GeneralError,
    "The accounting position is not available for the provided printer "
    "(or either the accounting position or printer does not exist).",
)
define_error(
    "PAYMENT_METHOD_NOT_AVAILABLE",
    GeneralError,
    "The payment method is not available for the accounting position"
    "(or either the accounting position or payment method does not exist).",
)
define_error(
    "FILE_DOES_NOT_EXIST",
    GeneralError,
    "Attempted to print a document that has no file."
)
define_error(
    "INVALID_LANGUAGE",
    GeneralError,
    "The provided document language is not allowed.",
    client_notes="Which languages are allowed can be read from "
    "config -> documents -> allowedLanguages."
)
define_error(
    "INVALID_TYPE_FOR_UPLOAD",
    GeneralError,
    "The provided document type is not allowed for uploads.",
    client_notes="Which document types are possible can be read from "
    "config -> documents -> allowedUploadTypes."
)
define_error(
    "INVALID_TYPE_FOR_EXAM_REQUEST",
    GeneralError,
    "The provided document type is not allowed for exam requests.",
    client_notes="Which document types are possible can be read from "
    "config -> documents -> allowedExamRequestTypes."
)
define_error(
    "EXAMINER_NOT_VALIDATED",
    GeneralError,
    "Tried to make a document public which has an unvalidated examiner.",
)
define_error(
    "LECTURE_NOT_VALIDATED",
    GeneralError,
    "Tried to make a document public which has an unvalidated lecture.",
)
define_error(
    "REVERSED_MERGE_PREFERABLE",
    GeneralError,
    "Tried to merge lectures/examiners, but merging in the reverse direction "
    "seems preferable. Probably because the target is not validated or "
    "because it has less data (e.g. examiner prename).",
    client_notes='Use the "force" option to perform the merge despite this.'
)
define_error(
    "INVALID_DOCUMENT_DATA",
    GeneralError,
    "The data for the document does not match the document type ",
    "(e.g., a solution type is provided for an oral exam)."
)
define_error(
    "DEPOSIT_ALREADY_REFERENCED",
    GeneralError,
    "The deposit that was specified for the upload already belongs to another "
    "upload.",
)
define_error(
    "NO_FILE_AVAILABLE",
    GeneralError,
    "The document can not be published because it does not have an associated "
    "file.",
)
define_error(
    "DOUBLE_UNDO",
    GeneralError,
    "Tried to undo a transaction that already was undone.",
    client_notes="To prevent this, the UI should simply not allow undoing "
    "a transaction twice.",
)
define_error(
    "UNDO_TRANSACTION_FAILED",
    GeneralError,
    "Transaction can't be undone. Either the specified transaction does not "
    "exist or the data for undoing it is no longer available.",
)
define_error(
    "DEPOSIT_RETURN_INVALID",
    GeneralError,
    "Deposit can not be returned: Either no upload is specified, no deposit "
    "is available for the upload or the upload is rejected.",
    client_notes='By using the "force" option, a deposit can be returned '
    'without an upload or with a rejected upload.'
)
define_error(
    "UPLOAD_DEPOSIT_MISMATCH",
    GeneralError,
    "Uploads with a specified deposit may be returned only in combination "
    "with this deposit. Neither the upload nor the deposit can be returned "
    "separately."
)
define_error(
    "UPLOAD_ALREADY_PUBLISHED",
    GeneralError,
    "The upload is already published, thus it can not be updated or deleted "
    "anymore.",
    client_notes="For published documents, updateDocumentData must be used."
)
define_error(
    "REWARD_INVALID",
    GeneralError,
    "Reward payout not possible: Either there is no reward available for the "
    "upload or the upload is rejected.",
    client_notes='The "force" option allows a payout for a rejected upload.'
)
define_error(
    "INTERNAL_AUTHENTICATION",
    GeneralError,
    "Internal error during authentication. The authentication "
    "provider may not be reachable."
)
define_error(
    "INVALID_CREDENTIALS",
    GeneralError,
    "The provided username does not exist or the password is incorrect.",
)
define_error(
    "INVALID_AUTHPROVIDER",
    GeneralError,
    "The provided auth provider id is not known."
)
define_error(
    "AUTHENTICATION_REQUIRED",
    GeneralError,
    "This endpoint is only usable by an authenticated user.",
)
define_error(
    "CASH_REGISTER_UNAVAILABLE",
    GeneralError,
    "Connecting to cash register provider failed.",
)
define_error(
    "PRINT_JOB_FORBIDDEN",
    GeneralError,
    "There is a unresolved, failed print job present. You need to resolve it first before submitting a new one.",
)
define_error(
    "PRINT_JOB_ALREADY_FINISHED",
    GeneralError,
    "The print job is already cancelled, failed or finished.",
)
define_error(
    "PRINT_JOB_NOT_FINISHED",
    GeneralError,
    "The result of the requested print job is not available. Try again later after the job has finished.",
)
define_error(
    "PRINT_JOB_CANCEL_FAILED",
    GeneralError,
    "The requested print job couldn't be cancelled.",
)
define_error(
    "MIXED_ACCOUNTING_POSITIONS_IN_UNDO",
    GeneralError,
    "The given undo statements belong to multiple accounting positions. Handle each separately.",
)
define_error(
    "MIXED_PAYMENT_METHODS_IN_UNDO",
    GeneralError,
    "The given undo statements have multiple payment methods specified. Handle each separately.",
)
define_error(
    "CASH_REGISTER_FAIL",
    CashRegisterError,
    "Cash register error. Check message.",
)
define_error(
    "METADATA_MISSING_KEY",
    MetadataError,
    "The metadata is missing a key that is required for this document type.",
    client_notes="Use the config.documents.metadataDefinition endpoint to get "
    "the metadata parameter definitions."
)
define_error(
    "METADATA_INVALID_KEY",
    MetadataError,
    "The provided metadata key is not valid for this document type.",
    client_notes="Use the config.documents.metadataDefinition endpoint to get "
    "the metadata parameter definitions."
)
define_error(
    "METADATA_TYPE_ERROR",
    MetadataError,
    "The provided metadata value has incorrect type.",
    client_notes="Use the config.documents.metadataDefinition endpoint to get "
    "the metadata parameter definitions."
)
define_error(
    "METADATA_TOO_LARGE",
    MetadataError,
    "The provided metadata value is too large (likely because of an included "
    "string).",
)
define_error(
    "REVERT_INVOICE_PREFERRED",
    RevertInvoicePrintJobError,
    "There is a failed print job containing this transaction which potentially could be reverted."
)

define_error(
    "INVALID_USER_ROLE",
    GeneralError,
    "The queried endpoint is not accessible to the current user."
)

# define error mapping

_mapper = DatabaseErrorMapper()

_mapper.not_null_mapping_by_table(
    "document_lecture", GeneralError("NO_LECTURE_PROVIDED")
)
_mapper.not_null_mapping_by_table(
    "document_examiner", GeneralError("NO_EXAMINER_PROVIDED")
)

_mapper.foreign_key_mapping_by_column_and_id(
    "lecture_id", lambda id: InvalidIdError(DataKind.LECTURE, id)
)
_mapper.foreign_key_mapping_by_column_and_id(
    "examiner_id", lambda id: InvalidIdError(DataKind.EXAMINER, id)
)
_mapper.foreign_key_mapping_by_column_and_id(
    "deposit_id", lambda id: InvalidIdError(DataKind.DEPOSIT, id)
)
_mapper.foreign_key_mapping_by_column_and_id(
    "document_id", lambda id: InvalidIdError(DataKind.DOCUMENT, id)
)
_mapper.foreign_key_mapping_by_column_and_id(
    "order_id", lambda id: InvalidIdError(DataKind.ORDER, id)
)
_mapper.foreign_key_mapping_by_column_and_id(
    "faculty_id", lambda id: InvalidIdError(DataKind.FACULTY, id)
)
_mapper.foreign_key_mapping_by_column_and_id(
    "accounting_position_id",
    lambda id: InvalidIdError(DataKind.ACCOUNTING_POSITION, id),
)
_mapper.foreign_key_mapping_by_column_and_id(
    "payment_method_id",
    lambda id: InvalidIdError(DataKind.PAYMENT_METHOD, id),
)

_mapper.foreign_key_mapping_by_column(
    "uploads_assigned_user", GeneralError("INVALID_CREDENTIALS")
)
_mapper.foreign_key_mapping_by_column(
    "exam_requests_assigned_user", GeneralError("INVALID_CREDENTIALS")
)

_mapper.unique_mapping_by_column("name", GeneralError("DUPLICATE_NAME"))
_mapper.unique_mapping_by_column(
    "name_prename_institute", GeneralError("DUPLICATE_NAME")
)
_mapper.unique_mapping_by_column("alias", GeneralError("DUPLICATE_NAME"))
_mapper.unique_mapping_by_column(
    "deposit_id", GeneralError("DEPOSIT_ALREADY_REFERENCED")
)
_mapper.unique_mapping_by_column("storno_id", GeneralError("DOUBLE_UNDO"))

_mapper.primary_key_mapping_by_table(
    "lecture_alias", GeneralError("DUPLICATE_NAME")
)
_mapper.primary_key_mapping_by_table(
    "document_lecture", GeneralError("DUPLICATE_ID")
)
_mapper.primary_key_mapping_by_table(
    "document_examiner", GeneralError("DUPLICATE_ID")
)
_mapper.primary_key_mapping_by_table(
    "order_document", GeneralError("DUPLICATE_ID")
)
_mapper.primary_key_mapping_by_table(
    "deposit_lecture", GeneralError("DUPLICATE_ID")
)

_mapper.constraint_mapping("non_empty_identifier", GeneralError("EMPTY_TAG"))
_mapper.constraint_mapping("non_empty_name", GeneralError("EMPTY_NAME"))
_mapper.constraint_mapping("non_empty_alias", GeneralError("EMPTY_NAME"))
_mapper.constraint_mapping(
    "public_requires_file", GeneralError("NO_FILE_AVAILABLE")
)
_mapper.constraint_mapping(
    "valid_document", GeneralError("INVALID_DOCUMENT_DATA")
)

# The messages of the custom exceptions in our database include a string
# identifier that can be used to map it to an error
_mapper.exception_mapping(
    "[document_has_examiner]", GeneralError("NO_EXAMINER_PROVIDED")
)
_mapper.exception_mapping(
    "[document_examiner_deleted]", GeneralError("NO_EXAMINER_PROVIDED")
)
_mapper.exception_mapping(
    "[examiner_not_validated]", GeneralError("EXAMINER_NOT_VALIDATED")
)
_mapper.exception_mapping(
    "[document_has_lecture]", GeneralError("NO_LECTURE_PROVIDED")
)
_mapper.exception_mapping(
    "[document_lecture_deleted]", GeneralError("NO_LECTURE_PROVIDED")
)
_mapper.exception_mapping(
    "[lecture_not_validated]", GeneralError("LECTURE_NOT_VALIDATED")
)
_mapper.exception_mapping(
    "[deposit_has_lecture]", GeneralError("NO_LECTURE_PROVIDED")
)
_mapper.exception_mapping(
    "[order_has_document]", GeneralError("NO_DOCUMENT_PROVIDED")
)
_mapper.exception_mapping(
    "[order_document_deleted]", GeneralError("NO_DOCUMENT_PROVIDED")
)
_mapper.exception_mapping(
    "[deposit_lecture_deleted]", GeneralError("NO_LECTURE_PROVIDED")
)
_mapper.exception_mapping(
    "[duplicate_lecture_name]", GeneralError("DUPLICATE_NAME")
)
_mapper.exception_mapping(
    "[upload_deposit_consistency]", GeneralError("UPLOAD_DEPOSIT_MISMATCH")
)

_mapper.string_size_mapping(lambda num: StringTooLargeError(num))


# The `map_error` function allows to specify the expected error types.
# Because the input is itself a type, its static type needs to be a meta-type,
# `Type[E]`. Then, the type variable `E` allows to map the input (meta-)type
# to the concrete output type of the error (see also python docs for `Type`).
# Further, to allow a variadic number of parameters we need to define the
# overloads manually.
E1 = TypeVar("E1", bound=Error)
E2 = TypeVar("E2", bound=Error)
E3 = TypeVar("E3", bound=Error)
E4 = TypeVar("E4", bound=Error)
E5 = TypeVar("E5", bound=Error)
E6 = TypeVar("E6", bound=Error)


@overload
def map_error(
    e: Exception,
    expected_type: Type[E1] | Tuple[Type[E1]],
    tmp_mapping: Dict[Type[Exception], Error] = {},
) -> E1:
    ...


@overload
def map_error(
    e: Exception,
    expected_type: Tuple[Type[E1], Type[E2]],
    tmp_mapping: Dict[Type[Exception], Error] = {},
) -> E1 | E2:
    ...


@overload
def map_error(
    e: Exception,
    expected_type: Tuple[Type[E1], Type[E2], Type[E3]],
    tmp_mapping: Dict[Type[Exception], Error] = {},
) -> E1 | E2 | E3:
    ...


@overload
def map_error(
    e: Exception,
    expected_type: Tuple[Type[E1], Type[E2], Type[E3], Type[E4]],
    tmp_mapping: Dict[Type[Exception], Error] = {},
) -> E1 | E2 | E3 | E4:
    ...


@overload
def map_error(
    e: Exception,
    expected_type: Tuple[Type[E1], Type[E2], Type[E3], Type[E4], Type[E5]],
    tmp_mapping: Dict[Type[Exception], Error] = {},
) -> E1 | E2 | E3 | E4 | E5:
    ...


@overload
def map_error(
    e: Exception,
    expected_type: Tuple[
        Type[E1], Type[E2], Type[E3], Type[E4], Type[E5], Type[E6]
    ],
    tmp_mapping: Dict[Type[Exception], Error] = {},
) -> E1 | E2 | E3 | E4 | E5 | E6:
    ...


def map_error(
    e: Exception,
    expected_type: Type[Error] | Tuple[Type[Error], ...],
    tmp_mapping: Dict[Type[Exception], Error] = {},
) -> Error:
    """
    Tries to map an exception to a specific user-facing error.
    If the mapping fails, raises the exception.

    :param e: the exception that should be mapped
    :param expected_type: possible error types that may be returned
        (if the type does not match, the original exception is raised)
    :param tmp_mapping: overrides the default mapping for every error type
        specified in the dict
    """

    logging.debug("Mapping error:", exc_info=e)
    if type(e) in tmp_mapping:
        error = tmp_mapping[type(e)]
    elif isinstance(e, UserError):
        error = e.error
    elif isinstance(e, OSError):
        raise ExplicitError(
            "Internal error during file handling. Error type: "
            + type(e).__name__
        )
    elif isinstance(e, sqlalchemy.exc.DatabaseError):
        psycopg_error = e.orig
        if type(psycopg_error) in tmp_mapping:
            error = tmp_mapping[type(psycopg_error)]
        else:
            error = _mapper.map_error(psycopg_error)
    else:
        raise e

    if isinstance(error, expected_type):
        return error
    raise e


F = TypeVar("F", bound=Callable[..., Any])
T = TypeVar("T")

@overload
def possible_errors(function: F, *, error_codes: List[str], exclude_error_types: Tuple[T]) -> F:
    ...


@overload
def possible_errors(*, error_codes: List[str], exclude_error_types: Tuple[T]) -> Callable[[F], F]:
    ...


def possible_errors(
    function: Optional[Callable[..., Any]] = None, *, error_codes: List[str], exclude_error_types: Tuple[T] = ()
) -> Any:
    """
    A decorator to annotate the possible errors for the implementation of an
    endpoint. This is runtime-checked to raise an internal error if an
    undocumented error occurs (instead of returning the error to the client).

    In combination with the "impl"-argument of "gql_mutation", this also adds
    the according errors to the documentation of the endpoint.

    Note: Can not be used at the endpoint itself due to interactions with
    strawberry.
    """
    for e in error_codes:
        if e not in errors:
            raise ValueError(f"Error code does not exist: {e}")

    def check_for_error(result: Any) -> Any:
        if (
            isinstance(result, Error)
            and not isinstance(result, exclude_error_types)
            and result.error_code not in error_codes
        ):
            raise ValueError(
                "Raised an error that is not documented for the "
                f"endpoint: {result.error_code}"
            )
        return result

    def wrap(function: Callable[..., Any]) -> Callable[..., Any]:
        class Inner:
            def __init__(self) -> None:
                # the "errors" attribute is used by "gql_mutation" to generate
                # the documentation
                self.errors = error_codes

            def __call__(self, *args: Any, **kwargs: Any) -> Any:
                result = function(*args, **kwargs)
                return check_for_error(result)

        class InnerAsync:
            def __init__(self) -> None:
                # the "errors" attribute is used by "gql_mutation" to generate
                # the documentation
                self.errors = error_codes

            async def __call__(self, *args: Any, **kwargs: Any) -> Any:
                result = await function(*args, **kwargs)
                return check_for_error(result)

        # check whether function is async
        if iscoroutinefunction(function):
            return InnerAsync()
        else:
            return Inner()

    if function is None:
        return wrap

    return wrap(function)
