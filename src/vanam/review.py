"""Review queue and ranger actions (docs/CONTEXT.md section 10 steps 6-7, section 7A.3).

Every save appends a review_action (append-only) with its event_observation /
event_rejection rows, updates the event's review_state, and marks the grouping run as having
reviews (which freezes it, D-035). Nothing is overwritten: Undo is a new action that supersedes
the previous one (D-038).
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from vanam.db.repo import audit, transaction
from vanam.empty_frames import model_empty_sql
from vanam.project import Project
from vanam.timeutil import now_utc

ACTIONS = ("accept", "reject", "correct", "skip", "mark_empty")
# Queue order is [DECIDED] in section 10 step 6.
PRIORITY_ORDER = "CASE priority_class WHEN 'protection' THEN 0 WHEN 'uncertain' THEN 1 " \
                 "WHEN 'normal' THEN 2 ELSE 3 END"
# Roles allowed to view restricted (person/vehicle) imagery (D-065, replaces D-038's list).
RESTRICTED_VIEW_ROLES = ("protection", "range_officer", "admin")


class ReviewError(Exception):
    pass


@dataclass
class QueueItem:
    event_id: int
    priority_class: str
    review_state: str
    start_utc: str | None
    camera_code: str | None
    time_unknown: bool
    has_person: bool
    has_vehicle: bool
    analysis_coverage: str
    top_label: str | None
    top_score: float | None
    thumb_frame_id: int | None = None
    photo_count: int = 0


def active_run_id(conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT id FROM grouping_run WHERE status='active'").fetchone()
    return row[0] if row else None


QUEUE_STATES = ("pending", "skipped", "needs_label", "decided", "model_empty")


# One definition of "restricted", used per event and inside the batched queue queries:
# the event shows a person or vehicle, or any of its captures is restricted.
RESTRICTED_SQL = """(e.has_person OR e.has_vehicle OR EXISTS (
    SELECT 1 FROM event_capture ec JOIN capture c ON c.id = ec.capture_id
    WHERE ec.event_id = e.id AND c.restricted = 1))"""

# Queue columns in one statement (no per-row queries): top suggestion and first frame.
_QUEUE_SELECT = """SELECT e.*, c.code AS camera_code,
    (SELECT s.label FROM event_suggestion s WHERE s.event_id = e.id
     ORDER BY s.rank LIMIT 1) AS top_label,
    (SELECT s.fused_score FROM event_suggestion s WHERE s.event_id = e.id
     ORDER BY s.rank LIMIT 1) AS top_score,
    (SELECT min(f.id) FROM event_capture ec2 JOIN capture c2 ON c2.id = ec2.capture_id
     JOIN frame f ON f.media_id = c2.media_id WHERE ec2.event_id = e.id) AS thumb_frame_id,
    (SELECT count(DISTINCT f3.id) FROM event_capture ec3 JOIN capture c3 ON c3.id = ec3.capture_id
     JOIN frame f3 ON f3.media_id = c3.media_id WHERE ec3.event_id = e.id) AS photo_count
    FROM event e LEFT JOIN camera c ON c.id = e.camera_id"""


def event_is_restricted(conn: sqlite3.Connection, event_id: int) -> bool:
    """True if the event shows a person or vehicle, or any of its captures is restricted."""
    row = conn.execute(f"SELECT {RESTRICTED_SQL} FROM event e WHERE e.id = ?",
                       (event_id,)).fetchone()
    return bool(row and row[0])


def may_view_restricted(role: str | None) -> bool:
    return role is None or role in RESTRICTED_VIEW_ROLES


def queue_events(proj: Project, *, state: str = "pending", role: str | None = None,
                 camera: str | None = None) -> list[QueueItem]:
    """Events of the active grouping run in queue order. With a role, restricted events are
    left out for roles that may not view them; role None (CLI, internal) keeps everything."""
    if state not in QUEUE_STATES:
        raise ReviewError(f"unknown queue state {state!r}")
    rows = proj.conn.execute(
        f"""{_QUEUE_SELECT} {_queue_where(state, proj)}
            ORDER BY {PRIORITY_ORDER}, e.start_utc IS NULL, e.start_utc, e.id""",
        _queue_args(proj, role, camera)).fetchall()
    return [_queue_item(r) for r in rows]


def queue_ids(proj: Project, *, state: str = "pending", role: str | None = None,
              camera: str | None = None) -> list[int]:
    """Just the ids of queue_events, in the same order (cheap: no per-row columns)."""
    if state not in QUEUE_STATES:
        raise ReviewError(f"unknown queue state {state!r}")
    return [r[0] for r in proj.conn.execute(
        f"""SELECT e.id FROM event e LEFT JOIN camera c ON c.id = e.camera_id
            {_queue_where(state, proj)}
            ORDER BY {PRIORITY_ORDER}, e.start_utc IS NULL, e.start_utc, e.id""",
        _queue_args(proj, role, camera))]


def _queue_where(state: str, proj: Project) -> str:
    # D-220: "pending" is the default queue and leaves out what the empty-frame rule marked empty
    # (a constant 0 when the rule is off); "model_empty" lists exactly those, still pending.
    empty = model_empty_sql(proj.config)
    extra = f"AND NOT {empty}" if state == "pending" else (
        f"AND e.review_state = 'pending' AND {empty}" if state == "model_empty" else "")
    cond = _STATE_SQL.get(state, "1")
    return f"""WHERE e.grouping_run_id = ? AND {cond} {extra}
                 AND (? IS NULL OR c.code = ?) AND (? = 0 OR NOT {RESTRICTED_SQL})"""


def _queue_args(proj: Project, role: str | None, camera: str | None) -> tuple:
    hide = 0 if may_view_restricted(role) else 1
    # No active run: -1 matches nothing.
    return (active_run_id(proj.conn) or -1, camera, camera, hide)


def queue_count(proj: Project, *, state: str = "pending", role: str | None = None,
                camera: str | None = None) -> int:
    """How many events queue_ids would list, without building the list."""
    if state not in QUEUE_STATES:
        raise ReviewError(f"unknown queue state {state!r}")
    row = proj.conn.execute(
        f"SELECT count(*) FROM event e LEFT JOIN camera c ON c.id = e.camera_id "
        f"{_queue_where(state, proj)}", _queue_args(proj, role, camera)).fetchone()
    return int(row[0])


def restricted_waiting(proj: Project, *, camera: str | None = None) -> int:
    """Pending events that are restricted (person/vehicle). Only for callers who may view
    them: a count for anyone else would reveal what the queue hides."""
    row = proj.conn.execute(
        f"SELECT count(*) FROM event e LEFT JOIN camera c ON c.id = e.camera_id "
        f"WHERE e.grouping_run_id = ? AND {_STATE_SQL['pending']} "
        f"AND NOT {model_empty_sql(proj.config)} "
        f"AND (? IS NULL OR c.code = ?) AND {RESTRICTED_SQL}",
        (active_run_id(proj.conn) or -1, camera, camera)).fetchone()
    return int(row[0])


def events_as_queue(proj: Project, event_ids: list[int], *, role: str | None = None,
                    camera: str | None = None) -> list[QueueItem]:
    """Queue items for the given events in the given order, with the same role filter."""
    if not event_ids:
        return []
    hide = 0 if may_view_restricted(role) else 1
    rows = proj.conn.execute(
        f"""{_QUEUE_SELECT}
            WHERE e.id IN (SELECT value FROM json_each(?)) AND (? IS NULL OR c.code = ?)
              AND (? = 0 OR NOT {RESTRICTED_SQL})""",
        (json.dumps(event_ids), camera, camera, hide)).fetchall()
    by_id = {r["id"]: r for r in rows}
    return [_queue_item(by_id[i]) for i in event_ids if i in by_id]


def _queue_item(r: sqlite3.Row) -> QueueItem:
    return QueueItem(
        event_id=r["id"], priority_class=r["priority_class"],
        review_state=r["review_state"], start_utc=r["start_utc"],
        camera_code=r["camera_code"], time_unknown=bool(r["time_unknown"]),
        has_person=bool(r["has_person"]), has_vehicle=bool(r["has_vehicle"]),
        analysis_coverage=r["analysis_coverage"],
        top_label=r["top_label"], top_score=r["top_score"],
        thumb_frame_id=r["thumb_frame_id"], photo_count=r["photo_count"] or 0)


def _latest_action(conn: sqlite3.Connection, event_id: int) -> sqlite3.Row | None:
    # Standing decisions only: an action that was superseded is gone, and an undo marker
    # (any action carrying supersedes_id) is bookkeeping, not a decision (D-038).
    return conn.execute(
        """SELECT ra.* FROM review_action ra
           WHERE ra.event_id=? AND ra.supersedes_id IS NULL AND NOT EXISTS (
               SELECT 1 FROM review_action newer WHERE newer.supersedes_id = ra.id)
           ORDER BY ra.id DESC LIMIT 1""", (event_id,)).fetchone()


# The id of the newest standing action that says what the event (`e`) shows, or NULL. Skip only
# means "later" and a restore only reopens the event, so neither hides an earlier answer (D-074).
LATEST_DECISION_ID_SQL = """(SELECT ra.id FROM review_action ra
    WHERE ra.event_id = e.id AND ra.supersedes_id IS NULL
      AND ra.action IN ('accept', 'correct', 'reject', 'mark_empty') AND NOT EXISTS (
        SELECT 1 FROM review_action newer WHERE newer.supersedes_id = ra.id)
    ORDER BY ra.id DESC LIMIT 1)"""


def latest_decision(conn: sqlite3.Connection, event_id: int) -> sqlite3.Row | None:
    """The row LATEST_DECISION_ID_SQL names."""
    return conn.execute(
        f"SELECT * FROM review_action WHERE id = (SELECT {LATEST_DECISION_ID_SQL} "
        "FROM event e WHERE e.id = ?)", (event_id,)).fetchone()


# Each queue state as a condition on the event (`e`). needs_label and decided never overlap:
# the first is a standing Reject ("can't tell", no species yet), the second any other answer.
_LATEST_DECISION_ACTION = (
    f"(SELECT ra2.action FROM review_action ra2 WHERE ra2.id = {LATEST_DECISION_ID_SQL})")
_STATE_SQL = {
    "pending": "e.review_state = 'pending'",
    "skipped": "e.review_state = 'skipped'",
    "needs_label": f"e.review_state = 'corrected' AND {_LATEST_DECISION_ACTION} = 'reject'",
    "decided": f"e.review_state IN ('accepted', 'corrected') "
               f"AND {_LATEST_DECISION_ACTION} IN ('accept', 'correct', 'mark_empty')",
}


def _refresh_state(conn: sqlite3.Connection, event_id: int) -> str:
    action = _latest_action(conn, event_id)
    mapping = {"accept": "accepted", "correct": "corrected", "skip": "skipped",
               "mark_empty": "accepted", "reject": "corrected"}
    state = mapping.get(action["action"], "pending") if action else "pending"
    conn.execute("UPDATE event SET review_state=? WHERE id=?", (state, event_id))
    return state


def record_review(proj: Project, event_id: int, action: str, *, user_id: int,
                  labels: list[str] | None = None, rejected_suggestion_ids: list[int] | None = None,
                  note: str | None = None, actor: str = "web",
                  detection_id: int | None = None,
                  counts: dict[str, int] | None = None) -> int:
    """Append one review action. Accept/correct carry the confirmed label set; reject carries
    the suggestion ids the ranger says are wrong (negative-only, never a label)."""
    if action not in ACTIONS:
        raise ReviewError(f"unknown action {action!r}")
    conn = proj.conn
    event = conn.execute("SELECT * FROM event WHERE id=?", (event_id,)).fetchone()
    if event is None:
        raise ReviewError(f"event {event_id} not found")
    if action in ("accept", "correct") and not labels:
        raise ReviewError(f"{action} needs at least one label")
    counts = counts or {}
    if any(not isinstance(n, int) or n < 1 for n in counts.values()):
        raise ReviewError("a count must be a whole number of at least 1")
    if set(counts) - set(labels or []):
        raise ReviewError("a count is only allowed for a saved label")
    if detection_id is not None:
        linked = conn.execute(
            "SELECT 1 FROM detection d JOIN frame f ON f.id=d.frame_id "
            "JOIN capture c ON c.media_id=f.media_id JOIN event_capture ec "
            "ON ec.capture_id=c.id WHERE d.id=? AND ec.event_id=?",
            (detection_id, event_id)).fetchone()
        if not linked:
            raise ReviewError("detection does not belong to this event")
        if action != "correct" or not labels or len(labels) != 1:
            raise ReviewError("box-specific annotation needs Correct and exactly one label")
    with transaction(conn):
        previous = _latest_action(conn, event_id)
        if previous is not None:
            from vanam.datasets import invalidate_action
            invalidate_action(conn, previous["id"], reason="label_corrected", user_id=user_id)
        cur = conn.execute(
            "INSERT INTO review_action(event_id, action, user_id, at, note) "
            "VALUES (?, ?, ?, ?, ?)", (event_id, action, user_id, now_utc(), note))
        action_id = cur.lastrowid
        assert action_id is not None
        for label in labels or []:
            conn.execute(
                "INSERT INTO event_observation(review_action_id, species_id, "
                "free_text_label, count_note, detection_id) "
                "VALUES (?, NULL, ?, ?, ?)", (action_id, label, counts.get(label), detection_id))
        for sid in rejected_suggestion_ids or []:
            suggestion = conn.execute(
                "SELECT label FROM event_suggestion WHERE id=? AND event_id=?",
                (sid, event_id)).fetchone()
            if suggestion is None:
                raise ReviewError("rejected suggestion does not belong to the event")
            conn.execute(
                "INSERT INTO event_rejection(review_action_id, species_id, free_text_label, "
                "suggestion_id) VALUES (?, NULL, ?, ?)", (action_id, suggestion["label"], sid))
        conn.execute("UPDATE grouping_run SET has_reviews=1 WHERE id=?",
                     (event["grouping_run_id"],))
        state = _refresh_state(conn, event_id)
        audit(conn, actor, f"review_{action}", "event", event_id,
              after={"action_id": action_id, "labels": labels or [],
                     "rejected": rejected_suggestion_ids or [], "state": state})
    return action_id


def undo_last(proj: Project, event_id: int, *, user_id: int, actor: str = "web") -> int:
    """Undo the latest standing decision with a new superseding marker action (D-038): the
    schema's action list has no 'undo' value, so the marker is a 'skip' row whose
    supersedes_id and note carry the meaning; it never counts as a decision itself."""
    conn = proj.conn
    with transaction(conn):
        prev = _latest_action(conn, event_id)
        if prev is None:
            raise ReviewError("nothing to undo")
        cur = conn.execute(
            "INSERT INTO review_action(event_id, action, user_id, at, note, supersedes_id) "
            "VALUES (?, 'skip', ?, ?, ?, ?)",
            (event_id, user_id, now_utc(), f"undo of action {prev['id']}", prev["id"]))
        action_id = cur.lastrowid
        assert action_id is not None
        from vanam.datasets import invalidate_action
        invalidate_action(conn, prev["id"], reason="undo", user_id=user_id, marker_id=action_id)
        state = _refresh_state(conn, event_id)
        audit(conn, actor, "review_undo", "event", event_id,
              after={"action_id": action_id, "supersedes": prev["id"], "state": state})
    return action_id
