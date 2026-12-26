"""Verified second copies of originals (and database snapshots) on another disk.

A copy counts only after it is re-hashed at the target. Existing files at the target are
never overwritten; only Vanam's own temp files are removed. Nothing is written through a link:
a second copy has to be on the disk the person chose (D-080).
"""

from __future__ import annotations

import os
import sqlite3
import stat
from dataclasses import dataclass, field
from pathlib import Path

from vanam.db.repo import audit, transaction
from vanam.ingest import copy
from vanam.ingest.faults import is_disk_full
from vanam.ingest.hash import sha256_file
from vanam.ingest.paths import is_link, is_within
from vanam.project import Project
from vanam.textsafe import storable
from vanam.timeutil import now_utc

# Fixed reasons a file or a whole second copy was not made. Stored as "<code>: <sentence>".
FAILURES = {
    "target_link": "a folder on the target is a link; nothing was written through it",
    "target_gone": "the target folder is no longer there",
    "target_full": "the target disk is full",
    "target_overlaps": "the target is inside the project folder",
    "different_file": "a different file already exists at the target; not overwritten",
    "hash_mismatch": "the copy did not match the original and was removed",
    "copy_failed": "the file could not be copied",
}

# The latest attempt per file and target decides: a disk that was emptied or replaced and could
# not be filled again must not keep counting. Use with `backup_copy b`.
VERIFIED_NOW = ("b.state='verified' AND NOT EXISTS (SELECT 1 FROM backup_copy later WHERE "
                "later.media_id=b.media_id AND later.target_root=b.target_root "
                "AND later.id>b.id)")


class BackupError(Exception):
    """The second copy cannot be made at all. ``code`` is a key of FAILURES."""

    def __init__(self, code: str) -> None:
        super().__init__(FAILURES[code])
        self.code = code


@dataclass
class BackupReport:
    target: Path
    verified: int = 0
    already_verified: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)   # (relpath, "code: sentence")
    db_snapshot: Path | None = None

    @property
    def failure_codes(self) -> set[str]:
        return {error.split(":", 1)[0] for _, error in self.failed}


@dataclass(frozen=True)
class SecondCopyStatus:
    verified: int
    total: int

    @property
    def complete(self) -> bool:
        return self.total > 0 and self.verified == self.total


def _checked_root(project: Project, target: Path) -> Path:
    """The real target folder, created if needed. Refuses one that lies in the project."""
    root = target.resolve()
    if is_within(root, project.root.resolve()):
        raise BackupError("target_overlaps")
    root.mkdir(parents=True, exist_ok=True)
    return root


def _placement_fault(root: Path, device: int, dest: Path) -> str | None:
    """Why dest must not be written, or None. No part of the way from root to dest may be a
    link, and root must still be the folder, on the disk, that this run started with."""
    try:
        if os.path.realpath(root) != str(root) or not root.is_dir() \
                or os.stat(root).st_dev != device:
            return "target_gone"
        step = root
        for part in dest.relative_to(root).parts:
            step = step / part
            if is_link(step):
                return "target_link"
        if not is_within(Path(os.path.realpath(dest)), root):
            return "target_link"
    except (OSError, ValueError):
        return "target_gone"
    return None


def _still_there(dest: Path, size: int) -> bool:
    """A copy verified earlier is on this target now, with the right size (not a re-hash)."""
    try:
        st = os.lstat(dest)
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and st.st_size == size


def backup_media(project: Project, target: str | Path, batch_id: int | None = None,
                 actor: str = "cli") -> BackupReport:
    """Copy and hash-verify originals (all, or those captured in one batch) under target.

    Raises BackupError when the target cannot be used at all, OSError when it cannot be created.
    """
    root = _checked_root(project, Path(target))
    device = os.stat(root).st_dev
    key = storable(str(root))
    report = BackupReport(target=root)
    conn = project.conn
    if batch_id is None:
        rows = conn.execute("SELECT id, sha256, stored_relpath, size_bytes FROM media ORDER BY id")
    else:
        rows = conn.execute("SELECT DISTINCT m.id, m.sha256, m.stored_relpath, m.size_bytes "
                            "FROM media m JOIN ingest_file f ON f.media_id=m.id "
                            "WHERE f.batch_id=? ORDER BY m.id", (batch_id,))
    for media_id, sha, rel, size in rows.fetchall():
        dest = root / rel
        code = _placement_fault(root, device, dest)
        if code is None:
            done = conn.execute(
                "SELECT 1 FROM backup_copy b WHERE b.media_id=? AND b.target_root=? AND "
                + VERIFIED_NOW, (media_id, key)).fetchone()
            if done and _still_there(dest, size):
                report.already_verified += 1
                continue
            code = _copy_one(project.root / rel, dest, sha, root, device)
        error = f"{code}: {FAILURES[code]}" if code else None
        with transaction(conn):
            conn.execute("INSERT INTO backup_copy(media_id, target_root, target_relpath, state, "
                         "error, at) VALUES (?, ?, ?, ?, ?, ?)",
                         (media_id, key, rel, "failed" if error else "verified", error,
                          now_utc()))
        if error:
            report.failed.append((rel, error))
        else:
            report.verified += 1
    with transaction(conn):
        audit(conn, actor, "backup_run", "backup", batch_id,
              after={"target": key, "verified": report.verified,
                     "already_verified": report.already_verified,
                     "failed": len(report.failed)})
    return report


def _copy_one(src: Path, dest: Path, sha: str, root: Path, device: int) -> str | None:
    """Returns None on a verified copy, else a key of FAILURES."""
    if dest.exists():
        try:
            if sha256_file(dest) == sha:
                copy.make_read_only(dest)
                return None
        except OSError:
            return "copy_failed"
        return "different_file"
    tmp = copy.temp_path_for(dest)
    try:
        copy.copy_to_temp(src, tmp)
        code = None if sha256_file(tmp) == sha else "hash_mismatch"
        # Again, right before the copy gets its name: the folders were made a moment ago.
        code = code or _placement_fault(root, device, dest)
        if code is None:
            os.rename(tmp, dest)
            copy.fsync_dir(dest.parent)
            copy.make_read_only(dest)
            return None
    except OSError as e:
        code = "target_full" if is_disk_full(e) else \
            "copy_failed" if root.is_dir() else "target_gone"
    try:
        copy.remove_temp(tmp)
    except OSError:
        pass                    # the disk is gone or refuses; the temp file is never counted
    return code


def backup_project(project: Project, target: str | Path, actor: str = "cli") -> BackupReport:
    """All originals plus a consistent snapshot of the database (SQLite online backup)."""
    report = backup_media(project, target, actor=actor)
    snap_dir = report.target / "db"
    code = _placement_fault(report.target, os.stat(report.target).st_dev, snap_dir)
    if code is not None:
        raise BackupError(code)
    snap_dir.mkdir(parents=True, exist_ok=True)
    stamp = now_utc().replace(":", "").replace("+0000", "Z")
    snap_path = snap_dir / f"vanam-{stamp}.sqlite"
    dst = sqlite3.connect(snap_path)
    try:
        project.conn.backup(dst)
    finally:
        dst.close()
    report.db_snapshot = snap_path
    return report


def second_copy_status(conn: sqlite3.Connection, batch_id: int) -> SecondCopyStatus:
    """How many of the batch's files (by content, including content already stored by earlier
    batches) have a verified copy on at least one other disk."""
    total, verified = conn.execute(
        "SELECT count(DISTINCT m.id), count(DISTINCT b.media_id) FROM media m "
        "JOIN ingest_file f ON f.media_id=m.id "
        f"LEFT JOIN backup_copy b ON b.media_id=m.id AND {VERIFIED_NOW} "
        "WHERE f.batch_id=?", (batch_id,)).fetchone()
    return SecondCopyStatus(verified=int(verified), total=int(total))
