"""Verified second copies of originals (and database snapshots) on another disk.

A copy counts only after it is re-hashed at the target. Existing files at the target are
never overwritten; only Vanam's own temp files are removed.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from vanam.db.repo import audit, transaction
from vanam.ingest import copy
from vanam.ingest.hash import sha256_file
from vanam.project import Project
from vanam.timeutil import now_utc


@dataclass
class BackupReport:
    target: Path
    verified: int = 0
    already_verified: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)   # (relpath, error)
    db_snapshot: Path | None = None


@dataclass(frozen=True)
class SecondCopyStatus:
    verified: int
    total: int

    @property
    def complete(self) -> bool:
        return self.total > 0 and self.verified == self.total


def _target_key(target: Path) -> str:
    return str(target.resolve())


def backup_media(project: Project, target: str | Path, batch_id: int | None = None,
                 actor: str = "cli") -> BackupReport:
    """Copy and hash-verify originals (all, or those captured in one batch) under target."""
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    key = _target_key(target)
    report = BackupReport(target=target.resolve())
    conn = project.conn
    if batch_id is None:
        rows = conn.execute("SELECT id, sha256, stored_relpath FROM media ORDER BY id")
    else:
        rows = conn.execute("SELECT DISTINCT m.id, m.sha256, m.stored_relpath FROM media m "
                            "JOIN ingest_file f ON f.media_id=m.id WHERE f.batch_id=? "
                            "ORDER BY m.id", (batch_id,))
    for media_id, sha, rel in rows.fetchall():
        done = conn.execute("SELECT 1 FROM backup_copy WHERE media_id=? AND target_root=? "
                            "AND state='verified'", (media_id, key)).fetchone()
        if done:
            report.already_verified += 1
            continue
        error = _copy_one(project.root / rel, target / rel, sha)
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


def _copy_one(src: Path, dest: Path, sha: str) -> str | None:
    """Returns None on a verified copy, else an error string."""
    if dest.exists():
        try:
            if sha256_file(dest) == sha:
                copy.make_read_only(dest)
                return None
        except OSError as e:
            return f"existing target file unreadable: {e}"
        return "a different file already exists at the target; not overwritten"
    tmp = copy.temp_path_for(dest)
    try:
        copy.copy_to_temp(src, tmp)
        got = sha256_file(tmp)
        if got != sha:
            copy.remove_temp(tmp)
            return f"copy hashed {got}, expected {sha}"
        os.rename(tmp, dest)
        copy.fsync_dir(dest.parent)
        copy.make_read_only(dest)
    except OSError as e:
        copy.remove_temp(tmp)
        return f"{type(e).__name__}: {e}"
    return None


def backup_project(project: Project, target: str | Path, actor: str = "cli") -> BackupReport:
    """All originals plus a consistent snapshot of the database (SQLite online backup)."""
    target = Path(target)
    report = backup_media(project, target, actor=actor)
    snap_dir = target / "db"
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
        "LEFT JOIN backup_copy b ON b.media_id=m.id AND b.state='verified' "
        "WHERE f.batch_id=?", (batch_id,)).fetchone()
    return SecondCopyStatus(verified=int(verified), total=int(total))
