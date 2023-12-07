from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import jwt
from sqlalchemy import func  # type: ignore[import]
from sqlalchemy.dialects.postgresql import insert  # type: ignore[import]
from strawberry.types import Info

from squeak_api import cfg, database
from squeak_api.auth import Credentials, KeyValueInput, User
from squeak_api.context import GQLContext
from squeak_api.database import user_specific_data
from squeak_api.error import (GeneralError, StringTooLargeError, map_error,
                              possible_errors)

# define possible errors
login_errors = (GeneralError,)
update_user_data_errors = (StringTooLargeError, GeneralError)


@possible_errors(error_codes=[
    "INTERNAL_AUTHENTICATION", "INVALID_CREDENTIALS"
])
def login(username: str, password: str) -> Credentials | GeneralError:
    try:
        user = cfg.auth.provider.authenticate(username, password)

        payload: Dict[str, Any] = {
            "username": user.username,
            "displayName": user.display_name,
            "groups": user.groups,
        }

        expiry = cfg.auth.token_expiry
        if expiry > 0:
            payload["exp"] = datetime.now(tz=timezone.utc) + timedelta(
                days=expiry
            )

        # Generate JWT
        token = jwt.encode(
            payload=payload,
            key=cfg.general.secret_key,
            algorithm="HS256",
        )

        creds = Credentials(str(token), user)

        return creds
    except Exception as e:
        return map_error(e, login_errors)


@possible_errors(error_codes=["AUTHENTICATION_REQUIRED", "STRING_TOO_LARGE"])
def update_user_specific_data(
    info: Info[GQLContext, Any],
    new_data: List[KeyValueInput],
    delete_old_data: bool,
) -> User | StringTooLargeError | GeneralError:
    user = info.context.actor.user
    if user is None:
        return GeneralError("AUTHENTICATION_REQUIRED")

    with database.connect() as connection:
        data_as_map = {kv.key: kv.value for kv in new_data}
        sql_data = data_as_map
        if not delete_old_data:
            sql_data = user_specific_data.c.data + data_as_map

        # first, ensure an entry for this user exists
        connection.execute(
            insert(user_specific_data)
            .values(username=user.username, data={})
            .on_conflict_do_nothing()  # this part is PSQL-specific
        )
        stmt = (
            user_specific_data.update()
            # the username is the primary key for the database
            .where(user_specific_data.c.username == user.username)
            .values(data=sql_data)
            # calculate total size in return statement to check size limits
            .returning(func.length(func.array_to_string(
                func.hstore_to_array(user_specific_data.c.data), "",
            )))
        )
        length_of_data = connection.execute(stmt).scalar_one()
        if length_of_data > cfg.auth.user_data_max_size:
            connection.rollback()
            return StringTooLargeError(cfg.auth.user_data_max_size)

        connection.commit()
        return user
