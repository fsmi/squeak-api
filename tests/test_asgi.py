import os
import os.path
import shutil
import uuid
from datetime import datetime
from importlib import resources
from threading import Thread
from time import sleep
from typing import Any, Callable
from urllib.parse import quote_plus

import pytest
import sqlalchemy

from squeak_api import cfg, database
from squeak_api.auth import User, AuthFlowTypes, UserRoles
from squeak_api.auth_providers import AuthProvider
from squeak_api.database import (document_examiner, document_lecture,
                                 documents, examiners, faculties, lectures)
from squeak_api.files import ORIGINAL, PREVIEW
from tests.utils.config import override_config

from . import test_db
from .test_db import create_document, create_examiner, create_lecture
from .utils.general import tempdir

FILE_PATH = "_docs_test_data"

FACULTY_0 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
DOCUMENT_0 = uuid.uuid4()
DOCUMENT_1 = uuid.uuid4()
DOCUMENT_2 = uuid.uuid4()


def setup_data():
    with database.connect() as con:
        con.execute(
            faculties.insert(),
            [{"faculty_id": FACULTY_0, "name": "faculty"}],
        )
        con.execute(
            lectures.insert(),
            [create_lecture(LECTURE_0, "lecture", FACULTY_0)],
        )
        con.execute(
            examiners.insert(),
            [create_examiner(EXAMINER_0, "examiner")],
        )
        con.execute(
            documents.insert(),
            [
                create_document(
                    DOCUMENT_0,
                    published_on=datetime.now(),
                    file_exists=True,
                    downloadable=True,
                ),
                create_document(
                    DOCUMENT_1,
                    published_on=None,
                    file_exists=True,
                    downloadable=True,
                ),
                create_document(
                    DOCUMENT_2,
                    published_on=datetime.now(),
                    file_exists=True,
                    downloadable=False,
                ),
            ],
        )
        con.execute(
            document_lecture.insert(),
            [
                {"document_id": DOCUMENT_0, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_1, "lecture_id": LECTURE_0},
                {"document_id": DOCUMENT_2, "lecture_id": LECTURE_0},
            ],
        )
        con.execute(
            document_examiner.insert(),
            [
                {"document_id": DOCUMENT_0, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_1, "examiner_id": EXAMINER_0},
                {"document_id": DOCUMENT_2, "examiner_id": EXAMINER_0},
            ],
        )
        con.commit()


def asgi_test_run(
    test_name: str,
    config_file: str,
    test_fn: Callable[[Any, str], None],
    initialize_db_first=False,
):
    """
    Start a uvicorn webserver with our asgi application,
    send it as simple request and check the response
    """
    db_name = f"test_asgi_{test_name}"
    uvicorn = pytest.importorskip("uvicorn")
    requests_unixsocket = pytest.importorskip("requests_unixsocket")
    sql_path = f"{os.getcwd()}/migrations"
    alembic_path = f"{os.getcwd()}/alembic.ini"

    with tempdir() as tmpdir:
        os.mkdir(FILE_PATH)
        socket = os.path.join(tmpdir, "socket")
        config = uvicorn.Config(
            "squeak_api.asgi:application",
            uds=socket,
            loop="asyncio",
        )
        server = uvicorn.Server(config)
        thread = Thread(target=server.run)

        shutil.copytree(sql_path, "migrations")
        shutil.copyfile(alembic_path, "alembic.ini")
        # write config
        with (
            open(os.path.join(tmpdir, "config.cfg"), "w") as f,
            resources.files(
                f"{__package__}.config"
            ).joinpath(config_file).open("r") as cfg,
        ):
            shutil.copyfileobj(cfg, f)

        db_initialized = False
        if initialize_db_first:
            test_db.initialize_test_db(db_name)
            db_initialized = True

        thread.start()
        try:
            # wait for asgi server to start
            while not server.started:
                assert thread.is_alive(), "Unexpected death of asgi server"
                sleep(0.1)

            if not initialize_db_first:
                test_db.initialize_test_db(db_name)
                db_initialized = True

            session = requests_unixsocket.Session()
            url = f"http+unix://{quote_plus(socket)}/"
            with override_config({
                "general.base_url": url
            }):
                test_fn(session, url)
        finally:
            server.should_exit = True
            thread.join()
            if db_initialized:
                try:
                    test_db.drop_test_db(db_name)
                except sqlalchemy.exc.OperationalError:
                    pass


def asgi_basic_test(session, url):
    r = session.post(url, json={"query": "{ config { siteName } }"})

    assert r.status_code == 200
    assert r.json()["data"]["config"]["siteName"] == "Squeak"


# we need a separate process so that the application is correctly initialized
@pytest.mark.forked
def test_asgi_db_before_server():
    asgi_test_run(
        "db_before_server",
        "asgi_test.cfg",
        asgi_basic_test,
        initialize_db_first=True,
    )


# we need a separate process so that the application is correctly initialized
@pytest.mark.forked
def test_asgi_db_after_server():
    asgi_test_run(
        "db_after_server",
        "asgi_test_db_after_server.cfg",
        asgi_basic_test,
        initialize_db_first=False,
    )


# we need a separate process so that the application is correctly initialized
def test_xsendfile():
    def asgi_xsendfile(session, url):
        setup_data()

        r = session.post(url, json={"query": "{ config { siteName } }"})
        assert r.status_code == 200
        assert r.json()["data"]["config"]["siteName"] == "Squeak"

        # login to access files behind auth
        query = """
            mutation {
                login(username: "user", password: "123", provider: "test") {
                    ... on Credentials {
                        token
                        permissions
                    }
                }
            }
        """
        r = session.post(url, json={"query": query})
        print(r)
        creds = r.json()["data"]["login"]
        assert "ACCESS_INTERNAL_DOCUMENT_DATA" in creds["permissions"]
        auth_headers = {"authorization": "bearer " + creds["token"]}

        def get_path(document_id, key="file"):
            r = session.post(url, json={
                "query": f"""{{
                    documentsById(ids: ["{document_id}"]) {{ {key} }}
                }}"""
            }, headers=auth_headers)
            path = r.json()["data"]["documentsById"][0][key]
            return path

        # test without auth
        r = session.get(get_path(DOCUMENT_0))
        assert r.status_code == 200
        suffix = cfg.files.file_handler.get_relative_path(DOCUMENT_0)
        assert r.headers["x-sendfile"] == "./testpath/" + suffix

        r = session.get(url + "files/" + str(uuid.uuid4()))
        assert r.status_code in [403, 404]

        r = session.get(get_path(DOCUMENT_1))
        assert r.status_code == 403

        r = session.get(get_path(DOCUMENT_2))
        assert r.status_code == 403

        r = session.get(get_path(DOCUMENT_0, "originalFile"))
        assert r.status_code == 403

        r = session.get(get_path(DOCUMENT_1, "originalFile"))
        assert r.status_code == 403

        # test with auth
        r = session.get(get_path(DOCUMENT_1), headers=auth_headers)
        assert r.status_code == 200
        suffix = cfg.files.file_handler.get_relative_path(DOCUMENT_1)
        assert r.headers["x-sendfile"] == "./testpath/" + suffix

        r = session.get(get_path(DOCUMENT_2), headers=auth_headers)
        assert r.status_code == 200
        suffix = cfg.files.file_handler.get_relative_path(DOCUMENT_2)
        assert r.headers["x-sendfile"] == "./testpath/" + suffix

        r = session.get(
            get_path(DOCUMENT_0, "originalFile"), headers=auth_headers
        )
        assert r.status_code == 200
        suffix = cfg.files.file_handler.get_relative_path(DOCUMENT_0, ORIGINAL)
        assert r.headers["x-sendfile"] == "./testpath/" + suffix

        r = session.get(
            url + "files/" + str(uuid.uuid4()), headers=auth_headers
        )
        assert r.status_code == 404

        r = session.get(
            url + "original/" + str(uuid.uuid4()), headers=auth_headers
        )
        assert r.status_code == 404

        # previews
        new_id = uuid.uuid4()
        r = session.get(url + "preview/" + str(new_id))
        suffix = cfg.files.file_handler.get_relative_path(new_id, PREVIEW)
        assert r.headers["x-sendfile"] == "./testpath/" + suffix

    asgi_test_run("xsendfile", "xsendfile.cfg", asgi_xsendfile)


class SingleGroupProvider(AuthProvider):

    def flow_type(self):
        return AuthFlowTypes.PASSWORD

    def __init__(self, config, role: UserRoles):
        pass

    def authenticate(self, username: str, password: str) -> User:
        return User(
            username=username,
            display_name=username.capitalize(),
            role=UserRoles.CLERK,
            groups=["documents"],
        )
