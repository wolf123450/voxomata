"""One writer at a time across threads and processes. The engine and the tool servers share files in data/."""
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

_in_process = threading.Lock()


@contextmanager
def locked(lock: Path):
    """Raises TimeoutError if another process keeps the lock for too long."""
    with _in_process:
        lock.parent.mkdir(parents=True, exist_ok=True)
        with open(lock, "a+b") as f:
            if lock.stat().st_size == 0:
                f.write(b"0")
                f.flush()
            if os.name == "nt":
                import msvcrt
                for _ in range(100):
                    f.seek(0)
                    try:
                        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise TimeoutError
                try:
                    yield
                finally:
                    f.seek(0)
                    try:
                        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
            else:  # pragma: no cover
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(f, fcntl.LOCK_UN)
