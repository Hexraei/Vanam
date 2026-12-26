"""Auto-archive policy (docs/CONTEXT.md section 10 step 6).

A frame is archivable when the detector reports nothing above the calibrated threshold. An
event becomes archived_auto only when every frame of every capture was actually analyzed by
the event's covering model run and qualifies, the event's detection coverage is 'complete'
(D-037), and no ranger has reviewed it. Archive is a database state: files stay where they
are, and restore is one logged action.

Safety gates, all enforced in code:
- apply_archive refuses unless archive.enabled is true in vanam.toml (a range officer's
  switch) AND a calibration file exists under calibration/ that passes validation;
- the calibration file must carry provenance: who approved it and when, the split it came
  from, the sample behind it, and the exact detector name+version it calibrates. A forged,
  stale or incomplete file refuses the whole operation; there is no fallback to older files;
- mock runs never archive: mock outputs are fake;
- the event's covering run must BE the newest finished run, so an older run's complete
  coverage never justifies archiving under a newer analysis;
- a frame counts as empty only when frame_analysis proves the covering run analyzed it and
  found nothing above the threshold. Zero detections without analysis is not empty.

CLI note (D-041): `vanam archive --apply`, `archive-restore` and `audit-record` authenticate
a range officer / admin user with their password before changing anything; `vanam archive`
(preview) and `audit-report` are read-only and need no login.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import cast

from vanam.db.repo import audit, transaction
from vanam.project import Project
from vanam.timeutil import now_utc

CALIBRATION_SPLITS = ("calibration",)


class ArchiveError(Exception):
    pass


@dataclass(frozen=True)
class Calibration:
    calibration_id: str
    empty_max_conf: float
    model_name: str
    model_version: str
    approved_by: str
    approved_at: str
    split: str
    sample_size: int
    sample_misses: int
    path: str
    weights_sha256: tuple[str, ...] = ()


def _validate_calibration(data: object, path: Path) -> Calibration:
    """Strict validation: any missing or invalid field refuses the operation (D-041)."""
    if not isinstance(data, dict):
        raise ArchiveError(f"calibration {path.name}: not a JSON object")
    problems = []

    def _str(key: str) -> str:
        val = data.get(key)
        if not isinstance(val, str) or not val.strip():
            problems.append(f"{key} missing or not a non-empty string")
            return ""
        return val

    cal_id = _str("calibration_id")
    model_name = _str("model_name")
    model_version = _str("model_version")
    approved_by = _str("approved_by")
    approved_at = _str("approved_at")
    if approved_at:
        try:
            datetime.fromisoformat(approved_at)
        except ValueError:
            problems.append("approved_at is not an ISO timestamp")
    split = _str("split")
    if split and split not in CALIBRATION_SPLITS:
        problems.append(f"split must be one of {CALIBRATION_SPLITS} (a calibration split, "
                        "not training or test data)")
    raw_conf = data.get("empty_max_conf")
    if not isinstance(raw_conf, int | float) or isinstance(raw_conf, bool) \
            or not 0.0 <= float(raw_conf) <= 1.0:
        problems.append("empty_max_conf missing or not a number between 0 and 1")
    sample = data.get("sample")
    size = misses = 0
    if not isinstance(sample, dict):
        problems.append("sample missing or not an object {size, misses}")
    else:
        raw_size, raw_misses = sample.get("size"), sample.get("misses")
        if not isinstance(raw_size, int) or isinstance(raw_size, bool) or raw_size < 1:
            problems.append("sample.size missing or not a positive integer")
        else:
            size = raw_size
        if not isinstance(raw_misses, int) or isinstance(raw_misses, bool) or raw_misses < 0:
            problems.append("sample.misses missing or not a non-negative integer")
        else:
            misses = raw_misses
        if isinstance(raw_size, int) and isinstance(raw_misses, int) \
                and not isinstance(raw_size, bool) and not isinstance(raw_misses, bool) \
                and raw_misses > raw_size:
            problems.append("sample.misses exceeds sample.size")
    if problems:
        raise ArchiveError(
            f"calibration {path.name} failed validation: " + "; ".join(problems))
    return Calibration(calibration_id=cal_id, empty_max_conf=float(cast(float, raw_conf)),
                       model_name=model_name, model_version=model_version,
                       approved_by=approved_by, approved_at=approved_at, split=split,
                       sample_size=size, sample_misses=misses, path=str(path),
                       weights_sha256=tuple(data.get("detector_metadata", {}).get(
                           "weights_sha256", [])))


def load_calibration(proj: Project) -> Calibration:
    """The newest calibration file under calibration/, strictly validated.

    The newest *.json is the calibration of record. If it is missing, unparseable or
    invalid, the operation refuses: there is no silent fallback to an older file (a forged
    or truncated new file must not resurrect an old approval)."""
    cal_dir = proj.root / "calibration"
    if not cal_dir.is_dir():
        raise ArchiveError(
            "no calibration file found under calibration/; auto-archive stays disabled until "
            "a local calibration exists (Phase 0, 'vanam calibrate'). The configured "
            "archive.empty_max_conf is a development placeholder, not a validated value.")
    files = sorted(cal_dir.rglob("*.json"), key=lambda p: (p.stat().st_mtime, str(p)))
    if not files:
        raise ArchiveError(f"no calibration file (*.json) found under {cal_dir}")
    newest = files[-1]
    try:
        data = json.loads(newest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ArchiveError(
            f"newest calibration file {newest.name} is not parseable JSON ({e}); refusing "
            "rather than falling back to an older file") from e
    return _validate_calibration(data, newest)


@dataclass
class ArchivePlan:
    calibration: Calibration
    threshold: float
    run_id: int = 0
    events: list[int] = field(default_factory=list)
    frames: list[tuple[int, int]] = field(default_factory=list)  # (capture_id, frame_id)
    skipped_partial_coverage: int = 0
    skipped_reviewed: int = 0
    skipped_stale_run: int = 0
    skipped_model_mismatch: int = 0


def _newest_finished_run(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id, detector_json, is_mock FROM model_run "
        "WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()


def _covering_run(conn: sqlite3.Connection, event_id: int) -> int | None:
    """The newest model run with a finished detect pass on any frame of this event."""
    row = conn.execute(
        """SELECT fa.model_run_id FROM frame_analysis fa
           JOIN frame f ON f.id = fa.frame_id
           JOIN capture c ON c.media_id = f.media_id
           JOIN event_capture ec ON ec.capture_id = c.id
           WHERE ec.event_id = ? AND fa.stage = 'detect' AND fa.state = 'done'
           ORDER BY fa.model_run_id DESC LIMIT 1""", (event_id,)).fetchone()
    return int(row[0]) if row else None


def plan_archive(proj: Project) -> ArchivePlan:
    """Which events would archive under the current rule, without changing anything."""
    cal = load_calibration(proj)
    threshold = cal.empty_max_conf
    run = _newest_finished_run(proj.conn)
    if run is None:
        raise ArchiveError("no finished model run exists; nothing has been analyzed, so "
                           "nothing can be called empty")
    if run["is_mock"]:
        raise ArchiveError("the newest finished model run is a MOCK run; mock outputs are "
                           "fake and can never justify archiving real footage")
    det_info = json.loads(run["detector_json"] or "{}")
    run_id = int(run["id"])
    from vanam.review import active_run_id
    grouping_id = active_run_id(proj.conn)
    plan = ArchivePlan(calibration=cal, threshold=threshold, run_id=run_id)
    if grouping_id is None:
        return plan
    events = proj.conn.execute(
        "SELECT id, review_state, analysis_coverage FROM event WHERE grouping_run_id=?",
        (grouping_id,)).fetchall()
    for ev in events:
        if ev["review_state"] != "pending":
            if ev["review_state"] != "archived_auto":
                plan.skipped_reviewed += 1
            continue
        if ev["analysis_coverage"] != "complete":
            plan.skipped_partial_coverage += 1
            continue
        covering = _covering_run(proj.conn, ev["id"])
        if covering != run_id:
            # Older or no covering analysis: old complete coverage must not justify
            # archiving under a newer run.
            plan.skipped_stale_run += 1
            continue
        if str(det_info.get("name")) != cal.model_name \
                or str(det_info.get("version")) != cal.model_version \
                or (cal.weights_sha256 and tuple(det_info.get("weights_sha256", []))
                    != cal.weights_sha256):
            plan.skipped_model_mismatch += 1
            continue
        frames = proj.conn.execute(
            """SELECT f.id, ec.capture_id,
                      (SELECT max(d.conf) FROM detection d
                       WHERE d.frame_id = f.id AND d.model_run_id = ?) AS max_conf,
                      EXISTS (SELECT 1 FROM frame_analysis fa
                              WHERE fa.frame_id = f.id AND fa.model_run_id = ?
                                AND fa.stage = 'detect' AND fa.state = 'done') AS analyzed
               FROM event_capture ec
               JOIN capture c ON c.id = ec.capture_id
               JOIN frame f ON f.media_id = c.media_id
               WHERE ec.event_id = ?""", (run_id, run_id, ev["id"])).fetchall()
        if frames and all(f["analyzed"] and (f["max_conf"] or 0.0) <= threshold
                          for f in frames):
            plan.events.append(ev["id"])
            plan.frames.extend((f["capture_id"], f["id"]) for f in frames)
        elif frames:
            plan.skipped_partial_coverage += 1
    return plan


def apply_archive(proj: Project, *, actor: str) -> ArchivePlan:
    """Archive every qualifying event. Refuses unless a range officer enabled auto-archive in
    vanam.toml AND a validated calibration exists. The CLI authenticates the officer."""
    if not proj.config.archive_enabled:
        raise ArchiveError(
            "auto-archive is disabled (archive.enabled = false). A range officer enables it "
            "explicitly after a local calibration exists; it is never on by default.")
    plan = plan_archive(proj)
    with transaction(proj.conn):
        for eid in plan.events:
            proj.conn.execute("UPDATE event SET review_state='archived_auto' WHERE id=?",
                              (eid,))
            audit(proj.conn, actor, "auto_archive", "event", eid,
                  after={"calibration_id": plan.calibration.calibration_id,
                         "threshold": plan.threshold,
                         "approved_by": plan.calibration.approved_by})
        for capture_id, frame_id in plan.frames:
            run = proj.conn.execute(
                "SELECT model_run_id FROM frame_analysis WHERE frame_id=? "
                "ORDER BY id DESC LIMIT 1", (frame_id,)).fetchone()
            proj.conn.execute(
                "INSERT INTO archive_decision(capture_id, frame_id, model_run_id, "
                "calibration_id, threshold, decided_at) VALUES (?, ?, ?, ?, ?, ?)",
                (capture_id, frame_id, run[0] if run else plan.run_id,
                 plan.calibration.calibration_id, plan.threshold, now_utc()))
    return plan


def restore_event(proj: Project, event_id: int, *, user_id: int, actor: str) -> None:
    """One logged action restores an archived event to pending."""
    conn = proj.conn
    event = conn.execute("SELECT * FROM event WHERE id=?", (event_id,)).fetchone()
    if event is None:
        raise ArchiveError(f"event {event_id} not found")
    if event["review_state"] != "archived_auto":
        raise ArchiveError(f"event {event_id} is not archived (state {event['review_state']})")
    with transaction(conn):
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
