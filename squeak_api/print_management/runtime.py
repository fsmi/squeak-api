import os
import multiprocessing
from pathlib import Path
import tempfile
import hashlib
import secrets
import fcntl
import time
import logging
import subprocess
import sys
import threading
from typing import Optional

from multiprocessing.connection import Client, Connection

class ManagementUnavailable(ConnectionError):
    pass

def pid() -> int:
    return os.getppid() if multiprocessing.parent_process() else os.getpid()

hash_suffix = hashlib.sha1(str(Path(__file__).resolve()).encode()).hexdigest()[:8]
RUNTIME_DIR = Path(os.environ.get("SQUEAK_MANAGEMENT_SERVICE_DIR") or tempfile.gettempdir()) / f"squeak-{os.getuid()}-{hash_suffix}"
SOCKET_PATH = RUNTIME_DIR / "management-service.sock"
AUTH_KEY_PATH = RUNTIME_DIR / "authkey"
LOCK_PATH = RUNTIME_DIR / "management-service.lock"
MANAGEMENT_MODULE = "squeak_api.print_management"

def ensure_runtime_dir():
    RUNTIME_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)

def authkey() -> bytes:
    ensure_runtime_dir()
    if not AUTH_KEY_PATH.exists():
        # Create a file per process trying to initiate the management process
        # and later move them atomically and capture failures that the file already exists.
        tmp = AUTH_KEY_PATH.with_name(f"authkey.{os.getpid()}")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(secrets.token_bytes(32))

        try:
            os.link(tmp, AUTH_KEY_PATH)
        except FileExistsError:
            pass
        finally:
            tmp.unlink()
    return AUTH_KEY_PATH.read_bytes()

def try_lock() -> int | None:
    """Attemps to obtain a file descriptor to the lock file to ensure only one management process exists."""
    ensure_runtime_dir()
    fd = os.open(LOCK_PATH, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BlockingIOError as e:
        os.close(fd)
        return None

def service_running() -> bool:
    fd = try_lock()
    if fd is None:
        return True
    os.close(fd)
    return False

_last_spawn_time = 0.0

def _spawn(config_file: str) -> None:
    global _last_spawn_time
    # Debounce spawns, could be unnecessary
    if time.monotonic() - _last_spawn_time < 3:
        return 
    _last_spawn_time = time.monotonic()
    logging.info("starting squeak management process")
    p = subprocess.Popen(
        [sys.executable, "-m", MANAGEMENT_MODULE, "--watch-pid", str(pid()), "--config-file", str(Path(__file__).resolve().parents[2] / config_file)],
        env={
            **os.environ,
            "PYTHONPATH":os.pathsep.join(os.path.abspath(path) for path in sys.path),
        },
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        text=True
    )
    threading.Thread(target=p.wait, daemon=True, name="spawn-reaper").start()

def connect(config_file: Optional[str] = None, timeout: float = 5.0) -> Connection:
    key = authkey()
    start = time.monotonic()
    while True:
        if not service_running():
            _spawn(config_file or "config.cfg")
        try:
            return Client(str(SOCKET_PATH), family="AF_UNIX", authkey=key)
        except (FileNotFoundError, ConnectionRefusedError):
            pass
        if time.monotonic() - start > timeout:
            raise ManagementUnavailable()
        time.sleep(0.1)