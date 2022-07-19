from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import jwt

from squeak_api import cfg
from squeak_api.auth import Credentials
from squeak_api.context import GQLContext
from squeak_api.error import GeneralError, map_error, possible_errors

# define possible errors
login_errors = (GeneralError,)


@possible_errors(error_codes=[
    "INTERNAL_AUTHENTICATION", "INVALID_CREDENTIALS"
])
def login(
    context: GQLContext, username: str, password: str
) -> Credentials | GeneralError:
    try:
        user = cfg.auth.provider.authenticate(username, password)

        payload: Dict[str, Any] = {
            "username": user.username,
            "displayName": user.display_name,
            "permissions": user.serialize_permissions(),
        }

        expiry = cfg.auth.token_expiry
        if expiry >= 0:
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
