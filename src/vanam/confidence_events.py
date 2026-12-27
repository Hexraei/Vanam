"""Confidence band per event, computed from stored classifications (read only, D-211).

The band looks at the event's best animal box (highest detector confidence) in the run that
made the top suggestion, and takes that box's rank-1 and rank-2 classifier scores. That is the
same signal the eval measured (a photo's top-1 and top-2). Events whose top suggestion differs
from that box's rank-1 label, several suggested species, or only partly analysed frames are
always 'careful'. Protection events get no band (they already have their own cue).
Nothing is written.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable

from vanam.confidence import confidence_band

# Rank-1 and rank-2 rows of every animal box of the given events, best box first.
_BOXES_SQL = """
SELECT ec.event_id AS event_id, d.id AS det_id, d.conf AS conf, cl.rank AS rank,
       cl.label AS label, cl.score AS score
FROM event_capture ec
JOIN capture c ON c.id = ec.capture_id
JOIN frame f ON f.media_id = c.media_id
JOIN detection d ON d.frame_id = f.id AND d.category = 'animal'
JOIN event_suggestion s ON s.event_id = ec.event_id AND s.rank = 1
     AND s.model_run_id = d.model_run_id
JOIN classification cl ON cl.detection_id = d.id AND cl.rank <= 2
WHERE ec.event_id IN (SELECT value FROM json_each(?))
ORDER BY ec.event_id, d.conf DESC, d.id, cl.rank"""

_EVENTS_SQL = """
SELECT e.id AS id, e.priority_class AS priority, e.analysis_coverage AS coverage,
       (SELECT s.label FROM event_suggestion s WHERE s.event_id = e.id
        ORDER BY s.rank LIMIT 1) AS top_label
FROM event e WHERE e.id IN (SELECT value FROM json_each(?))"""


def bands_for_events(conn: sqlite3.Connection, event_ids: Iterable[int], *,
                     min_score: float, min_margin: float) -> dict[int, str | None]:
    """event id -> 'confident' | 'careful' | None (None: no band, e.g. no suggestion or a
    protection event). Every requested id is in the result."""
    ids = list(event_ids)
    out: dict[int, str | None] = dict.fromkeys(ids)
    if not ids:
        return out
    payload = json.dumps(ids)
    best: dict[int, dict[int, tuple[str, float]]] = {}   # event -> rank -> (label, score)
    best_det: dict[int, int] = {}
    for r in conn.execute(_BOXES_SQL, (payload,)):
        eid = r["event_id"]
        if best_det.setdefault(eid, r["det_id"]) == r["det_id"]:
            best.setdefault(eid, {})[r["rank"]] = (r["label"], float(r["score"]))
    for ev in conn.execute(_EVENTS_SQL, (payload,)):
        eid = ev["id"]
        if ev["top_label"] is None or ev["priority"] == "protection":
            continue
        ranks = best.get(eid, {})
        first = ranks.get(1)
        second = ranks.get(2)
        if (first is None or first[0] != ev["top_label"] or ev["priority"] == "uncertain"
                or ev["coverage"] != "complete"):
            out[eid] = "careful"
            continue
        out[eid] = confidence_band(first[0], first[1], second[1] if second else None,
                                   min_score=min_score, min_margin=min_margin)
    return out
