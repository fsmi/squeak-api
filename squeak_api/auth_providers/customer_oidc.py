import logging
from typing import Dict

import jwt
import requests  # type: ignore[import]

from squeak_api.auth import Customer, AuthFlowTypes
from squeak_api.error import GeneralError, UserError
from squeak_api.utils.general import check_value_non_empty

from . import AuthProvider


class UserOIDCAuthProvider(AuthProvider):
    """
    Provides authentication by checking users against a OIDC server.
    """

    def flow_type(self) -> AuthFlowTypes:
        return AuthFlowTypes.OIDC

    # We only need the subsections, thus we assume that config contains dicts.
    def __init__(self, config: Dict[str, Dict[str, str]]):
        cfg = config["oidc"]

        check_value_non_empty(cfg["base-url"], "auth::oidc", "base-url")
        check_value_non_empty(cfg["client-id"], "auth::oidc", "client-id")
        check_value_non_empty(
            cfg["client-secret"], "auth::oidc", "client-secret"
        )
        check_value_non_empty(
            cfg["identifier-claim"], "auth::oidc", "identifier-claim"
        )
        check_value_non_empty(
            cfg["display-name-claim"], "auth::oidc", "display-name-claim"
        )
        check_value_non_empty(
            cfg["groups-claim"], "auth::oidc", "groups-claim"
        )

        self.base_url = cfg["base-url"]
        self.client_id = cfg["client-id"]
        self.client_secret = cfg["client-secret"]
        self.identifier_claim = cfg["identifier-claim"]

    def authenticate(self, username: str, password: str) -> User:
        redirect_url = username
        code = password

        url = self.base_url + '/token'
        data = {
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': redirect_url,
            'client_id': self.client_id,
            'client_secret': self.client_secret,
        }

        try:
            resp = requests.post(url, data=data)
        except Exception as e:
            # log error with stack trace
            logging.exception(f"OIDC: server error: {e}")
            raise UserError(GeneralError("INTERNAL_AUTHENTICATION"))

        if resp.status_code != requests.codes.ok:
            logging.error(f"OIDC: invalid credentials: {resp.text}")
            raise UserError(GeneralError("INVALID_CREDENTIALS"))

        access_token = resp.json()['access_token']
        claims = jwt.decode(access_token, options={"verify_signature": False})

        identifier = claims[self.identifier_claim]

        logging.debug(
            f"OIDC: successful customer login {identifier}"
        )
        return Customer(
            username=identifier,
        )
    
    def is_responsible_for_user(self, token: str) -> bool:
        return self.base_url.startswith(token)
