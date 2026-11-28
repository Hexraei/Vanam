"""Auto-archive policy (docs/CONTEXT.md section 10 step 6).

A frame is archivable when the detector reports nothing above archive.empty_max_conf. An event
becomes archived_auto only when every frame of every capture qualifies, the event's detection
coverage is 'complete' (D-037), and no ranger has reviewed it. Archive is a database state:
files stay where they are, and restore is one logged action.

Safety default: apply_archive refuses unless (a) archive.enabled is true in vanam.toml (a range
officer's switch) and (b) a calibration file exists under calibration/ (written by
'vanam calibrate' in Phase 0; M10 builds that command). No threshold here is a validated value.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from vanam.db.repo import audit
from vanam.project import Project
from vanam.review import active_run_id
from vanam.timeutil import now_utc


class ArchiveError(Exception):
    pass


@dataclass
class ArchivePlan:
    calibration_id: str
    threshold: float
    events: list[int] = field(default_factory=list)
    frames: list[tuple[int, int]] = field(default_factory=list)  # (capture_id, frame_id)
    skipped_partial_coverage: int = 0
    skipped_reviewed: int = 0


def find_calibration(proj: Project) -> tuple[str, float | None] | None:
    """The newest calibration file under calibration/, as (calibration_id, empty_max_conf).

    empty_max_conf is None when the file omits it. Returns None when no parseable
    calibration exists."""
    cal_dir = proj.root / "calibration"
    if not cal_dir.is_dir():
        return None
    best = None
    for path in sorted(cal_dir.rglob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            raw = data.get("empty_max_conf")
            threshold = float(raw) if raw is not None else None
            cal_id = str(data.get("calibration_id") or path.stem)
        except (OSError, ValueError, AttributeError, TypeError):
            continue
        best = (cal_id, threshold)
    return best


def plan_archive(proj: Project) -> ArchivePlan:
    """Which events would archive under the current rule, without changing anything."""
    cal = find_calibration(proj)
    if cal is None:
        raise ArchiveError(
            "no calibration file found under calibration/; auto-archive stays disabled until "
            "a local calibration exists (Phase 0, 'vanam calibrate'). The configured "
            "archive.empty_max_conf is a development placeholder, not a validated value.")
    cal_id, cal_threshold = cal
    # The calibration file carries the operative threshold (D-039): the config value is a
    # labelled development placeholder, only a fallback if a calibration omits the value.
    threshold = cal_threshold if cal_threshold is not None else proj.config.archive_empty_max_conf
    if threshold is None:
        raise ArchiveError(
            "no empty_max_conf available: the calibration file omits it and "
            "archive.empty_max_conf is unset in vanam.toml")
    run_id = active_run_id(proj.conn)
    plan = ArchivePlan(calibration_id=cal_id, threshold=threshold)
    if run_id is None:
        return plan
    events = proj.conn.execute(
        "SELECT id, review_state, analysis_coverage FROM event WHERE grouping_run_id=?",
        (run_id,)).fetchall()
    for ev in events:
        if ev["review_state"] != "pending":
            if ev["review_state"] != "archived_auto":
                plan.skipped_reviewed += 1
            continue
        if ev["analysis_coverage"] != "complete":
            plan.skipped_partial_coverage += 1
            continue
        frames = proj.conn.execute(
            """SELECT f.id, ec.capture_id,
                      COALESCE((SELECT max(d.conf) FROM detection d WHERE d.frame_id=f.id), 0.0)
                      AS max_conf
               FROM event_capture ec
               JOIN capture c ON c.id = ec.capture_id
               JOIN frame f ON f.media_id = c.media_id
               WHERE ec.event_id=?""", (ev["id"],)).fetchall()
        if frames and all(f["max_conf"] <= threshold for f in frames):
            plan.events.append(ev["id"])
            plan.frames.extend((f["capture_id"], f["id"]) for f in frames)
    return plan


def apply_archive(proj: Project, *, actor: str = "cli") -> ArchivePlan:
    """Archive every qualifying event. Refuses unless a range officer enabled auto-archive in
    vanam.toml AND a calibration file exists."""
    if not proj.config.archive_enabled:
        raise ArchiveError(
            "auto-archive is disabled (archive.enabled = false). A range officer enables it "
            "explicitly after a local calibration exists; it is never on by default.")
    plan = plan_archive(proj)
    latest_run = proj.conn.execute(
        "SELECT id FROM model_run WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if plan.frames and latest_run is None:
        raise ArchiveError(
            "no finished model run exists, so no frame has a known analyzing run; "
            "archive requires completed analysis")
    with proj.conn:
        for eid in plan.events:
            proj.conn.execute("UPDATE event SET review_state='archived_auto' WHERE id=?",
                              (eid,))
            audit(proj.conn, actor, "auto_archive", "event", eid,
                  after={"calibration_id": plan.calibration_id, "threshold": plan.threshold})
        for capture_id, frame_id in plan.frames:
            run = proj.conn.execute(
                "SELECT model_run_id FROM frame_analysis WHERE frame_id=? "
                "ORDER BY id DESC LIMIT 1", (frame_id,)).fetchone()
            proj.conn.execute(
                "INSERT INTO archive_decision(capture_id, frame_id, model_run_id, "
                "calibration_id, threshold, decided_at) VALUES (?, ?, ?, ?, ?, ?)",
                (capture_id, frame_id, run[0] if run else latest_run[0],
                 plan.calibration_id, plan.threshold, now_utc()))
    return plan


def restore_event(proj: Project, event_id: int, *, user_id: int, actor: str = "cli") -> None:
    """One logged action restores an archived event to pending."""
    conn = proj.conn
    event = conn.execute("SELECT * FROM event WHERE id=?", (event_id,)).fetchone()
    if event is None:
        raise ArchiveError(f"event {event_id} not found")
    if event["review_state"] != "archived_auto":
        raise ArchiveError(f"event {event_id} is not archived (state {event['review_state']})")
    with conn:
        conn.execute(
            "INSERT INTO review_action(event_id, action, user_id, at) "
            "VALUES (?, 'restore_from_archive', ?, ?)", (event_id, user_id, now_utc()))
        conn.execute("UPDATE event SET review_state='pending' WHERE id=?", (event_id,))
        conn.execute(
            """UPDATE archive_decision SET restored_at=? WHERE frame_id IN (
                 SELECT f.id FROM frame f JOIN capture c ON c.media_id=f.media_id
                 JOIN event_capture ec ON ec.capture_id=c.id WHERE ec.event_id=?)
               AND restored_at IS NULL""", (now_utc(), event_id))
        audit(conn, actor, "restore_from_archive", "event", event_id)
