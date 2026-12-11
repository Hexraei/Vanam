"""fuse_v1 / fuse_v2: per-event protection flags and label suggestions.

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

fuse_v2 (D-058, opt-in with [fusion] rule = "fuse_v2"; fuse_v1 stays the default):
- Protection flags, coverage and evidence work exactly as in fuse_v1.
- The animal label comes from the mean log-probability over the event's classified crops
  (a product of experts), not a sum: a label wins when every crop finds it plausible, and
  a crop that finds a label very unlikely pulls it down hard. Only the top-k scores are
  stored, so a label
  a crop did not list gets that crop's floor: min(its lowest listed score, the probability
  mass it left unlisted), never less than 1e-6. The mean is divided by fusion.temperature and
  turned back into probabilities over the labels the event's crops listed (a softmax), so
  fused_score is in [0, 1] and the scores of one event sum to 1.
- fusion.abstain_below (optional): an event whose top fused score is below it is marked
  priority_class='uncertain', so a person checks it instead of trusting the label.
- The temperature and the abstain limit are fitted on labelled bursts
  (scripts/research_eval.py), never guessed; until then both stay unset.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Callable, Hashable, Sequence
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
    abstained_events: int = 0


FLOOR_EPS = 1e-6


def crop_floor(scores: Sequence[float]) -> float:
    """Probability given to a label a crop did not list (fuse_v2): an upper bound on any
    unlisted label, since it is at most the lowest listed score and at most the mass left."""
    if not scores:
        return FLOOR_EPS
    rest = max(0.0, 1.0 - sum(scores))
    return max(min(min(scores), rest), FLOOR_EPS)


def logmean_fuse(crops: Sequence[Sequence[tuple[Hashable, float]]], *,
                 temperature: float = 1.0,
                 weights: Sequence[float] | None = None) -> dict[Hashable, float]:
    """fuse_v2 core: crops are per-crop top-k (key, probability) lists. Returns a probability
    for every key any crop listed: softmax over keys of (weighted mean log p) / temperature.
    Crops with no classification are skipped. Pure, so the laptop script measures the same
    code the app runs."""
    if temperature <= 0:
        raise ValueError("temperature must be greater than 0")
    if weights is not None and len(weights) != len(crops):
        raise ValueError("weights must match crops")
    ws = [1.0] * len(crops) if weights is None else [float(w) for w in weights]
    kept = [(dict(c), w) for c, w in zip(crops, ws, strict=True) if c and w > 0]
    if not kept:
        return {}
    keys: list[Hashable] = []
    for c, _ in kept:
        for k in c:
            if k not in keys:
                keys.append(k)
    total_w = sum(w for _, w in kept)
    logits: dict[Hashable, float] = dict.fromkeys(keys, 0.0)
    for c, w in kept:
        floor = crop_floor(list(c.values()))
        for k in keys:
            p = c.get(k)
            logits[k] += w * math.log(max(p, FLOOR_EPS) if p is not None else floor)
    z = {k: v / total_w / temperature for k, v in logits.items()}
    top = max(z.values())
    exps = {k: math.exp(v - top) for k, v in z.items()}
    norm = sum(exps.values())
    return {k: v / norm for k, v in exps.items()}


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
    rule = proj.config.fusion_rule
    temperature = proj.config.fusion_temperature or 1.0
    abstain_below = proj.config.fusion_abstain_below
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
            crops: list[list[tuple[tuple[str, str], float]]] = []
            for d in detections:
                if d["category"] != "animal":
                    continue
                crop: list[tuple[tuple[str, str], float]] = []
                for cl in conn.execute(
                        "SELECT label, score, label_set_id FROM classification "
                        "WHERE detection_id=? ORDER BY rank", (d["id"],)).fetchall():
                    key = (cl["label"], cl["label_set_id"])
                    scores[key] = scores.get(key, 0.0) + d["conf"] * cl["score"]
                    evidence.setdefault(key, []).append(d["id"])
                    crop.append((key, float(cl["score"])))
                crops.append(crop)
            if rule == "fuse_v2":
                scores = logmean_fuse(crops, temperature=temperature)  # type: ignore[assignment]
            passing = sorted(((k, v) for k, v in scores.items() if v >= suggest_min),
                             key=lambda kv: (-kv[1], kv[0]))
            abstain = (rule == "fuse_v2" and abstain_below is not None and bool(scores)
                       and max(scores.values()) < abstain_below)
            priority = "normal"
            if has_person or has_vehicle:
                priority = "protection"
                result.protection_events += 1
            elif len(passing) > 1 or abstain:
                priority = "uncertain"
                result.uncertain_events += 1
                if abstain:
                    result.abstained_events += 1
            conn.execute(
                "UPDATE event SET has_person=?, has_vehicle=?, priority_class=? WHERE id=?",
                (int(has_person), int(has_vehicle), priority, eid))
            for rank, ((label, label_set_id), score) in enumerate(passing, start=1):
                cur = conn.execute(
                    "INSERT INTO event_suggestion(event_id, model_run_id, label, label_set_id, "
                    "fused_score, rank, fusion_rule) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (eid, model_run_id, label, label_set_id, score, rank, rule))
                conn.executemany(
                    "INSERT INTO event_suggestion_evidence(suggestion_id, detection_id) "
                    "VALUES (?, ?)",
                    [(cur.lastrowid, det_id) for det_id in evidence[(label, label_set_id)]])
                result.suggestions_written += 1
            result.events_fused += 1
            if on_fused is not None:
                on_fused(conn, eid)
    return result
