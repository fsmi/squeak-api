
import argparse
import logging
import os
import time
import threading
import signal

from squeak_api import initialize

from .runtime import SOCKET_PATH, authkey, try_lock
from .rpc import RpcServer

def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch-pid", type=int, default=0)
    parser.add_argument("--config-file", type=str, default="config.cfg")
    args = parser.parse_args()
    initialize(args.config_file)

    start = time.monotonic()
    lock_fd = None
    while (lock_fd := try_lock()) is None:
        if time.monotonic() - start > 2:
            return
        time.sleep(0.1)

    SOCKET_PATH.unlink(missing_ok=True)

    from .server import SqueakPrintManagementService
    service = SqueakPrintManagementService()

    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        logging.info(f"received shutdown signal: {sig.name}")
        signal.signal(sig, lambda: stop.set())
    server = RpcServer()
    listener = server.serve(service, str(SOCKET_PATH), authkey(), stop)
    logging.info(f"listenting on {str(SOCKET_PATH)} (pid {os.getpid()})")    
    try:
        while not stop.wait(1.0):
            if args.watch_pid and not _alive(args.watch_pid):
                logging.info(f"master process {args.watch_pid} died, shutting down")
                break

    finally:
        stop.set()
        service._shutdown()
        listener.close()
        server.shutdown()
        del lock_fd
        exit(0)

if __name__ == "__main__":
    main()