"""fuse_v1: per-event protection flags and score-weighted label suggestions.

Rules (docs/CONTEXT.md section 10 step 5):
- person or vehicle in any frame above fusion.protection_conf flags the event (surface on any,
  not on consensus); such events get priority_class='protection'.
- For animals, each distinct label accumulates detection confidence x classification score
  across frames; every label above fusion.suggest_min_score becomes an event_suggestion
  (ranked) with evidence rows pointing at the supporting detections.
- Events with several species suggested are marked priority_class='uncertain'.
- A fused score is not a probability of correctness. The rule is versioned (fuse_v1); it is
  never edited in place.
- Model-run provenance is per event and explicit (D-036): each event is fused from the newest
  finished model_run that actually analysed that event's frames, and every suggestion records
  the run it came from. Events are never fused by mixing detections across runs, and an event
  covered only by an older run still gets its suggestions instead of going silent.
- Detection coverage is marked on every event (D-037): 'complete' only when every frame of the
  event's media has a finished detect pass for the event's run, 'partial' when some do, 'none'
  when none do (including videos with no frames extracted yet). Partial or zero coverage is
  never presented as a complete event or an archive recommendation.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from vanam.db.repo import transaction
from vanam.project import Project


class FusionError(Exception):
    pass


@dataclass
class FusionResult:
    events_fused: int = 0
    suggestions_written: int = 0
    protection_events: int = 0
    uncertain_events: int = 0
    events_without_detections: int = 0
    events_partial_coverage: int = 0


def _event_run(conn: sqlite3.Connection, event_id: int) -> int | None:
    """Newest finished model_run with detections on this event's frames (D-036)."""
    row = conn.execute(
        """SELECT d.model_run_id FROM detection d
           JOIN frame f ON f.id = d.frame_id
           JOIN capture c ON c.media_id = f.media_id
           JOIN event_capture ec ON ec.capture_id = c.id
           JOIN model_run mr ON mr.id = d.model_run_id
           WHERE ec.event_id = ? AND mr.finished_at IS NOT NULL
           GROUP BY d.model_run_id ORDER BY d.model_run_id DESC LIMIT 1""",
        (event_id,)).fetchone()
    return row[0] if row else None


def fuse_events(proj: Project, run_id: int, *, event_ids: list[int] | None = None,
                on_fused: Callable[[sqlite3.Connection, int], None] | None = None,
                ) -> FusionResult:
    """Fuse every event of run_id, or only event_ids (a new card's own events). One real
    transaction: a crash midway leaves no event half-fused. on_fused runs inside it for each
    event, so a caller can record completion atomically with the suggestions."""
    protection_conf = proj.config.protection_conf
    suggest_min = proj.config.suggest_min_score
    if protection_conf is None or suggest_min is None:
        raise FusionError(
            "fusion.protection_conf and fusion.suggest_min_score must be set in vanam.toml "
            "before grouping (see the labelled placeholders in the template).")
    conn = proj.conn
    result = FusionResult()
    if event_ids is None:
        events = conn.execute(
            "SELECT id FROM event WHERE grouping_run_id=? ORDER BY id", (run_id,)).fetchall()
    else:
        events = conn.execute(
            "SELECT id FROM event WHERE grouping_run_id=? AND id IN "
            "(SELECT value FROM json_each(?)) ORDER BY id",
            (run_id, json.dumps(event_ids))).fetchall()
    with transaction(conn):
        for ev in events:
            eid = ev["id"]
            model_run_id = _event_run(conn, eid)
            total_frames = conn.execute(
                """SELECT count(*) FROM frame f
                   JOIN capture c ON c.media_id = f.media_id
                   JOIN event_capture ec ON ec.capture_id = c.id
                   WHERE ec.event_id = ?""", (eid,)).fetchone()[0]
            analysed_frames = 0 if model_run_id is None else conn.execute(
                """SELECT count(*) FROM frame_analysis fa
                   JOIN frame f ON f.id = fa.frame_id
                   JOIN capture c ON c.media_id = f.media_id
                   JOIN event_capture ec ON ec.capture_id = c.id
                   WHERE ec.event_id = ? AND fa.model_run_id = ?
                     AND fa.stage = 'detect' AND fa.state = 'done'""",
                (eid, model_run_id)).fetchone()[0]
            if model_run_id is None or analysed_frames == 0 or total_frames == 0:
                coverage = "none"
            elif analysed_frames < total_frames:
                coverage = "partial"
                result.events_partial_coverage += 1
            else:
                coverage = "complete"
            detections = conn.execute(
                """SELECT DISTINCT d.id, d.category, d.conf FROM detection d
                   JOIN frame f ON f.id = d.frame_id
                   JOIN capture c ON c.media_id = f.media_id
                   JOIN event_capture ec ON ec.capture_id = c.id
                   WHERE ec.event_id = ? AND d.model_run_id = ?""",
                (eid, model_run_id)).fetchall() if model_run_id is not None else []
            conn.execute("UPDATE event SET analysis_coverage=? WHERE id=?",
                         (coverage, eid))
            if not detections:
                result.events_without_detections += 1
                if on_fused is not None:
                    on_fused(conn, eid)
                continue
            has_person = any(d["category"] == "person" and d["conf"] >= protection_conf
                             for d in detections)
            has_vehicle = any(d["category"] == "vehicle" and d["conf"] >= protection_conf
                              for d in detections)
            scores: dict[tuple[str, str], float] = {}
            evidence: dict[tuple[str, str], list[int]] = {}
            for d in detections:
                if d["category"] != "animal":
                    continue
                for cl in conn.execute(
                        "SELECT label, score, label_set_id FROM classification "
                        "WHERE detection_id=? ORDER BY rank", (d["id"],)).fetchall():
                    key = (cl["label"], cl["label_set_id"])
                    scores[key] = scores.get(key, 0.0) + d["conf"] * cl["score"]
                    evidence.setdefault(key, []).append(d["id"])
            passing = sorted(((k, v) for k, v in scores.items() if v >= suggest_min),
                             key=lambda kv: (-kv[1], kv[0]))
            priority = "normal"
            if has_person or has_vehicle:
                priority = "protection"
                result.protection_events += 1
            elif len(passing) > 1:
                priority = "uncertain"
                result.uncertain_events += 1
            conn.execute(
                "UPDATE event SET has_person=?, has_vehicle=?, priority_class=? WHERE id=?",
                (int(has_person), int(has_vehicle), priority, eid))
            for rank, ((label, label_set_id), score) in enumerate(passing, start=1):
                cur = conn.execute(
                    "INSERT INTO event_suggestion(event_id, model_run_id, label, label_set_id, "
                    "fused_score, rank, fusion_rule) VALUES (?, ?, ?, ?, ?, ?, 'fuse_v1')",
                    (eid, model_run_id, label, label_set_id, score, rank))
                conn.executemany(
                    "INSERT INTO event_suggestion_evidence(suggestion_id, detection_id) "
                    "VALUES (?, ?)",
                    [(cur.lastrowid, det_id) for det_id in evidence[(label, label_set_id)]])
                result.suggestions_written += 1
            result.events_fused += 1
            if on_fused is not None:
                on_fused(conn, eid)
    return result
