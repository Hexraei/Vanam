"""Import batch status, the partial-batch banner, and acknowledgement."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from vanam.backup import SecondCopyStatus, second_copy_status
from vanam.db.repo import audit, transaction
from vanam.project import Project
from vanam.timeutil import now_utc

ACK_ROLES = ("range_officer", "admin")
NEEDS_ACK = ("partial", "interrupted")


# Only a finished import, or an unfinished one that somebody has acknowledged, may be counted in
# a report or an export (D-075). `b` is import_batch.
REPORTABLE_SQL = "(b.status = 'complete' OR b.acknowledged_at IS NOT NULL)"
# True for an event (`e`) with no capture from an import that is not reportable.
EVENT_REPORTABLE_SQL = f"""NOT EXISTS (
    SELECT 1 FROM event_capture ec JOIN capture c ON c.id = ec.capture_id
    JOIN import_batch b ON b.id = c.batch_id WHERE ec.event_id = e.id AND NOT {REPORTABLE_SQL})"""


class BatchError(Exception):
    pass


@dataclass(frozen=True)
class BatchSummary:
    id: int
    started_at: str
    source_label: str | None
    source_path: str | None
    camera: str | None
    status: str
    counts: dict[str, int]
    acknowledged_by: str | None
    second_copy: SecondCopyStatus

    @property
    def needs_acknowledgement(self) -> bool:
        """Partial data is excluded from reports until a user acknowledges it."""
        return self.status in NEEDS_ACK and self.acknowledged_by is None


def list_batches(conn: sqlite3.Connection) -> list[BatchSummary]:
    out = []
    rows = conn.execute(
        "SELECT b.*, cam.code AS camera_code, u.name AS ack_name FROM import_batch b "
        "LEFT JOIN camera cam ON cam.id=b.camera_id "
        "LEFT JOIN app_user u ON u.id=b.acknowledged_partial_by ORDER BY b.id").fetchall()
    for b in rows:
        counts = {r[0]: r[1] for r in conn.execute(
            "SELECT state, count(*) FROM ingest_file WHERE batch_id=? GROUP BY state", (b["id"],))}
        out.append(BatchSummary(
            id=b["id"], started_at=b["started_at"], source_label=b["source_label"],
            source_path=b["source_path"], camera=b["camera_code"], status=b["status"],
            counts=counts, acknowledged_by=b["ack_name"],
            second_copy=second_copy_status(conn, b["id"])))
    return out


def report_notes(conn: sqlite3.Connection, grouping_run_id: int) -> list[str]:
    """What a report must say about imports that did not finish."""
    notes = []
    for b in conn.execute(
            f"""SELECT b.id, b.status, b.source_label, {REPORTABLE_SQL} AS counted,
                   (SELECT count(DISTINCT e.id) FROM event e
                    JOIN event_capture ec ON ec.event_id = e.id
                    JOIN capture c ON c.id = ec.capture_id
                    WHERE c.batch_id = b.id AND e.grouping_run_id = ?) AS events
                FROM import_batch b WHERE b.status <> 'complete' ORDER BY b.id""",
            (grouping_run_id,)):
        name = f"import {b['id']}" + (f" ({b['source_label']})" if b["source_label"] else "")
        if b["counted"]:
            notes.append(f"{name} was acknowledged as {b['status']}: it is counted, but some of "
                         "its files were never imported")
        else:
            notes.append(f"{name} is {b['status']} and not acknowledged: {b['events']} event(s) "
                         "with its photos are left out. Finish the import, or a range officer or "
                         f"admin can acknowledge it (vanam batch ack {b['id']} --user <name>)")
    return notes


def acknowledge_batch(project: Project, batch_id: int, user_id: int, actor: str,
                      note: str | None = None) -> None:
    """Every check is made inside the transaction: an import that was resumed, or acknowledged by
    somebody else, a moment ago is not acknowledged here."""
    conn = project.conn
    with transaction(conn):
        batch = conn.execute("SELECT * FROM import_batch WHERE id=?", (batch_id,)).fetchone()
        if batch is None:
            raise BatchError(f"no batch {batch_id}")
        if batch["status"] not in NEEDS_ACK:
            raise BatchError(f"batch {batch_id} is {batch['status']}; only partial or interrupted "
                             "batches are acknowledged")
        if batch["acknowledged_at"]:
            raise BatchError(f"batch {batch_id} was already acknowledged")
        role = conn.execute("SELECT role FROM app_user WHERE id=?", (user_id,)).fetchone()
        if role is None or role[0] not in ACK_ROLES:
            raise BatchError("only a range_officer or admin may acknowledge a partial batch")
        at = now_utc()
        conn.execute("UPDATE import_batch SET acknowledged_partial_by=?, acknowledged_at=? "
                     "WHERE id=?", (user_id, at, batch_id))
        audit(conn, actor, "batch_acknowledged", "import_batch", batch_id,
              before={"status": batch["status"], "acknowledged_at": None},
              after={"acknowledged_by": user_id, "acknowledged_at": at, "note": note})
