
"""Defines a class for mapping database errors to client-facing errors."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Callable, List, Optional, Sequence, Tuple
from uuid import UUID

import psycopg2  # type: ignore[import]
import sqlalchemy  # type: ignore[import]
from psycopg2.errors import CheckViolation  # type: ignore[import]
from psycopg2.errors import (ForeignKeyViolation, NotNullViolation,
                             RaiseException, StringDataRightTruncation,
                             UniqueViolation)

from .utils.mask_errors import ExplicitError

if TYPE_CHECKING:
    from .error import Error


_UUID_REGEX = re.compile(r"([0-9a-f-]{36})")
_PARANTHESED_INT_REGEX = re.compile(r"\(([0-9]+)\)")


class DatabaseErrorMapper:
    """
    Attempts to map errors returned by the database to an according GQL error.

    This is done by matching the exact psycopg2 error type. Then, a list of
    string patterns with associated errors is traversed and the error
    associated to the first matching pattern is returned. If there is no
    match, an exception is raised.

    Provides a set of methods that allow to add new mappings for different
    types of errors, based on one or multiple string patterns.
    """

    def __init__(self) -> None:
        self.not_null_map: List[
            Tuple[Sequence[str], Callable[[str], Error]]
        ] = []
        self.foreign_key_map: List[Tuple[str, Callable[[str], Error]]] = []
        self.unique_map: List[Tuple[str, Callable[[str], Error]]] = []
        self.constraint_map: List[Tuple[str, Callable[[str], Error]]] = []
        self.exception_map: List[Tuple[str, Callable[[str], Error]]] = []
        self.string_size: Optional[Callable[[int], Error]] = None

    def not_null_mapping_by_table(self, table: str, error: Error) -> None:
        self.not_null_map.append(([table], lambda _: error))

    def not_null_mapping_by_table_column(
        self, table: str, column: str, error: Error
    ) -> None:
        self.not_null_map.append(([table, column], lambda _: error))

    def foreign_key_mapping_by_column(self, column: str, error: Error) -> None:
        self.foreign_key_map.append((f"{column}_fkey", lambda _: error))

    def foreign_key_mapping_by_column_and_id(
        self, column: str, error_fn: Callable[[UUID], Error]
    ) -> None:
        def map_uuid(msg: str) -> Error:
            match = _UUID_REGEX.search(msg)
            if match:
                return error_fn(UUID(match.groups()[0]))
            raise ExplicitError(
                f"Could not map error (foreign key violation, column {column})"
            )

        self.foreign_key_map.append((f"{column}_fkey", map_uuid))

    def unique_mapping_by_column(self, column: str, error: Error) -> None:
        self.unique_map.append((f"{column}_key", lambda _: error))

    def primary_key_mapping_by_table(self, table: str, error: Error) -> None:
        self.unique_map.append((f"{table}_pkey", lambda _: error))

    def constraint_mapping(self, constraint: str, error: Error) -> None:
        self.constraint_map.append((constraint, lambda _: error))

    def exception_mapping(self, key: str, error: Error) -> None:
        self.exception_map.append((key, lambda _: error))

    def string_size_mapping(self, error_fn: Callable[[int], Error]) -> None:
        self.string_size = error_fn

    def map_error(self, db_error: sqlalchemy.exc.DatabaseError) -> Error:
        """
        Tries to map the database error to a specific user-facing error.
        If the mapping fails, raises the (original) exception.
        """

        psycopg_error = db_error.orig
        assert isinstance(psycopg_error, psycopg2.errors.DatabaseError)

        if isinstance(psycopg_error, NotNullViolation):
            for patterns, error_fn in self.not_null_map:
                matches = True
                for p in patterns:
                    if p not in str(psycopg_error):
                        matches = False
                if matches:
                    return error_fn(str(psycopg_error))
        elif isinstance(psycopg_error, ForeignKeyViolation):
            return self._try_mapping(psycopg_error, self.foreign_key_map)
        elif isinstance(psycopg_error, UniqueViolation):
            return self._try_mapping(psycopg_error, self.unique_map)
        elif isinstance(psycopg_error, CheckViolation):
            return self._try_mapping(psycopg_error, self.constraint_map)
        elif isinstance(psycopg_error, RaiseException):
            return self._try_mapping(psycopg_error, self.exception_map)
        elif isinstance(psycopg_error, StringDataRightTruncation):
            if self.string_size is not None:
                match = _PARANTHESED_INT_REGEX.search(str(psycopg_error))
                if match:
                    return self.string_size(int(match.groups()[0]))
                raise ExplicitError("Could not map error (string size)")
        raise psycopg_error

    def _try_mapping(
        self,
        psycopg_error: psycopg2.errors.DatabaseError,
        map: List[Tuple[str, Callable[[str], Error]]],
    ) -> Error:
        for pattern, error_fn in map:
            if pattern in str(psycopg_error):
                return error_fn(str(psycopg_error))
        raise psycopg_error
