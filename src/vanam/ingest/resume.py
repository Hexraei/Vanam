"""Crash recovery: stale batches, stray temp files and content files with no media row."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from vanam.db.repo import audit, transaction
from vanam.ingest import copy
from vanam.ingest.hash import sha256_file
from vanam.ingest.scan import Entry
from vanam.project import Project
from vanam.timeutil import now_utc

DONE_STATES = ("copied_verified", "duplicate", "skipped_type")


@dataclass
class RecoveryReport:
    interrupted_batches: list[int] = field(default_factory=list)
    temps_adopted: list[str] = field(default_factory=list)
    temps_deleted: list[str] = field(default_factory=list)
    orphans_verified: list[str] = field(default_factory=list)
    quarantined: list[str] = field(default_factory=list)


def mark_stale_batches(project: Project, actor: str, report: RecoveryReport) -> None:
    """Call only while holding the ingest lock: any 'running' batch is from a dead process."""
    conn = project.conn
    stale = [r[0] for r in conn.execute("SELECT id FROM import_batch WHERE status='running'")]
    with transaction(conn):
        for bid in stale:
            conn.execute("UPDATE import_batch SET status='interrupted' WHERE id=?", (bid,))
            audit(conn, actor, "batch_interrupted", "import_batch", bid,
                  before={"status": "running"}, after={"status": "interrupted"})
            report.interrupted_batches.append(bid)
        conn.execute("UPDATE job SET state='failed', error='process ended unexpectedly', "
                     "finished_at=? WHERE kind='ingest' AND state='running'", (now_utc(),))


def quarantine_file(project: Project, path: Path, reason: str, actor: str) -> Path:
    """Move a suspect file out of originals/ (never delete). Returns the new location."""
    project.quarantine.mkdir(exist_ok=True)
    target = project.quarantine / f"{path.name}.{os.getpid()}.{now_utc().replace(':', '')}"
    os.replace(path, target)
    with transaction(project.conn) as conn:
        audit(conn, actor, "file_quarantined", "file", None,
              before={"path": path.relative_to(project.root).as_posix()},
              after={"path": target.relative_to(project.root).as_posix(), "reason": reason})
    return target


def recover_originals(project: Project, actor: str, report: RecoveryReport) -> None:
    """Re-verify leftovers from a crash. Nothing partial is ever treated as complete."""
    known = {r[0] for r in project.conn.execute("SELECT stored_relpath FROM media")}
    for path in sorted(project.originals.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(project.root).as_posix()
        final = copy.parse_temp_name(path.name)
        if final is not None:
            dest = path.parent / final
            if not dest.exists() and sha256_file(path) == final[:64]:
                os.rename(path, dest)            # complete, verified copy: adopt it
                copy.make_read_only(dest)
                report.temps_adopted.append(rel)
                report.orphans_verified.append(dest.relative_to(project.root).as_posix())
            else:
                copy.remove_temp(path)           # incomplete or redundant temp file
                report.temps_deleted.append(rel)
            continue
        if rel in known:
            continue
        if sha256_file(path) == path.name[:64]:
            report.orphans_verified.append(rel)  # reused when ingest reaches its source file
        else:
            quarantine_file(project, path, "content does not match its name", actor)
            report.quarantined.append(rel)


def find_resumable_batch(project: Project, source_path: str, entries: Mapping[str, Entry],
                         camera_id: int | None) -> int | None:
    """The newest unfinished, unacknowledged batch from this path that is still the same card.

    A drive letter says nothing about the card in it, and cameras reuse file names, so a batch is
    resumed only when what it recorded is still on the source (D-070). A batch that recorded no
    file proves nothing: it is reused only for the camera asked for, so none is inherited.
    """
    rows = project.conn.execute(
        "SELECT id, camera_id FROM import_batch WHERE source_path=? AND status IN "
        "('interrupted','partial') AND acknowledged_at IS NULL ORDER BY id DESC",
        (source_path,)).fetchall()
    unproven = None
    for row in rows:
        same = same_card(project.conn, int(row["id"]), entries)
        if same:
            return int(row["id"])
        if same is None and unproven is None and row["camera_id"] == camera_id:
            unproven = int(row["id"])
    return unproven


def same_card(conn: sqlite3.Connection, batch_id: int,
              entries: Mapping[str, Entry]) -> bool | None:
    """Is the source just scanned the card this batch was reading? Every finished file must be
    there with its recorded size and time, and at least one photo or video must be (files Vanam
    skips can be alike on every card). None when the batch recorded nothing to compare."""
    def unchanged(r: sqlite3.Row) -> bool:
        e = entries.get(r["source_relpath"])
        return e is not None and (e.size, e.mtime_ns) == (r["src_size"], r["src_mtime_ns"])

    rows = conn.execute("SELECT source_relpath, src_size, src_mtime_ns, state FROM ingest_file "
                        "WHERE batch_id=? AND src_size IS NOT NULL", (batch_id,)).fetchall()
    if not all(unchanged(r) for r in rows if r["state"] in DONE_STATES):
        return False
    media = [r for r in rows if r["state"] != "skipped_type"]
    return any(unchanged(r) for r in media) if media else None
