"""Grid triage: decide many events at once where the evidence is complete and simple.

Two sets, both drawn from pending events of the active grouping run that have images and
were fully analysed (D-037: partial coverage is never presented as empty or as settled):

- empty: the detector found nothing worth suggesting and no person or vehicle;
- species: exactly one suggestion and normal priority (one species, no protection flag).

Protection and uncertain events never enter the grid; they keep one-by-one review. The
role filter for restricted events is the same as the queue's.
"""

from __future__ import annotations

from typing import Literal

from vanam.empty_frames import model_empty_sql
from vanam.project import Project
from vanam.review import (
    _QUEUE_SELECT,
    RESTRICTED_SQL,
    QueueItem,
    ReviewError,
    _queue_item,
    active_run_id,
    may_view_restricted,
)

Kind = Literal["empty", "species"]
KINDS = ("empty", "species")

_HAS_FRAMES = """EXISTS (SELECT 1 FROM event_capture ecf JOIN capture cf ON cf.id = ecf.capture_id
                 JOIN frame ff ON ff.media_id = cf.media_id WHERE ecf.event_id = e.id)"""
_N_SUGGESTIONS = "(SELECT count(*) FROM event_suggestion sx WHERE sx.event_id = e.id)"
_TOP = ("(SELECT sy.label FROM event_suggestion sy WHERE sy.event_id = e.id "
        "ORDER BY sy.rank LIMIT 1)")
_BASE = f"""e.grouping_run_id = ? AND e.review_state = 'pending'
    AND e.analysis_coverage = 'complete' AND {_HAS_FRAMES}
    AND (? = 0 OR NOT {RESTRICTED_SQL})"""
_KIND_SQL = {
    "empty": f"""e.has_person = 0 AND e.has_vehicle = 0 AND e.priority_class <> 'protection'
                 AND {_N_SUGGESTIONS} = 0""",
    "species": f"e.priority_class = 'normal' AND {_N_SUGGESTIONS} = 1",
}


def _args(proj: Project, role: str | None) -> list:
    return [active_run_id(proj.conn) or -1, 0 if may_view_restricted(role) else 1]


def _where(kind: str, label: str | None, proj: Project) -> str:
    if kind not in KINDS:
        raise ReviewError(f"unknown triage kind {kind!r}")
    if kind == "species" and not label:
        raise ReviewError("a species burst needs its label")
    # D-220: a bulk species answer never reaches events the empty-frame rule marked empty.
    extra = f" AND NOT {model_empty_sql(proj.config)} AND {_TOP} = ?" if kind == "species" else ""
    return f"{_BASE} AND {_KIND_SQL[kind]}{extra}"


def summary(proj: Project, *, role: str | None) -> dict:
    """{'empty': n, 'species': [(label, count), ...]} largest bursts first."""
    conn = proj.conn
    empty = conn.execute(f"SELECT count(*) FROM event e WHERE {_where('empty', None, proj)}",
                         _args(proj, role)).fetchone()[0]
    species = conn.execute(
        f"""SELECT {_TOP} AS label, count(*) AS n FROM event e
            WHERE {_BASE} AND {_KIND_SQL['species']}
            GROUP BY label ORDER BY n DESC, label""", _args(proj, role)).fetchall()
    return {"empty": empty, "species": [(r["label"], r["n"]) for r in species]}


def triage_events(proj: Project, kind: str, *, role: str | None, label: str | None = None,
                  limit: int = 60, offset: int = 0) -> tuple[int, list[QueueItem]]:
    """(total, one page) in camera then time order, so bursts sit side by side."""
    where = _where(kind, label, proj)
    args = _args(proj, role) + ([label] if kind == "species" else [])
    conn = proj.conn
    total = conn.execute(f"SELECT count(*) FROM event e WHERE {where}", args).fetchone()[0]
    rows = conn.execute(
        f"""{_QUEUE_SELECT} WHERE {where}
            ORDER BY c.code IS NULL, c.code, e.start_utc IS NULL, e.start_utc, e.id
            LIMIT ? OFFSET ?""", [*args, limit, offset]).fetchall()
    return total, [_queue_item(r) for r in rows]


def eligible(proj: Project, event_id: int, kind: str, *, role: str | None,
             label: str | None = None) -> bool:
    """Is this event still in the triage set right now (re-checked at save time)?"""
    args = _args(proj, role) + ([label] if kind == "species" else [])
    return proj.conn.execute(
        f"SELECT 1 FROM event e WHERE e.id = ? AND {_where(kind, label, proj)}",
        [event_id, *args]).fetchone() is not None
