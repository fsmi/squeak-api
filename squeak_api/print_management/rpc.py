import logging
import threading
import traceback

from multiprocessing import AuthenticationError
from multiprocessing.connection import Listener, Connection
from multiprocessing.reduction import send_handle, recv_handle
import socket

from typing import Any, Tuple, Callable


from .runtime import ManagementUnavailable

class RemoteError(Exception):
    """The result of the rpc call could not transferred across processes"""

type RpcConnection = Connection[Any, Tuple[str, Any, Any]]


class FdReply:
    value: Any
    sock: socket.socket
    def __init__(self, value, sock):
        self.value = value
        self.sock = sock

def serve(obj, address: str, authkey: bytes, stop: threading.Event, max_workers=8) -> Listener:
    listener = Listener(address, family="AF_UNIX", authkey=authkey)

    def handle(conn: RpcConnection):
        with conn:
            while not stop.is_set():
                try:
                    method, args, kwargs = conn.recv()
                except (EOFError, OSError) as e:
                    logging.info(f"Management serve reached its end: {e}")
                    return 
                try:
                    fn = getattr(obj, method, None) if not method.startswith("_") else None
                    if not callable(fn):
                        raise AttributeError(f"unknown service method {repr(method)}")
                    result = fn(*args, **kwargs)
                    if isinstance(result, FdReply):
                        conn.send(("fd", result.value))
                        # the destination pid is unused on unix machines and only exist for windoof
                        send_handle(conn, result.sock.fileno(), 0)
                        result.sock.close()
                    else:
                        reply = ("ok", result)
                except Exception as e:
                    reply = ("err", e)
                try:
                    conn.send(reply)
                except (EOFError, OSError) as e:
                    logging.info(f"Management serve reached its end during sending: {e}")
                    return 
                except Exception as e:
                    logging.error(f"unpickleable result of method {method}")
                    conn.send(("err", RemoteError(f"{type(e).__name__}: {e}\n{traceback.format_exc()}")))

    def accept_loop():
        while not stop.is_set():
            try:
                conn = listener.accept()
            except AuthenticationError:
                continue
            except OSError:
                if stop.is_set():
                    return
                continue
            threading.Thread(target=handle, args=(conn,), daemon=True).start()

    threading.Thread(target=accept_loop, daemon=True, name="squeak-management-rpc-accept").start()
    return listener  

class RpcClient:

    _connect: Callable[[], RpcConnection]
    _idempotent: frozenset[str]
    _tls: threading.local

    def __init__(self, connection: Callable[[], RpcConnection], idempotent: frozenset[str] = frozenset()):
        self._connection = connection
        self._idempotent = idempotent
        self._tls = threading.local()

    def _connect(self) -> RpcConnection:
        conn = getattr(self._tls, "conn", None)
        if conn is not None and conn.poll():
            self._drop()
            conn = None
        if conn is None:
            conn = self._connection()
            self._tls._conn = self._connection()
        return conn

    def _drop(self):
        conn, self._tls.conn = getattr(self._tls, "conn", None), None
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass

    def call(self, method: str, *args, **kwargs):
        for attempt in range(2):
            conn = self._connect()
            try:
                conn.send((method, args, kwargs))
            except (EOFError, OSError):
                self._drop()
                continue
            try:
                status, value = conn.recv()
            except (EOFError, OSError) as e:
                self._drop()
                if attempt == 0 and method in self._idempotent:
                    continue
                raise ManagementUnavailable(f"{method}: connection lost, cannot verify outcome") from e
            if status == "err":
                raise value
            elif status == "fd":
                fd = recv_handle(conn)
                return value, socket.socket(fileno=fd) 
            return value
        raise ManagementUnavailable(f"{method}: could not call procedure")
