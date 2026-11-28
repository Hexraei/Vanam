"""Exclusive per-project lock held for the whole ingest.

Uses an OS file lock, which the operating system releases if the process is killed, so a
'running' batch found while we hold the lock must be left over from a dead process.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from types import TracebackType
from typing import IO


class LockedError(Exception):
    pass


# Windows releases a killed process's file locks asynchronously ("depends upon available
# system resources", LockFileEx docs), so wait briefly before reporting a concurrent run.
DEFAULT_WAIT_SECONDS = 5.0
_POLL_SECONDS = 0.1


def _try_lock(fh: IO[bytes]) -> None:
    if sys.platform == "win32":
        import msvcrt

        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


class ProjectLock:
    def __init__(self, path: Path, what: str = "ingest", wait_seconds: float | None = None):
        self.path = path
        self.what = what
        self.wait_seconds = DEFAULT_WAIT_SECONDS if wait_seconds is None else wait_seconds
        self._fh: IO[bytes] | None = None

    def acquire(self) -> None:
        fh = open(self.path, "a+b")
        deadline = time.monotonic() + self.wait_seconds
        while True:
            try:
                _try_lock(fh)
                break
            except OSError as e:
                if time.monotonic() >= deadline:
                    fh.close()
                    raise LockedError(f"another Vanam {self.what} is running on this project "
                                      f"({self.path})") from e
                time.sleep(_POLL_SECONDS)
        self._fh = fh

    def release(self) -> None:
        if self._fh is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        finally:
            self._fh.close()
            self._fh = None

    def __enter__(self) -> ProjectLock:
        self.acquire()
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None,
                 tb: TracebackType | None) -> None:
        self.release()
