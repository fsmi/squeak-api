import logging
from typing import Dict, Set

import ldap  # type: ignore[import]
import ldap.filter  # type: ignore[import]

from squeak_api.auth import User, AuthFlowTypes, UserRoles
from squeak_api.error import GeneralError, UserError
from squeak_api.utils.general import check_value_non_empty

from . import AuthProvider


class LDAPAuthProvider(AuthProvider):
    """
    Provides authentication by checking users against a LDAP server.
    """

    def flow_type(self) -> AuthFlowTypes:
        return AuthFlowTypes.PASSWORD

    # We only need the subsections, thus we assume that config contains dicts.
    def __init__(self, config: Dict[str, Dict[str, str]], role: UserRoles):
        cfg = config["ldap"]

        check_value_non_empty(cfg["host"], "auth::ldap", "host")
        check_value_non_empty(cfg["timeout"], "auth::ldap", "timeout")
        check_value_non_empty(cfg["users-dn"], "auth::ldap", "users-dn")
        check_value_non_empty(
            cfg["users-filter"], "auth::ldap", "users-filter"
        )
        check_value_non_empty(
            cfg["users-attr-username"], "auth::ldap", "users-attr-username"
        )
        check_value_non_empty(
            cfg["users-attr-fullname"], "auth::ldap", "users-attr-fullname"
        )
        check_value_non_empty(cfg["groups-dn"], "auth::ldap", "groups-dn")
        check_value_non_empty(
            cfg["groups-filter"], "auth::ldap", "groups-filter"
        )
        check_value_non_empty(
            cfg["groups-attr-groupname"], "auth::ldap", "groups-attr-groupname"
        )

        self.role = role
        self.host = cfg["host"]
        self.bind_dn = cfg["bind-dn"] or None
        self.bind_pass = cfg["bind-pass"] or None
        self.timeout = cfg["timeout"]
        self.users_dn = cfg["users-dn"]
        self.users_filter = cfg["users-filter"]
        self.users_attr_username = cfg["users-attr-username"]
        self.users_attr_fullname = cfg["users-attr-fullname"]
        self.groups_dn = cfg["groups-dn"]
        self.groups_filter = cfg["groups-filter"]
        self.groups_attr_groupname = cfg["groups-attr-groupname"]

    def authenticate(self, username: str, password: str) -> User:
        try:
            conn = ldap.initialize(self.host)
            conn.simple_bind_s(self.bind_dn, self.bind_pass)

            # Search user
            ldap_user = conn.search_st(
                self.users_dn,
                ldap.SCOPE_SUBTREE,
                ldap.filter.filter_format(
                    self.users_filter,
                    [username]
                ),
                attrlist=[self.users_attr_username, self.users_attr_fullname],
                timeout=self.timeout,
            )

            if len(ldap_user) > 1:  # pragma: no cover
                # too many users found
                logging.debug(f"LDAP: found multiple users ({username})")
                raise UserError(GeneralError("INVALID_CREDENTIALS"))

            if not ldap_user:
                logging.debug(f"LDAP: no user found ({username})")
                # no user found, try authentication with invalid user
                # to prevent timing attacks
                conn.simple_bind_s("dc=invalid", password)
                raise UserError(  # pragma: no cover
                    GeneralError("INVALID_CREDENTIALS")
                )

            # use first (and only) result
            user = ldap_user[0]

            # 'user' is a tuple of
            #   0. the user dn and
            #   1. all other requested attributes
            user_dn = user[0]
            user_attrs = user[1]

            # try bind to check password (might raise INVALID_CREDENTIALS)
            conn.simple_bind_s(user_dn, password)

            user_name = user_attrs[self.users_attr_username][0].decode(
                "utf-8"
            )
            user_display = user_attrs[self.users_attr_fullname][0].decode(
                "utf-8"
            )

            groups: Set[str] = set()

            ldap_groups = conn.search_st(
                self.groups_dn,
                ldap.SCOPE_SUBTREE,
                ldap.filter.filter_format(
                    self.groups_filter,
                    [user_dn]
                ),
                attrlist=[self.groups_attr_groupname],
                timeout=self.timeout,
            )

            for ldap_group in ldap_groups:
                # Similar to the user, the returned groups are tuples of
                #   0. the group dn and
                #   1. all requested attributes
                # Use the first groups_attr_groupname (usually cn) as
                # group name.
                groups.add(
                    ldap_group[1][self.groups_attr_groupname][0].decode(
                        "utf-8"
                    )
                )

            return User(
                id=None,
                role=self.role,
                username=user_name,
                display_name=user_display,
                groups=list(groups),
            )
        except ldap.INVALID_CREDENTIALS:
            logging.debug(f"LDAP: invalid credentials ({username})")
            raise UserError(GeneralError("INVALID_CREDENTIALS"))
        except (ldap.SERVER_DOWN, ldap.TIMEOUT, ldap.LDAPError):
            logging.exception("LDAP error:")  # log error with stack trace
            raise UserError(GeneralError("INTERNAL_AUTHENTICATION"))
