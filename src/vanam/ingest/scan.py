"""Recursive scan of a source card."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from vanam.ingest.faults import describe
from vanam.textsafe import storable


@dataclass(frozen=True)
class Entry:
    relpath: str              # POSIX-style, relative to the source root, always storable text
    path: Path
    size: int | None
    mtime_ns: int | None
    error: str | None = None  # set when the entry could not be read (a code, never a path)


def int64(value: int) -> int | None:
    """The value if SQLite can hold it, else None (a damaged card can claim any file time)."""
    return value if -(2**63) <= value < 2**63 else None


class _Names:
    """Relative names as storable text. Two entries never share one, even when escaping a
    damaged name gives the name of another file."""

    def __init__(self, source: Path) -> None:
        self.source = source
        self.used: set[str] = set()

    def of(self, path: Path, suffix: str = "") -> str:
        try:
            base = storable(path.relative_to(self.source).as_posix())
        except ValueError:
            base = "?"
        name, n = base + suffix, 1
        while name in self.used:
            n += 1
            name = f"{base}~{n}{suffix}"
        self.used.add(name)
        return name


def scan(source: Path) -> Iterator[Entry]:
    """Every regular file under source, in a stable order. Symlinks are not followed.
    A folder that cannot be listed is reported as "<folder>/" with an error."""
    names = _Names(source)
    errors: list[OSError] = []
    for dirpath, dirnames, filenames in os.walk(source, onerror=errors.append,
                                                followlinks=False):
        dirnames.sort()
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = names.of(path)
            try:
                st = path.stat()
            except (OSError, ValueError) as e:
                yield Entry(rel, path, None, None, error=describe("source_unreadable", e))
                continue
            yield Entry(rel, path, int64(st.st_size), int64(st.st_mtime_ns))
    for err in errors:
        path = Path(err.filename) if err.filename else source
        yield Entry(names.of(path, "/"), path, None, None,
                    error=describe("folder_unreadable", err))
