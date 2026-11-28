"""Recursive scan of a source card."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Entry:
    relpath: str              # POSIX-style, relative to the source root
    path: Path
    size: int | None
    mtime_ns: int | None
    error: str | None = None  # set when the entry could not be stat'ed


def scan(source: Path) -> Iterator[Entry]:
    """Every regular file under source, in a stable order. Symlinks are not followed."""
    errors: list[OSError] = []
    for dirpath, dirnames, filenames in os.walk(source, onerror=errors.append,
                                                followlinks=False):
        dirnames.sort()
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = path.relative_to(source).as_posix()
            try:
                st = path.stat()
            except OSError as e:
                yield Entry(rel, path, None, None, error=f"{type(e).__name__}: {e}")
                continue
            yield Entry(rel, path, st.st_size, st.st_mtime_ns)
    for err in errors:
        rel = Path(err.filename).relative_to(source).as_posix() if err.filename else "?"
        yield Entry(rel + "/", Path(err.filename or source), None, None,
                    error=f"directory unreadable: {err}")
