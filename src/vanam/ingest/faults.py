"""Fixed codes for what went wrong with one file. Exception text can hold paths, so it is never
stored: only a code, plus the exception's type name to help whoever reads the CLI output."""

from __future__ import annotations

import errno

DISK_FULL = "disk_full"
ORIGINAL_MISSING = "original_missing"      # already in the project, but its stored file is gone
ORIGINAL_CHANGED = "original_changed"      # already in the project, but its stored size is wrong
UNEXPECTED = "unexpected"

_FULL_ERRNO = {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}
_FULL_WINERROR = {39, 112}                 # ERROR_HANDLE_DISK_FULL, ERROR_DISK_FULL


def is_disk_full(e: BaseException) -> bool:
    return isinstance(e, OSError) and (e.errno in _FULL_ERRNO
                                       or getattr(e, "winerror", None) in _FULL_WINERROR)


def describe(code: str, e: BaseException) -> str:
    return DISK_FULL if is_disk_full(e) else f"{code} ({type(e).__name__})"
