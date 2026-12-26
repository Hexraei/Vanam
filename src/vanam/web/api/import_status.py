"""ImportStatus of one import, from the database alone (D-081).

Nothing here returns a stored file path, an `error` column or a project path: problems carry a
fixed code and the card-relative path only.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from vanam.backup import FAILURES, VERIFIED_NOW, second_copy_status
from vanam.batches import NEEDS_ACK
from vanam.ingest.faults import DISK_FULL, ORIGINAL_CHANGED, ORIGINAL_MISSING
from vanam.jobs import active_for_batch
from vanam.verify import latest_verify_run
from vanam.web.api.schemas import (
    CrossCamera,
    ImportStatus,
    Problem,
    RecheckSummary,
    SecondCopy,
    TimeQualitySummary,
)

PROBLEM_CAP = 200
CROSS_CAMERA_CAP = 50
_PROBLEM_WHERE = ("(state IN ('copy_failed','hash_mismatch','source_changed','source_unreadable')"
                  " OR (state='skipped_type' AND error IS NOT NULL))")
# Stored errors that say more than the state. Only these fixed words are ever passed on.
_EXACT_CODES = {DISK_FULL, ORIGINAL_MISSING, ORIGINAL_CHANGED}


def _problem_code(state: str, error: str | None) -> str:
    word = (error or "").split(" (", 1)[0]
    if word in _EXACT_CODES:
        return word
    return "link_not_followed" if state == "skipped_type" else state


def _progress(job: sqlite3.Row) -> dict:
    return json.loads(job["progress_json"] or "null") or {}


def _latest_job(conn: sqlite3.Connection, batch_id: int, kind: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM job WHERE batch_id=? AND kind=? ORDER BY id DESC LIMIT 1",
                        (batch_id, kind)).fetchone()


def _second_copy(conn: sqlite3.Connection, batch_id: int, busy: bool) -> SecondCopy:
    """No reason is given while the import is worked on: its second copy is not decided yet."""
    status = second_copy_status(conn, batch_id)
    out = SecondCopy(verified=status.verified, total=status.total, target_label=None,
                     skipped_reason=None)
    if status.verified:
        root = conn.execute(
            "SELECT b.target_root FROM ingest_file f JOIN backup_copy b ON b.media_id=f.media_id "
            f"AND {VERIFIED_NOW} WHERE f.batch_id=? ORDER BY b.id DESC LIMIT 1",
            (batch_id,)).fetchone()[0]
        out.target_label = Path(root).name or root
    if status.total and not status.complete and not busy:
        out.skipped_reason = _skipped_reason(conn, batch_id)
    return out


def _skipped_reason(conn: sqlite3.Connection, batch_id: int) -> str:
    job = _latest_job(conn, batch_id, "backup")
    if job is not None and job["state"] == "failed":
        code = job["error"]
    else:       # copies tried from the command line leave no job, only failed files
        row = conn.execute(
            "SELECT b.error FROM ingest_file f JOIN backup_copy b ON b.media_id=f.media_id "
            "WHERE f.batch_id=? AND b.state='failed' AND NOT EXISTS (SELECT 1 FROM backup_copy n "
            "WHERE n.media_id=b.media_id AND n.target_root=b.target_root AND n.id>b.id) "
            "ORDER BY b.id DESC LIMIT 1", (batch_id,)).fetchone()
        if row is None:
            return "not_requested"
        code = (row[0] or "").split(":", 1)[0]
    return code if code in FAILURES and code.startswith("target_") else "copy_failed"


def _last_error_code(conn: sqlite3.Connection, batch_id: int, status: str) -> str | None:
    check = _latest_job(conn, batch_id, "recheck")
    if check is not None and check["state"] == "failed":
        return "unexpected"
    job = _latest_job(conn, batch_id, "prepare")
    if job is not None and job["state"] == "failed":
        code = _progress(job).get("error_code")
        if code is not None:
            return code
    if status != "interrupted":
        return None
    return "stopped" if job is not None and job["state"] == "cancelled" else "server_stopped"


def build_status(conn: sqlite3.Connection, batch_id: int) -> ImportStatus | None:
    b = conn.execute(
        "SELECT b.*, cam.code AS camera_code FROM import_batch b "
        "LEFT JOIN camera cam ON cam.id=b.camera_id WHERE b.id=?", (batch_id,)).fetchone()
    if b is None:
        return None
    job = active_for_batch(conn, batch_id)
    importing = job is not None and job["kind"] == "prepare"
    kind = phase = None
    if job is not None:
        if importing:
            total_known = "total" in _progress(job).get("steps", {}).get("copy", {})
            kind, phase = "import", "copying" if total_known else "scanning"
        else:
            kind, phase = job["kind"], "second_copy" if job["kind"] == "backup" else "checking"
    # A 'running' row that no job is working on was left by a program that is gone, or belongs to
    # one this server cannot see. It cannot be acknowledged until it is marked interrupted.
    status = "running" if job is not None else (
        "interrupted" if b["status"] == "running" else b["status"])

    counts = {r[0]: r[1] for r in conn.execute(
        "SELECT state, count(*) FROM ingest_file WHERE batch_id=? GROUP BY state", (batch_id,))}
    total = sum(n for s, n in counts.items() if s != "skipped_type")
    problems = [Problem(state=r[1], code=_problem_code(r[1], r[2]), relpath=r[0])
                for r in conn.execute(
        f"SELECT source_relpath, state, error FROM ingest_file WHERE batch_id=? AND "
        f"{_PROBLEM_WHERE} ORDER BY id LIMIT {PROBLEM_CAP}", (batch_id,))]
    problems_total = conn.execute(
        f"SELECT count(*) FROM ingest_file WHERE batch_id=? AND {_PROBLEM_WHERE}",
        (batch_id,)).fetchone()[0]

    current = None
    if phase == "copying":
        current = conn.execute(
            "SELECT source_relpath FROM ingest_file WHERE batch_id=? AND state IN "
            "('seen','hashed') ORDER BY source_relpath LIMIT 1", (batch_id,)).fetchone()

    cross = []
    for r in conn.execute(
            "SELECT a.after_json FROM audit_log a JOIN capture c ON c.id=a.entity_id "
            "WHERE a.action='flag_cross_camera_duplicate' AND a.entity='capture' AND "
            f"c.batch_id=? ORDER BY a.id LIMIT {CROSS_CAMERA_CAP}", (batch_id,)):
        try:
            after = json.loads(r[0])
            cross.append(CrossCamera(relpath=str(after["source_relpath"]),
                                     camera=str(after["other_cameras"][0])))
        except (ValueError, KeyError, IndexError, TypeError):
            continue

    quality = {r[0]: r[1] for r in conn.execute(
        "SELECT timestamp_quality, count(*) FROM capture WHERE batch_id=? "
        "GROUP BY timestamp_quality", (batch_id,))}
    check = latest_verify_run(conn, batch_id)
    recheck = None if check is None else RecheckSummary(
        checked=check["checked"], at=check["finished_at"],
        problems=sum(check[k] for k in ("missing", "changed", "unreadable", "orphans", "temps")))

    return ImportStatus(
        batch_id=batch_id, status=status, kind=kind, phase=phase,  # type: ignore[arg-type]
        stopping=job is not None and job["stop_requested_at"] is not None,
        counts_by_state=counts, total=total,
        done=counts.get("copied_verified", 0) + counts.get("duplicate", 0),
        scanning=phase == "scanning", found_so_far=sum(counts.values()),
        current_file=None if current is None else current[0],
        problems=problems, problems_total=problems_total,
        second_copy=_second_copy(conn, batch_id, job is not None), cross_camera=cross,
        time_quality=TimeQualitySummary(counts=quality),
        needs_acknowledgement=(b["status"] in NEEDS_ACK and b["acknowledged_at"] is None
                               and not importing),
        recheck=recheck, empty=status == "complete" and total == 0,
        source_label=b["source_label"], camera=b["camera_code"], started_at=b["started_at"],
        finished_at=b["finished_at"], can_stop=importing,
        last_error_code=None if job is not None else _last_error_code(conn, batch_id, status))
