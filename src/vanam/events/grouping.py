"""Event grouping: build events from captures (not media) with the configured time gap.

Rules (docs/CONTEXT.md section 10 step 5):
- Per camera, order captures by corrected time, else raw time; a new event starts when the gap
  to the previous capture exceeds events.event_gap_seconds (required config, no silent default).
- Captures from one video belong to one event (union-find over shared video media).
- Captures with unknown timestamps are never grouped: each becomes a singleton event with
  time_unknown=1.
- Captures without a camera are never merged across media: an import batch does not prove a
  single camera (mixed folders, card collections), so each unknown-camera media becomes its own
  event. Only captures sharing one video stay together (D-036, D-037).
- Events belong to a grouping_run. A run with any review action is frozen and never touched;
  regrouping creates a new run and retires the old one. Retired runs keep their events: event
  history is never deleted, reviewed or not (D-036). "Current" always means the active run.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from vanam.db.repo import audit, transaction
from vanam.project import Project
from vanam.timeutil import now_utc


class GroupError(Exception):
    pass


@dataclass
class GroupResult:
    run_id: int
    gap_seconds: int
    events_created: int = 0
    captures_grouped: int = 0
    singletons_time_unknown: int = 0
    video_captures: int = 0
    retired_run_id: int | None = None
    retired_events_kept: int = 0
    warnings: list[str] = field(default_factory=list)


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts).astimezone(UTC)


def _fmt(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[int, int] = {}

    def find(self, x: int) -> int:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def _retire_run(conn: sqlite3.Connection, run_id: int) -> int:
    """Retire an active run. Its events, suggestions and evidence stay in the database as the
    history of that run; nothing is deleted (D-036). Returns the event count for reporting."""
    count = conn.execute("SELECT count(*) FROM event WHERE grouping_run_id=?",
                         (run_id,)).fetchone()[0]
    conn.execute("UPDATE grouping_run SET status='retired' WHERE id=?", (run_id,))
    return count


def group_events(proj: Project, *, actor: str = "cli") -> GroupResult:
    gap = _checked_gap(proj)
    conn = proj.conn
    result = GroupResult(run_id=0, gap_seconds=gap)

    active = conn.execute(
        "SELECT id, has_reviews FROM grouping_run WHERE status='active'").fetchone()
    with transaction(conn):
        if active is not None:
            # Reviewed or not, the old run's events are history, never deleted (D-036).
            result.retired_events_kept = _retire_run(conn, active["id"])
            result.retired_run_id = active["id"]
        cur = conn.execute(
            "INSERT INTO grouping_run(created_at, created_by, scope_batch_id, gap_seconds, "
            "fusion_rule, status) VALUES (?, NULL, NULL, ?, ?, 'active')",
            (now_utc(), gap, proj.config.fusion_rule))
        run_id = cur.lastrowid
        assert run_id is not None
        result.run_id = run_id
        audit(conn, actor, "grouping_run_created", "grouping_run", run_id,
              after={"gap_seconds": gap, "fusion_rule": proj.config.fusion_rule,
                     "retired_run_id": result.retired_run_id})

        captures = conn.execute(
            f"""{_CAPTURE_SELECT} WHERE c.state != 'quarantined'""").fetchall()
        _build_events(conn, run_id, captures, gap, result, coverage="complete")
    return result


_CAPTURE_SELECT = """SELECT c.id, c.camera_id, c.batch_id, c.captured_utc, c.captured_corrected_utc,
                      m.kind, m.duration_s, m.id AS media_id
               FROM capture c JOIN media m ON m.id = c.media_id"""


def _checked_gap(proj: Project) -> int:
    if not proj.config.placeholder_thresholds_accepted:
        raise GroupError(
            "acceptance.placeholder_thresholds_accepted is false in vanam.toml: grouping and "
            "fusion use development placeholder thresholds, which are not validated values. "
            "Re-enable the acknowledgement or calibrate first (Phase 0).")
    gap = proj.config.event_gap_seconds
    if gap is None:
        raise GroupError(
            "events.event_gap_seconds is not set in vanam.toml; grouping has no silent default. "
            "Set it (300 is the labelled development placeholder) and rerun 'vanam group'.")
    return gap


def group_batch(proj: Project, batch_id: int, *, job_id: int | None = None,
                actor: str = "web") -> GroupResult:
    """Group one import batch's own captures into new events of the active run (D-055).

    Only captures of this batch that are not yet in an event of the active run are used, and
    they are grouped among themselves: they never join an existing event, so importing a card
    cannot change any event that already exists, reviewed or not. The run is not retired
    (global regrouping stays the explicit 'vanam group'). New events start with
    analysis_coverage='none' until fusion sets it, so an unfused event is never offered as a
    complete, empty one. One transaction: a crash leaves either all of them or none.
    """
    gap = _checked_gap(proj)
    conn = proj.conn
    result = GroupResult(run_id=0, gap_seconds=gap)
    with transaction(conn):
        active = conn.execute("SELECT id FROM grouping_run WHERE status='active'").fetchone()
        if active is None:
            run_id = conn.execute(
                "INSERT INTO grouping_run(created_at, created_by, scope_batch_id, gap_seconds, "
                "fusion_rule, status) VALUES (?, NULL, ?, ?, ?, 'active')",
                (now_utc(), batch_id, gap, proj.config.fusion_rule)).lastrowid
            assert run_id is not None
            audit(conn, actor, "grouping_run_created", "grouping_run", run_id,
                  after={"gap_seconds": gap, "fusion_rule": proj.config.fusion_rule,
                         "scope_batch_id": batch_id})
        else:
            run_id = int(active["id"])
        result.run_id = run_id
        captures = conn.execute(
            f"""{_CAPTURE_SELECT}
                WHERE c.batch_id = ? AND c.state != 'quarantined' AND NOT EXISTS (
                    SELECT 1 FROM event_capture ec JOIN event e ON e.id = +ec.event_id
                    WHERE ec.capture_id = c.id AND e.grouping_run_id = ?)""",
            (batch_id, run_id)).fetchall()
        created = _build_events(conn, run_id, captures, gap, result, coverage="none")
        now = now_utc()
        conn.executemany(
            "INSERT INTO batch_event(event_id, batch_id, job_id, created_at) VALUES (?, ?, ?, ?)",
            [(eid, batch_id, job_id, now) for eid in created])
        if created:
            audit(conn, actor, "batch_grouped", "import_batch", batch_id,
                  after={"grouping_run_id": run_id, "events_created": len(created),
                         "captures_grouped": result.captures_grouped, "job_id": job_id})
    return result


def _build_events(conn: sqlite3.Connection, run_id: int, captures: list[sqlite3.Row], gap: int,
                  result: GroupResult, *, coverage: str) -> list[int]:
    """Create events in run_id from these captures (rules in the module docstring)."""
    created: list[int] = []
    # Captures from one video belong to one event.
    uf = _UnionFind()
    by_media: dict[int, list[int]] = {}
    for c in captures:
        if c["kind"] == "video":
            by_media.setdefault(c["media_id"], []).append(c["id"])
    for ids in by_media.values():
        for other in ids[1:]:
            uf.union(ids[0], other)
    groups: dict[int, list[sqlite3.Row]] = {}
    for c in captures:
        groups.setdefault(uf.find(c["id"]), []).append(c)

    def capture_time(c: sqlite3.Row) -> str | None:
        return c["captured_corrected_utc"] or c["captured_utc"]

    def known_time(m: sqlite3.Row) -> str:
        t = capture_time(m)
        assert t is not None
        return t

    # Per camera. Captures with no camera never merge across media: each media union group
    # becomes its own event (D-037); only a shared video holds captures together.
    known: dict[tuple, list[dict]] = {}
    unknown: list[list[sqlite3.Row]] = []
    for members in groups.values():
        if any(capture_time(c) is None for c in members):
            unknown.append(members)  # whole union group: one video stays one event
            continue
        representative = members[0]
        first_time = min(known_time(c) for c in members)
        key = (("camera", representative["camera_id"]) if representative["camera_id"]
               is not None else ("media", representative["media_id"]))
        known.setdefault(key, []).append({"members": members, "time": first_time})
    for buck, items in known.items():
        items.sort(key=lambda it: (it["time"], min(m["id"] for m in it["members"])))
        events: list[list[dict]] = []
        for item in items:
            prev_time = None
            if events:
                prev_time = max(known_time(m) for m in events[-1][-1]["members"])
            if prev_time is not None and \
                    (_parse(item["time"]) - _parse(prev_time)).total_seconds() <= gap:
                events[-1].append(item)
            else:
                events.append([item])
        for ev in events:
            members = [m for it in ev for m in it["members"]]
            starts = [_parse(known_time(m)) for m in members]
            end = max(
                start + timedelta(seconds=m["duration_s"])
                if m["kind"] == "video" and m["duration_s"] else start
                for m, start in zip(members, starts, strict=True))
            cam_id = buck[1] if buck[0] == "camera" else None
            cur = conn.execute(
                "INSERT INTO event(grouping_run_id, camera_id, start_utc, end_utc, "
                "time_unknown, analysis_coverage) VALUES (?, ?, ?, ?, 0, ?)",
                (run_id, cam_id, _fmt(min(starts)), _fmt(end), coverage))
            eid = cur.lastrowid
            assert eid is not None
            created.append(eid)
            conn.executemany(
                "INSERT INTO event_capture(event_id, capture_id) VALUES (?, ?)",
                [(eid, m["id"]) for m in members])
            result.events_created += 1
            result.captures_grouped += len(members)
            result.video_captures += sum(1 for m in members if m["kind"] == "video")
    for members in unknown:
        cur = conn.execute(
            "INSERT INTO event(grouping_run_id, camera_id, start_utc, end_utc, "
            "time_unknown, analysis_coverage) VALUES (?, ?, NULL, NULL, 1, ?)",
            (run_id, members[0]["camera_id"], coverage))
        assert cur.lastrowid is not None
        created.append(cur.lastrowid)
        conn.executemany(
            "INSERT INTO event_capture(event_id, capture_id) VALUES (?, ?)",
            [(cur.lastrowid, m["id"]) for m in members])
        result.events_created += 1
        result.captures_grouped += len(members)
        result.singletons_time_unknown += 1
        result.video_captures += sum(1 for m in members if m["kind"] == "video")
    return created
