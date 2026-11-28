"""Crash recovery: stale batches, stray temp files and content files with no media row."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from vanam.db.repo import audit, transaction
from vanam.ingest import copy
from vanam.ingest.hash import sha256_file
from vanam.project import Project
from vanam.timeutil import now_utc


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


def find_resumable_batch(project: Project, source_path: str) -> int | None:
    row = project.conn.execute(
        "SELECT id FROM import_batch WHERE source_path=? AND status IN ('interrupted','partial') "
        "AND acknowledged_at IS NULL ORDER BY id DESC LIMIT 1", (source_path,)).fetchone()
    return None if row is None else int(row[0])
