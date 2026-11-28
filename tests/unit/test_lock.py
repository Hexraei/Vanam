"""ProjectLock: exclusive, and tolerant of a lock the OS is still releasing.

Windows releases a dead process's byte-range locks asynchronously, so a lock that is about to
be freed must be waited for briefly instead of reported as a concurrent run.
"""

from __future__ import annotations

import threading
import time

import pytest

from vanam.ingest.lock import LockedError, ProjectLock


def test_second_holder_is_refused_after_the_wait(tmp_path):
    path = tmp_path / ".lock"
    with ProjectLock(path):
        start = time.monotonic()
        with pytest.raises(LockedError, match="another"):
            ProjectLock(path, wait_seconds=0.3).acquire()
        assert time.monotonic() - start >= 0.3


def test_lock_released_during_the_wait_is_acquired(tmp_path):
    path = tmp_path / ".lock"
    first = ProjectLock(path)
    first.acquire()
    threading.Timer(0.5, first.release).start()
    second = ProjectLock(path, wait_seconds=5)
    second.acquire()
    second.release()


def test_free_lock_is_acquired_without_waiting(tmp_path):
    start = time.monotonic()
    with ProjectLock(tmp_path / ".lock", wait_seconds=5):
        pass
    assert time.monotonic() - start < 1
