"""Low-level file placement under originals/. Only temp files are ever deleted by Vanam."""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

from vanam.ingest.hash import CHUNK

TMP_SUFFIX = ".tmp"


def content_relpath(sha: str, ext: str) -> str:
    """originals/<sha[0:2]>/<sha><ext>, as a POSIX path relative to the project root."""
    return f"originals/{sha[:2]}/{sha}{ext.lower()}"


def temp_path_for(dest: Path) -> Path:
    """Unique temp file in the destination's own directory (same filesystem, atomic rename)."""
    return dest.parent / f".{dest.name}.{os.getpid()}{TMP_SUFFIX}"


def parse_temp_name(name: str) -> str | None:
    """'.<sha><ext>.<pid>.tmp' -> '<sha><ext>' (the final content name), or None."""
    if not (name.startswith(".") and name.endswith(TMP_SUFFIX)):
        return None
    core = name[1 : -len(TMP_SUFFIX)]
    final, _, pid = core.rpartition(".")
    if not final or not pid.isdigit() or len(final) < 64:
        return None
    return final


def copy_to_temp(src: Path, tmp: Path) -> None:
    """Stream-copy src to tmp and fsync. Raises OSError on failure."""
    tmp.parent.mkdir(parents=True, exist_ok=True)
    with open(src, "rb") as fin, open(tmp, "wb") as fout:
        shutil.copyfileobj(fin, fout, CHUNK)
        fout.flush()
        os.fsync(fout.fileno())


def fsync_dir(path: Path) -> None:
    """Persist a rename on POSIX. Windows cannot open directories for fsync; NTFS journals it."""
    if os.name != "posix":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def make_read_only(path: Path) -> None:
    os.chmod(path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)


def remove_temp(tmp: Path) -> None:
    """Delete a temp file. Refuses anything that is not a Vanam temp file."""
    if parse_temp_name(tmp.name) is None:
        raise ValueError(f"refusing to delete non-temp file {tmp}")
    try:
        tmp.unlink()
    except FileNotFoundError:
        pass
