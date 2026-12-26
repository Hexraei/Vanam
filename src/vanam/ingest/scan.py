"""Recursive scan of a source card."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from vanam.ingest.faults import describe
from vanam.ingest.paths import is_link
from vanam.textsafe import storable


@dataclass(frozen=True)
class Entry:
    relpath: str              # POSIX-style, relative to the source root, always storable text
    path: Path
    size: int | None
    mtime_ns: int | None
    error: str | None = None  # set when the entry could not be read (a code, never a path)
    is_link: bool = False     # symlink, junction or other reparse point; never followed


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


def _entry(rel: str, path: Path) -> Entry:
    link = is_link(path)
    try:
        st = os.lstat(path) if link else path.stat()
    except (OSError, ValueError) as e:
        return Entry(rel, path, None, None, error=describe("source_unreadable", e), is_link=link)
    return Entry(rel, path, int64(st.st_size), int64(st.st_mtime_ns), is_link=link)


def scan(source: Path) -> Iterator[Entry]:
    """Every file under source, in a stable order. Symlinks, junctions and other reparse points
    (files or folders) are reported as link entries, never followed. A folder that cannot be
    listed is reported as "<folder>/" with an error."""
    names = _Names(source)
    errors: list[OSError] = []
    for dirpath, dirnames, filenames in os.walk(source, onerror=errors.append,
                                                followlinks=False):
        dirnames.sort()
        # os.walk goes into Windows junctions even with followlinks=False (Python 3.11).
        for name in [d for d in dirnames if is_link(Path(dirpath) / d)]:
            dirnames.remove(name)
            path = Path(dirpath) / name
            yield _entry(names.of(path, "/"), path)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            yield _entry(names.of(path), path)
    for err in errors:
        path = Path(err.filename) if err.filename else source
        yield Entry(names.of(path, "/"), path, None, None,
                    error=describe("folder_unreadable", err))
