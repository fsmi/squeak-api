from shutil import which

import pytest

from squeak_api.error import UserError


@pytest.fixture(scope="module", autouse=True)
def create_ldap_server():
    slapdtest = pytest.importorskip("slapdtest")

    if (which("ldapadd") is None or
            which("ldapdelete") is None or
            which("ldapmodify") is None or
            which("ldapwhoami") is None):
        pytest.skip("LDAP utils are not installed")

    # requires 'slapd' to be installed and in $PATH
    server = slapdtest.SlapdObject()

    server.suffix = "o=test"
    server.openldap_schema_files = (
        "core.ldif",
        "cosine.ldif",
        "inetorgperson.ldif",
        "nis.ldif",
    )

    server.start()

    server.ldapadd((
        "dn: o=test\n"
        "objectClass: organization\n"
        "o: test\n"
        "\n"
        "dn: ou=users,o=test\n"
        "objectClass: organizationalUnit\n"
        "ou: users\n"
        "\n"
        "dn: uid=admin,ou=users,o=test\n"
        "objectClass: person\n"
        "objectClass: inetOrgPerson\n"
        "uid: admin\n"
        "cn: I am\n"
        "sn: Groot\n"
        "userPassword: adminpassword\n"
        "\n"
        "dn: uid=testuser,ou=users,o=test\n"
        "objectClass: person\n"
        "objectClass: inetOrgPerson\n"
        "uid: testuser\n"
        "cn: Jon Arbuckle\n"
        "sn: Arbuckle\n"
        "userPassword: password\n"
        "\n"
        "dn: ou=groups,o=test\n"
        "objectClass: organizationalUnit\n"
        "ou: groups\n"
        "\n"
        "dn: cn=testgroup,ou=groups,o=test\n"
        "objectClass: top\n"
        "objectClass: posixGroup\n"
        "cn: testgroup\n"
        "gidNumber: 626\n"
        "memberUid: uid=testuser,ou=users,o=test\n"
    ))

    return server


def get_ldap_provider(host):
    pytest.importorskip("ldap")
    from squeak_api.auth_providers.ldap import LDAPAuthProvider

    return LDAPAuthProvider({
        "ldap": {
            "host": host,
            "bind-dn": "uid=admin,ou=users,o=test",
            "bind-pass": "adminpassword",
            "timeout": 1,
            "users-dn": "ou=users,o=test",
            "users-filter": "(uid=%s)",
            "users-attr-username": "uid",
            "users-attr-fullname": "cn",
            "groups-dn": "ou=groups,o=test",
            "groups-filter": "(memberUid=%s)",
            "groups-attr-groupname": "cn",
        },
        "mapping": {
            "testgroup": "[\"ACCESS_INTERNAL_DOCUMENT_DATA\"]"
        }
    })


def test_invalid_host():
    ldap_provider = get_ldap_provider("ldaps://noldaphere.example.com:1234")

    with pytest.raises(UserError) as exc:
        ldap_provider.authenticate("testuser", "incorrect_password")

    assert exc.value.error.error_code == "INTERNAL_AUTHENTICATION"


def test_unknown_user(create_ldap_server):
    host = create_ldap_server.ldapi_uri
    ldap_provider = get_ldap_provider(host)

    with pytest.raises(UserError) as exc:
        ldap_provider.authenticate("unknown_user", "password")

    assert exc.value.error.error_code == "INVALID_CREDENTIALS"


def test_invalid_credentials(create_ldap_server):
    host = create_ldap_server.ldapi_uri
    ldap_provider = get_ldap_provider(host)

    with pytest.raises(UserError) as exc:
        ldap_provider.authenticate("testuser", "incorrect_password")

    assert exc.value.error.error_code == "INVALID_CREDENTIALS"


def test_valid_credentials(create_ldap_server):
    host = create_ldap_server.ldapi_uri
    ldap_provider = get_ldap_provider(host)

    user = ldap_provider.authenticate("testuser", "password")

    assert user.username == "testuser"
    assert user.display_name == "Jon Arbuckle"
    assert user.groups == ["testgroup"]
