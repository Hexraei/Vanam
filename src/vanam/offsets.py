"""Clock-drift offsets (docs/CONTEXT.md section 10 step 2).

An operator enters an offset for one camera (optionally limited to a batch and a time range),
sees a before/after preview, and explicitly confirms it with a reason. Raw values
(`captured_raw`, `captured_utc`) are never overwritten; only `captured_corrected_utc` and
`clock_offset_id` are set. An offset applies to exactly the captures shown in its preview.
Offsets never stack: a capture has at most one, and changing it means a replacement that
supersedes the old row. Vanam only suggests drift; it never applies an offset on its own.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta

from vanam.db.repo import audit, transaction
from vanam.project import Project
from vanam.timeutil import now_utc

MAX_SAMPLES = 6


class OffsetError(Exception):
    pass


@dataclass(frozen=True)
class OffsetSample:
    capture_id: int
    relpath: str | None
    quality: str
    before_utc: str
    after_utc: str


@dataclass(frozen=True)
class OffsetPlan:
    camera_id: int
    camera_code: str
    offset_seconds: int
    batch_id: int | None
    applies_from: str | None
    applies_to: str | None
    replaces: int | None
    capture_ids: tuple[int, ...]
    samples: tuple[OffsetSample, ...]
    conflicts: dict[int, int] = field(default_factory=dict)   # active offset id -> captures
    skipped_unknown: int = 0                                  # in scope but no time at all
    fallback_count: int = 0                                   # fs_fallback times included


@dataclass(frozen=True)
class DriftSuggestion:
    camera: str
    implausible: int
    earliest: str
    latest: str
    reason: str


def shift(utc_iso: str, seconds: int) -> str:
    return (datetime.fromisoformat(utc_iso) + timedelta(seconds=seconds)).isoformat(
        timespec="seconds")


def offset_from_clock_reading(camera_shows: datetime, actual: datetime) -> int:
    """Offset (seconds) that turns what the camera clock showed into the real time."""
    return int((actual - camera_shows).total_seconds())


def _camera(conn: sqlite3.Connection, code: str) -> int:
    row = conn.execute("SELECT id FROM camera WHERE code=?", (code,)).fetchone()
    if row is None:
        raise OffsetError(f"unknown camera {code!r}")
    return int(row[0])


def _build(conn: sqlite3.Connection, rows: list[sqlite3.Row], *, camera_id: int,
           offset_seconds: int, batch_id: int | None, applies_from: str | None,
           applies_to: str | None, replaces: int | None, skipped_unknown: int) -> OffsetPlan:
    code = conn.execute("SELECT code FROM camera WHERE id=?", (camera_id,)).fetchone()[0]
    rows = sorted(rows, key=lambda r: (r["captured_utc"], r["id"]))
    picks = rows if len(rows) <= MAX_SAMPLES else rows[:3] + rows[-3:]
    samples = tuple(OffsetSample(r["id"], r["original_relpath"], r["timestamp_quality"],
                                 r["captured_utc"], shift(r["captured_utc"], offset_seconds))
                    for r in picks)
    conflicts: Counter[int] = Counter()
    if replaces is None:
        conflicts.update(r["clock_offset_id"] for r in rows if r["clock_offset_id"] is not None)
    return OffsetPlan(
        camera_id=camera_id, camera_code=code, offset_seconds=offset_seconds,
        batch_id=batch_id, applies_from=applies_from, applies_to=applies_to, replaces=replaces,
        capture_ids=tuple(r["id"] for r in rows), samples=samples, conflicts=dict(conflicts),
        skipped_unknown=skipped_unknown,
        fallback_count=sum(r["timestamp_quality"] == "fs_fallback" for r in rows))


def plan_offset(project: Project, camera: str, offset_seconds: int, *,
                batch_id: int | None = None, applies_from: str | None = None,
                applies_to: str | None = None) -> OffsetPlan:
    """Preview a new offset. Changes nothing. Range bounds are UTC ISO strings, inclusive,
    compared with the uncorrected capture time (the camera's own clock)."""
    conn = project.conn
    camera_id = _camera(conn, camera)
    lo = datetime.fromisoformat(applies_from) if applies_from else None
    hi = datetime.fromisoformat(applies_to) if applies_to else None
    sql = ("SELECT id, original_relpath, captured_utc, timestamp_quality, clock_offset_id "
           "FROM capture WHERE camera_id=?")
    args: tuple[int, ...] = (camera_id,)
    if batch_id is not None:
        sql += " AND batch_id=?"
        args += (batch_id,)
    rows, unknown = [], 0
    for r in conn.execute(sql, args):
        if r["captured_utc"] is None:
            unknown += 1
            continue
        t = datetime.fromisoformat(r["captured_utc"])
        if (lo is None or t >= lo) and (hi is None or t <= hi):
            rows.append(r)
    return _build(conn, rows, camera_id=camera_id, offset_seconds=offset_seconds,
                  batch_id=batch_id, applies_from=applies_from, applies_to=applies_to,
                  replaces=None, skipped_unknown=unknown)


def plan_replacement(project: Project, offset_id: int, offset_seconds: int) -> OffsetPlan:
    """Preview replacing an active offset: same captures, new value."""
    conn = project.conn
    old = conn.execute("SELECT * FROM clock_offset WHERE id=?", (offset_id,)).fetchone()
    if old is None:
        raise OffsetError(f"no clock offset {offset_id}")
    if old["superseded_by"] is not None:
        raise OffsetError(f"offset {offset_id} was already superseded by "
                          f"{old['superseded_by']}; replace that one instead")
    rows = conn.execute("SELECT id, original_relpath, captured_utc, timestamp_quality, "
                        "clock_offset_id FROM capture WHERE clock_offset_id=?",
                        (offset_id,)).fetchall()
    return _build(conn, list(rows), camera_id=old["camera_id"], offset_seconds=offset_seconds,
                  batch_id=old["batch_id"], applies_from=old["applies_from"],
                  applies_to=old["applies_to"], replaces=offset_id, skipped_unknown=0)


def _replan(project: Project, plan: OffsetPlan) -> OffsetPlan:
    if plan.replaces is not None:
        return plan_replacement(project, plan.replaces, plan.offset_seconds)
    return plan_offset(project, plan.camera_code, plan.offset_seconds, batch_id=plan.batch_id,
                       applies_from=plan.applies_from, applies_to=plan.applies_to)


def confirm_offset(project: Project, plan: OffsetPlan, *, reason: str, user_id: int,
                   actor: str) -> int:
    """Apply a previewed offset after the operator's explicit confirmation."""
    conn = project.conn
    if not reason.strip():
        raise OffsetError("a reason is required (for example how the real time was checked)")
    if conn.execute("SELECT 1 FROM app_user WHERE id=?", (user_id,)).fetchone() is None:
        raise OffsetError("offsets must be confirmed by a registered user")
    if plan.conflicts:
        ids = ", ".join(str(i) for i in sorted(plan.conflicts))
        raise OffsetError(f"some captures already have a confirmed offset ({ids}); use "
                          "'vanam offset replace <id>' instead of stacking offsets")
    current = _replan(project, plan)
    if current.capture_ids != plan.capture_ids or current.conflicts != plan.conflicts:
        raise OffsetError("the captures in scope changed since the preview; preview again")
    if not plan.capture_ids:
        raise OffsetError("no captures with a known time are in scope; nothing to apply")

    with transaction(conn):
        at = now_utc()
        oid = conn.execute(
            "INSERT INTO clock_offset(camera_id, batch_id, offset_seconds, reason, confirmed_by, "
            "confirmed_at, applies_from, applies_to) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (plan.camera_id, plan.batch_id, plan.offset_seconds, reason.strip(), user_id, at,
             plan.applies_from, plan.applies_to)).lastrowid
        assert oid is not None
        for cid in plan.capture_ids:
            utc = conn.execute("SELECT captured_utc FROM capture WHERE id=?", (cid,)).fetchone()[0]
            conn.execute("UPDATE capture SET clock_offset_id=?, captured_corrected_utc=? "
                         "WHERE id=?", (oid, shift(utc, plan.offset_seconds), cid))
        if plan.replaces is not None:
            conn.execute("UPDATE clock_offset SET superseded_by=? WHERE id=?",
                         (oid, plan.replaces))
        audit(conn, actor, "clock_offset_confirmed", "clock_offset", oid,
              before={"replaces": plan.replaces},
              after={"camera": plan.camera_code, "offset_seconds": plan.offset_seconds,
                     "batch_id": plan.batch_id, "applies_from": plan.applies_from,
                     "applies_to": plan.applies_to, "reason": reason.strip(),
                     "confirmed_by": user_id, "capture_ids": list(plan.capture_ids)})
    return oid


def list_offsets(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT o.*, cam.code AS camera_code, u.name AS user_name, "
        "(SELECT count(*) FROM capture c WHERE c.clock_offset_id=o.id) AS captures "
        "FROM clock_offset o JOIN camera cam ON cam.id=o.camera_id "
        "JOIN app_user u ON u.id=o.confirmed_by ORDER BY o.id").fetchall()


def suggest_offsets(project: Project) -> list[DriftSuggestion]:
    """Cameras whose capture dates look impossible (likely a clock reset). Changes nothing."""
    earliest = datetime.combine(project.config.earliest_plausible, time(), UTC)
    latest = datetime.now(UTC) + timedelta(days=1)
    by_camera: dict[str, list[str]] = {}
    for code, utc in project.conn.execute(
            "SELECT coalesce(cam.code, '(no camera)'), c.captured_utc FROM capture c "
            "LEFT JOIN camera cam ON cam.id=c.camera_id WHERE c.captured_utc IS NOT NULL"):
        t = datetime.fromisoformat(utc)
        if t < earliest or t > latest:
            by_camera.setdefault(code, []).append(utc)
    out = []
    for code, times in sorted(by_camera.items()):
        lo, hi = min(times), max(times)
        out.append(DriftSuggestion(
            camera=code, implausible=len(times), earliest=lo, latest=hi,
            reason=(f"{len(times)} capture(s) dated outside "
                    f"{project.config.earliest_plausible.isoformat()} .. today "
                    f"(from {lo[:10]} to {hi[:10]}); the camera clock may have been reset. "
                    "Check the real time and use 'vanam offset set' if needed.")))
    return out
