from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import jwt
from sqlalchemy import func, inspect, update  # type: ignore[import]
from sqlalchemy.dialects.postgresql import insert  # type: ignore[import]
from strawberry.types import Info

from squeak_api import cfg, database
from squeak_api.auth import Credentials, KeyValueInput, User, Customer, UserRoles, BasicUser
from squeak_api.context import GQLContext
from squeak_api.database import users
from squeak_api.error import (GeneralError, UserError, StringTooLargeError, map_error,
                              possible_errors)
from squeak_api import models

# define possible errors
login_errors = (GeneralError,)
update_user_data_errors = (StringTooLargeError, GeneralError)


@possible_errors(error_codes=[
    "INTERNAL_AUTHENTICATION", "INVALID_CREDENTIALS", "INVALID_AUTHPROVIDER"
])
def login(username: str, password: str, provider: str) -> Credentials | GeneralError:
    # Note: We store user data in the database since this allows arbitrary
    # queries on the data (which would be problematic e.g. with a SSO auth
    # provider) and guarantees that the data is available (the auth provider
    # could be down)
    if not provider in cfg.auth.providers:
        raise UserError(GeneralError("INVALID_AUTHPROVIDER"))
    with database.connect() as connection:
        try:
            user = cfg.auth.providers[provider]["provider"].authenticate(username, password)
            role = cfg.auth.providers[provider]["role"]
            payload: Dict[str, Any] = {
                "identifier": user.identifier,
                "provider": provider,
            }
            if role == UserRoles.USER:
                payload.update({
                    "username": user.username,
                    "displayName": user.display_name,
                    "groups": user.groups,
                })

            now = datetime.now(tz=timezone.utc)
            expiry = cfg.auth.providers[provider]["token_expiry"]
            if expiry > 0:
                payload["exp"] = now + timedelta(days=expiry)

            # Generate JWT
            token = jwt.encode(
                payload=payload,
                key=cfg.general.secret_key,
                algorithm="HS256",
            )

            creds = Credentials(str(token), user, provider)

            insp = inspect(connection)

            # add user to the database or update it, if the user already exists
            if role == UserRoles.USER:
                pk_constraint_name = insp.get_pk_constraint(users.name)["name"]
                stmt = (
                    insert(users).values(
                        username=user.username,
                        display_name=user.display_name,
                    ).on_conflict_do_update(
                        constraint=pk_constraint_name,
                        set_={
                            users.c.display_name: user.display_name,
                            users.c.last_login: now,
                        },
                    )  # this part is PSQL-specific
                )
            else:
                unique_constraint_name = insp.get_unique_constraints(models.Customers.__tablename__)[0]["name"]
                stmt = (
                    insert(models.Customers).values(
                        identifier=user.identifier,
                    ).on_conflict_do_update(
                        constraint=unique_constraint_name,
                        set_={
                            models.Customers.identifier: user.identifier,
                            models.Customers.last_login: now,
                        },
                    )  # this part is PSQL-specific
                )
            connection.execute(stmt)
            connection.commit()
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
    provider = info.context.actor.provider
    if user is None:
        return GeneralError("AUTHENTICATION_REQUIRED")

    role = cfg.auth.providers[provider]["role"]
    with database.connect() as connection:
        data_as_map = {kv.key: kv.value for kv in new_data}
        sql_data = data_as_map
        if not delete_old_data:
            sql_data = users.c.stored_data + data_as_map

        if role == UserRoles.USER:
            stmt = (
                users.update()
                # the username is the primary key for the database
                .where(users.c.username == user.username)
                .values(stored_data=sql_data)
                # calculate total size in return statement to check size limits
                .returning(func.length(func.array_to_string(
                    func.hstore_to_array(users.c.stored_data), "",
                )))
            )
        elif role == UserRoles.CUSTOMER:
            stmt = (
                update(models.Customers)
                .where(models.Customers.customer_id == user.identifier)
                .values(stored_data=sql_data)
                .returning(func.length(func.array_to_string(
                    func.hstore_to_array(users.c.stored_data), "",
                )))
            )
        length_of_data = connection.execute(stmt).scalar_one()
        if length_of_data > (max_size := cfg.auth.providers[provider]["user_data_max_size"]):
            connection.rollback()
            return StringTooLargeError(max_size)

        connection.commit()
        return user
