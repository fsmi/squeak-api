from typing import Dict
from uuid import UUID

from sqlalchemy import Table, select  # type: ignore[import-untyped]

from squeak_api import database
from squeak_api.error import DataKind, InvalidIdError, UserError


def uuid_to_data(
    table: Table, id: UUID, id_key: str, id_type: DataKind
) -> Dict[str, str]:
    with database.connect() as connection:
        stmt = (
            select(table.c.data)
            .select_from(table)
            .where(table.c[id_key] == id)
        )
        result = connection.execute(stmt).one_or_none()
        if result is None:
            raise UserError(InvalidIdError(id_type, id))
        result = result[0]
        assert isinstance(result, Dict)
        return result
