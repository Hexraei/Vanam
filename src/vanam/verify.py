"""`vanam verify`: re-hash originals against the database. Reports loudly, never repairs."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field

from vanam.db.repo import audit, transaction
from vanam.ingest.copy import parse_temp_name
from vanam.ingest.hash import sha256_file
from vanam.project import Project
from vanam.timeutil import now_utc

DETAILS_CAP_BYTES = 64 * 1024


@dataclass
class VerifyReport:
    checked: int = 0
    missing: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    orphans: list[str] = field(default_factory=list)   # files in originals/ with no media row
    temps: list[str] = field(default_factory=list)     # leftover temp files

    @property
    def ok(self) -> bool:
        return not (self.missing or self.changed or self.unreadable or self.orphans or self.temps)


def verify(project: Project, batch_ids: Sequence[int] | None = None) -> VerifyReport:
    """Check every original (or only those captured in the given batches)."""
    conn = project.conn
    if batch_ids is None:
        media = conn.execute("SELECT sha256, stored_relpath FROM media ORDER BY stored_relpath")
    else:
        marks = ",".join("?" * len(batch_ids))
        media = conn.execute(
            f"SELECT DISTINCT m.sha256, m.stored_relpath FROM media m JOIN ingest_file f "
            f"ON f.media_id=m.id WHERE f.batch_id IN ({marks}) ORDER BY m.stored_relpath",
            tuple(batch_ids))
    report = VerifyReport()
    known: set[str] = set()
    for sha, rel in media.fetchall():
        known.add(rel)
        report.checked += 1
        path = project.root / rel
        if not path.is_file():
            report.missing.append(rel)
            continue
        try:
            if sha256_file(path) != sha:
                report.changed.append(rel)
        except OSError:
            report.unreadable.append(rel)

    if batch_ids is None:
        for path in sorted(project.originals.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(project.root).as_posix()
            if parse_temp_name(path.name) is not None:
                report.temps.append(rel)
            elif rel not in known:
                report.orphans.append(rel)
    return report


def _details_json(report: VerifyReport, scope: str) -> str:
    """Path lists as JSON, at most DETAILS_CAP_BYTES; when cut, mark "truncated": true."""
    lists = {"missing": report.missing, "changed": report.changed,
             "unreadable": report.unreadable, "orphans": report.orphans, "temps": report.temps}
    text = json.dumps({"scope": scope, **lists})
    if len(text.encode()) <= DETAILS_CAP_BYTES:
        return text
    keep = max(len(v) for v in lists.values())
    while True:
        keep //= 2
        cut = {k: v[:keep] for k, v in lists.items()}
        text = json.dumps({"scope": scope, **cut, "truncated": True})
        if len(text.encode()) <= DETAILS_CAP_BYTES:
            return text


def record_verify_run(project: Project, report: VerifyReport, batch_id: int | None,
                      started_at: str, actor: str) -> int:
    """Persist one verification result (counts exact, details capped). Returns the run id.

    batch_id None means a whole-project run (details scope "project"); otherwise one batch's run.
    """
    with transaction(project.conn) as conn:
        run_id = conn.execute(
            "INSERT INTO verify_run(batch_id, started_at, finished_at, checked, missing, changed, "
            "unreadable, orphans, temps, details_json, actor) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (batch_id, started_at, now_utc(), report.checked, len(report.missing),
             len(report.changed), len(report.unreadable), len(report.orphans),
             len(report.temps), _details_json(report, "project" if batch_id is None else "batch"),
             actor)).lastrowid
        assert run_id is not None
        audit(conn, actor, "verify.run", "verify_run", run_id,
              after={"ok": report.ok, "checked": report.checked})
    return run_id


def latest_verify_run(conn: sqlite3.Connection, batch_id: int | None) -> sqlite3.Row | None:
    """Most recent run for a batch, or (batch_id None) the latest whole-project run."""
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM verify_run WHERE batch_id IS ? "
        "AND json_extract(details_json, '$.scope') = ? ORDER BY id DESC LIMIT 1",
        (batch_id, "project" if batch_id is None else "batch")).fetchone()
    return row
