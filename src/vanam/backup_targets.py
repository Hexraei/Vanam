"""Where the web app may write a second copy: [app] backup_roots and their direct child folders.

The browser never sends a path. It sends an opaque id; every resolve lists the live folders again
and matches the id against them. The worker resolves once more right before it writes, so a folder
that was swapped or unplugged in the meantime is not used (D-080).
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from vanam.ingest.paths import is_link, is_within
from vanam.ingest.volume import volume_identity
from vanam.textsafe import storable


class TargetError(Exception):
    """code: unknown_source | overlaps_project | overlaps_source"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Target:
    id: str
    label: str
    path: Path


def target_for(path: Path) -> Target:
    real = path.resolve()
    text = storable(str(real))
    return Target(id=hashlib.sha256(text.encode()).hexdigest()[:20],
                  label=storable(real.name) or text, path=real)


def _overlaps(a: Path, b: Path) -> bool:
    ra, rb = (Path(os.path.normcase(os.path.realpath(p))) for p in (a, b))
    return is_within(ra, rb) or is_within(rb, ra)


def _live(roots: Iterable[Path]) -> list[Target]:
    found: dict[str, Target] = {}
    for root in roots:
        try:
            if is_link(root) or not root.is_dir():
                continue
            real = root.resolve(strict=True)
            folders = [real, *sorted(p for p in real.iterdir() if not is_link(p) and p.is_dir())]
        except OSError:
            continue
        for folder in folders:
            target = target_for(folder)
            found.setdefault(target.id, target)
    return list(found.values())


def list_targets(roots: Iterable[Path], project_root: Path) -> list[Target]:
    return [t for t in _live(roots) if not _overlaps(t.path, project_root)]


def resolve_target(roots: Iterable[Path], project_root: Path, target_id: str,
                   source: Path | None) -> Target:
    """The live folder with this id. ``source``: the folder the import came from, if known."""
    target = next((t for t in _live(roots) if t.id == target_id), None)
    if target is None:
        raise TargetError("unknown_source")
    if _overlaps(target.path, project_root):
        raise TargetError("overlaps_project")
    if source is not None and _overlaps(target.path, source):
        raise TargetError("overlaps_source")
    return target


def batch_origin(conn: sqlite3.Connection, batch_id: int) -> Path | None:
    """The folder a batch was read from, which its second copy must stay clear of. None when it
    is not known, not there any more, or when another disk now has its drive letter."""
    row = conn.execute("SELECT source_path, source_volume FROM import_batch WHERE id=?",
                       (batch_id,)).fetchone()
    if row is None or not row[0] or not os.path.isdir(row[0]):
        return None
    path = Path(row[0])
    if row[1] is not None and volume_identity(path) != row[1]:
        return None
    return path
