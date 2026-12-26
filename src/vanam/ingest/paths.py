"""Link and containment checks used before anything is read from a card or written to a disk."""

from __future__ import annotations

import os
from pathlib import Path

_REPARSE_POINT = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT


def is_link(path: Path) -> bool:
    """A symlink, a Windows junction or any other reparse point. False when it is not there."""
    if os.path.islink(path):
        return True
    try:
        attrs = getattr(os.lstat(path), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attrs & _REPARSE_POINT)


def is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def really_inside(path: Path, root: Path) -> bool:
    """True when path, with every link followed, is still inside root (already resolved)."""
    try:
        return is_within(Path(os.path.realpath(path)), root)
    except (OSError, ValueError):
        return False
