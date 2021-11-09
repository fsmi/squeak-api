import os
import os.path
import shutil
from contextlib import contextmanager
from importlib import resources
from tempfile import TemporaryDirectory
from threading import Thread
from time import sleep
from urllib.parse import quote_plus

import pytest

from . import test_db


@contextmanager
def tempdir():
    with TemporaryDirectory() as tmpdir:
        old_cwd = os.getcwd()
        os.chdir(tmpdir)
        try:
            yield tmpdir
        finally:
            os.chdir(old_cwd)


def test_asgi():
    """
    Start a uvicorn webserver with our asgi application,
    send it as simple request and check the response
    """
    uvicorn = pytest.importorskip("uvicorn")
    requests_unixsocket = pytest.importorskip("requests_unixsocket")
    sql_path = f"{os.getcwd()}/database"

    with tempdir() as tmpdir:
        socket = os.path.join(tmpdir, "socket")
        config = uvicorn.Config(
            "squeak_api.asgi:application",
            uds=socket,
            loop="asyncio",
        )

        server = uvicorn.Server(config)

        def run():
            try:
                test_db.initialize_test_db("test_asgi")
                server.run()
            finally:
                test_db.drop_test_db("test_asgi")

        thread = Thread(target=run)

        shutil.copytree(sql_path, "database")
        # write config
        with (
            open(os.path.join(tmpdir, "config.cfg"), "w") as f,
            resources.open_text(f"{__package__}.config", "minimal.cfg") as cfg,
        ):
            shutil.copyfileobj(cfg, f)

        thread.start()
        try:
            # wait for asgi server to start
            while not server.started:
                assert thread.is_alive(), "Unexpected death of asgi server"
                sleep(0.1)

            session = requests_unixsocket.Session()
            r = session.post(
                f"http+unix://{quote_plus(socket)}/",
                json={"query": "{ config { siteName } }"},
            )

            assert r.status_code == 200
            assert r.json()["data"]["config"]["siteName"] == "Squeak"

        finally:
            server.should_exit = True
            thread.join()
