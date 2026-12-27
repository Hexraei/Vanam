"""Review API: queue, event detail, decisions and undo (spec 'Review screen').

Restricted events (person/vehicle) answer 404 to roles that may not view them, so their
existence is not revealed. Scores are model scores and are never described as probabilities.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints

from vanam.confidence_events import bands_for_events
from vanam.empty_frames import RestoreError, is_model_empty, put_back, undo_put_back
from vanam.review import (
    ReviewError,
    _latest_action,
    event_is_restricted,
    events_as_queue,
    may_view_restricted,
    queue_count,
    queue_events,
    queue_ids,
    record_review,
    restricted_waiting,
    undo_last,
)
from vanam.second_review import awaiting_second_review, record_second_review
from vanam.species import canonical_key, label_view
from vanam.web.api.decisions import resolve_decision
from vanam.web.api.deps import require_csrf, require_user, web_of
from vanam.web.api.media import event_photos_hidden
from vanam.web.api.schemas import (
    MAX_LABEL,
    MAX_LABELS,
    HistoryItem,
    HistoryOut,
    QueueCounts,
)
from vanam.web.session import WebApp

router = APIRouter()

_PRIORITY_RANK = {"protection": 0, "uncertain": 1, "normal": 2, "low": 3}


def _lang(user: sqlite3.Row) -> str:
    return user["ui_lang"] if "ui_lang" in user.keys() else "en"


def _visible_event(web: WebApp, user: sqlite3.Row, event_id: int, *,
                   write: bool = False) -> sqlite3.Row:
    """The event, or 404 (the same answer as an id that does not exist). Reading hides
    restricted events; writing also needs every photo to be one this caller may open (D-130)."""
    e = web.conn.execute(
        """SELECT e.*, c.code AS camera_code FROM event e
           LEFT JOIN camera c ON c.id = e.camera_id WHERE e.id=?""", (event_id,)).fetchone()
    if e is None or (not may_view_restricted(user["role"])
                     and event_is_restricted(web.conn, event_id)) or (
            write and event_photos_hidden(web.conn, user["role"], event_id)):
        raise HTTPException(status_code=404, detail="event not found")
    return e


def _frames(web: WebApp, event_id: int, *, full: bool = True) -> list[dict]:
    """Frames with boxes. full=False (a ranger) leaves out person/vehicle boxes and scores."""
    rows = web.conn.execute(
        """SELECT DISTINCT f.id, f.t_offset_s FROM event_capture ec
           JOIN capture c ON c.id = ec.capture_id
           JOIN frame f ON f.media_id = c.media_id
           WHERE ec.event_id=? ORDER BY f.id""", (event_id,)).fetchall()
    frames = []
    for f in rows:
        # Stock detectors store every proposal above a 0.01 floor; below classify_min_conf
        # a detection is never classified and never affects priority or fusion, so drawing
        # it would only bury the frame under hundreds of dead boxes.
        floor = web.project.config.classify_min_conf or 0.0
        dets = web.conn.execute(
            "SELECT id, category, conf, bbox_json FROM detection WHERE frame_id=? "
            "AND conf >= ? "
            "AND model_run_id=(SELECT max(model_run_id) FROM frame_analysis "
            "WHERE frame_id=? AND stage='detect' AND state='done') ORDER BY id",
            (f["id"], floor, f["id"])).fetchall()
        boxes = [{"detection_id": d["id"], "category": d["category"], "conf": d["conf"],
                  "bbox": json.loads(d["bbox_json"])} for d in dets
                 if full or d["category"] == "animal"]
        frames.append({"id": f["id"], "t_offset_s": f["t_offset_s"], "boxes": boxes})
    return frames


def _chips(web: WebApp, e: sqlite3.Row, blind: bool) -> list[str]:
    chips = []
    if blind:
        chips.append("no_images_yet")
    if e["time_unknown"]:
        chips.append("time_unknown_chip")
    if web.conn.execute(
            "SELECT 1 FROM event_capture ec JOIN capture c ON c.id=ec.capture_id "
            "WHERE ec.event_id=? AND c.timestamp_quality='fs_fallback' LIMIT 1",
            (e["id"],)).fetchone():
        chips.append("clock_fallback")
    if e["analysis_coverage"] != "complete":
        chips.append("partly_analysed")
    return chips


def _after(ids: list[int], event_id: int, *, wrap: bool) -> int | None:
    """The id after event_id in ids; past the end, the first other id when wrapping."""
    if event_id in ids:
        after = ids[ids.index(event_id) + 1:]
        if after:
            return after[0]
        if not wrap:
            return None
    others = [i for i in ids if i != event_id]
    return others[0] if others else None


def _next_event_id(web: WebApp, user: sqlite3.Row, event_id: int,
                   camera: str | None = None) -> int | None:
    """The pending event after this one in queue order (same camera filter), wrapping to
    what is still pending. Call it before saving, while this event is still in the list."""
    return _after(queue_ids(web.project, role=user["role"], camera=camera), event_id, wrap=True)


def _standing(web: WebApp, event_id: int) -> dict | None:
    action = _latest_action(web.conn, event_id)
    if action is None:
        return None
    labels = [r[0] for r in web.conn.execute(
        "SELECT COALESCE(s.scientific_name, eo.free_text_label) FROM event_observation eo "
        "LEFT JOIN species s ON s.id = eo.species_id WHERE eo.review_action_id=? ORDER BY eo.id",
        (action["id"],))]
    return {"id": action["id"], "action": action["action"], "labels": labels,
            "note": action["note"]}


def _second_review_ids(web: WebApp, user: sqlite3.Row) -> list[int]:
    """Events awaiting this user's blind second review that this role may view."""
    return [q.event_id for q in events_as_queue(
        web.project, awaiting_second_review(web.project, user_id=user["id"]),
        role=user["role"])]


def _view(cache: dict[str, dict], web: WebApp, label: str, lang: str) -> dict:
    if label not in cache:
        cache[label] = asdict(label_view(web.conn, label, lang))
    return cache[label]


def _bands(web: WebApp, event_ids: list[int]) -> dict[int, str | None]:
    """'confident' | 'careful' | None per event, from the project's [review] limits."""
    cfg = web.project.config
    return bands_for_events(web.conn, event_ids, min_score=cfg.confident_score,
                            min_margin=cfg.confident_margin)


def queue_rows(web: WebApp, user: sqlite3.Row, items: list, *, blind: bool = False) -> list[dict]:
    """Queue/grid rows for the client; blind rows carry no model label."""
    lang = _lang(user)
    rows = []
    views: dict[str, dict] = {}  # one species lookup per distinct label, not per row
    bands = {} if blind else _bands(web, [it.event_id for it in items])
    for it in items:
        chips = (["time_unknown_chip"] if it.time_unknown else []) + (
            ["partly_analysed"] if it.analysis_coverage != "complete" else [])
        rows.append({
            "event_id": it.event_id, "priority": it.priority_class, "start_utc": it.start_utc,
            "camera": it.camera_code, "chips": chips, "thumb_frame_id": it.thumb_frame_id,
            "photo_count": it.photo_count,
            "confidence_band": bands.get(it.event_id),
            "top": (_view(views, web, it.top_label, lang)
                    if it.top_label and not blind else None)})
    return rows


@router.get("/queue/cameras")
def queue_cameras(request: Request,
                  user: sqlite3.Row = Depends(require_user)) -> list[str]:  # noqa: B008
    """Cameras with pending events this role may see (the queue's filter menu)."""
    web = web_of(request)
    ids = queue_ids(web.project, role=user["role"])
    if not ids:
        return []
    return [r[0] for r in web.conn.execute(
        "SELECT DISTINCT c.code FROM event e JOIN camera c ON c.id = e.camera_id "
        "WHERE e.id IN (SELECT value FROM json_each(?)) ORDER BY c.code", (json.dumps(ids),))]


@router.get("/queue")
def queue(request: Request, state: str = "pending", camera: str | None = None,
          limit: int | None = Query(default=None, ge=1, le=1000),  # noqa: B008
          offset: int = Query(default=0, ge=0),  # noqa: B008
          sort: Annotated[str, Query(pattern="^(default|careful_first)$")] = "default",
          user: sqlite3.Row = Depends(require_user)) -> list[dict]:  # noqa: B008
    web = web_of(request)
    blind = state == "second_review"
    try:
        if blind:
            items = events_as_queue(web.project, awaiting_second_review(
                web.project, user_id=user["id"]), role=user["role"], camera=camera)
        else:
            items = queue_events(web.project, state=state, role=user["role"], camera=camera)
    except ReviewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if sort == "careful_first" and not blind:
        # Same priority classes, same order within a band; a band only moves an event ahead of
        # confident ones of its own priority class. Nothing is dropped.
        bands = _bands(web, [it.event_id for it in items])
        items = sorted(items, key=lambda it: (
            _PRIORITY_RANK.get(it.priority_class, 9), bands.get(it.event_id) == "confident"))
    page = items[offset:offset + limit] if limit is not None else items[offset:]
    return queue_rows(web, user, page, blind=blind)


@router.get("/queue/counts")
def queue_counts(request: Request, camera: str | None = None,
                 user: sqlite3.Row = Depends(require_user)) -> QueueCounts:  # noqa: B008
    web = web_of(request)
    role = user["role"]
    n = {state: queue_count(web.project, state=state, role=role, camera=camera)
         for state in ("pending", "skipped", "needs_label", "decided", "model_empty")}
    second = len(events_as_queue(web.project, awaiting_second_review(
        web.project, user_id=user["id"]), role=role, camera=camera))
    waiting = restricted_waiting(web.project, camera=camera) if may_view_restricted(role) else None
    return QueueCounts(**n, second_review=second, restricted_waiting=waiting)


def _suggestion_models(web: WebApp, event_id: int) -> dict[int, dict]:
    """The classifier behind each suggestion's run: name, version, mock or not. Nothing else of
    the run is passed on (its JSON can hold file locations)."""
    out: dict[int, dict] = {}
    for r in web.conn.execute(
            "SELECT DISTINCT r.id, r.classifier_json, r.is_mock, "
            "r.hardware_json LIKE '%cached_sample%' AS cached FROM event_suggestion s "
            "JOIN model_run r ON r.id = s.model_run_id WHERE s.event_id=?", (event_id,)):
        try:
            info = json.loads(r["classifier_json"]) if r["classifier_json"] else {}
        except ValueError:
            info = {}
        name, version = info.get("name"), info.get("version")
        out[r["id"]] = {"name": name if isinstance(name, str) else None,
                        "version": version if isinstance(version, str) else None,
                        "is_mock": bool(r["is_mock"]), "cached": bool(r["cached"])}
    return out


def _frames_agree(web: WebApp, frames: list[dict]) -> bool | None:
    """Whether every photo's best animal box got the same top species. None when fewer than
    two photos were classified: one photo cannot agree with itself."""
    tops = []
    for f in frames:
        row = web.conn.execute(
            "SELECT cl.label FROM detection d JOIN classification cl ON cl.detection_id = d.id "
            "AND cl.rank = 1 WHERE d.frame_id=? AND d.category='animal' "
            "ORDER BY d.model_run_id DESC, d.conf DESC LIMIT 1", (f["id"],)).fetchone()
        if row:
            tops.append(canonical_key(row[0]))
    return len(set(tops)) == 1 if len(tops) >= 2 else None


def _visit(ids: list[int], event_id: int) -> tuple[int | None, int | None]:
    """'Visit N of M': this event's place among the events waiting in the same list."""
    if event_id not in ids:
        return None, None
    return ids.index(event_id) + 1, len(ids)


@router.get("/events/{event_id}")
def event_detail(event_id: int, request: Request, mode: str = "review",
                 camera: str | None = None,
                 user: sqlite3.Row = Depends(require_user)) -> dict:  # noqa: B008
    web = web_of(request)
    if mode not in ("review", "second_review"):
        raise HTTPException(status_code=400, detail=f"unknown mode {mode!r}")
    e = _visible_event(web, user, event_id)
    frames = _frames(web, event_id, full=may_view_restricted(user["role"]))
    blind = not frames
    lang = _lang(user)
    can_decide = not event_photos_hidden(web.conn, user["role"], event_id)
    if mode == "second_review":
        # Blind: no model suggestions, no first-reviewer labels, not even accepted vs
        # corrected. Next moves forward through the sample and ends (no loop on Skip).
        ids = _second_review_ids(web, user)
        number, total = _visit(ids, event_id)
        return {
            "id": e["id"], "priority": e["priority_class"], "camera": e["camera_code"],
            "start_utc": e["start_utc"], "end_utc": e["end_utc"],
            "chips": ["second_review_chip", *_chips(web, e, blind)], "blind": blind,
            "frames": frames, "suggestions": [], "standing": None,
            "next_event_id": _after(ids, event_id, wrap=False),
            "mode": "second_review", "can_decide": can_decide,
            "visit_number": number, "visit_total": total, "frames_agree": None,
        }
    # The same blindness without mode=second_review: whoever owes this event a blind second
    # review is not shown the machine's labels or the first reviewer's answer (D-162).
    blind_second = web.conn.execute(
        "SELECT 1 FROM second_review_assignment WHERE event_id=?", (event_id,)
    ).fetchone() is not None and event_id in awaiting_second_review(
        web.project, user_id=user["id"])
    models = {} if blind_second else _suggestion_models(web, event_id)
    suggestions = [] if blind_second else [
        {"id": s["id"], "rank": s["rank"], "score": round(float(s["fused_score"]), 4),
         "label": asdict(label_view(web.conn, s["label"], lang)),
         "model": models.get(s["model_run_id"])}
        for s in web.conn.execute(
            "SELECT id, rank, label, fused_score, model_run_id FROM event_suggestion "
            "WHERE event_id=? ORDER BY rank", (event_id,))]
    pending = queue_ids(web.project, role=user["role"], camera=camera)
    state = e["review_state"]
    # Position among the events waiting in the same list; none once the event is decided.
    waiting = pending if state == "pending" else (
        queue_ids(web.project, state="skipped", role=user["role"], camera=camera)
        if state == "skipped" else [])
    number, total = _visit(waiting, event_id)
    return {
        "id": e["id"], "priority": e["priority_class"], "camera": e["camera_code"],
        "start_utc": e["start_utc"], "end_utc": e["end_utc"],
        "review_state": e["review_state"], "chips": _chips(web, e, blind), "blind": blind,
        "frames": frames, "suggestions": suggestions,
        "standing": None if blind_second else _standing(web, event_id),
        "next_event_id": _after(pending, event_id, wrap=True), "mode": "review",
        "can_decide": can_decide, "visit_number": number, "visit_total": total,
        "frames_agree": _frames_agree(web, frames),
        "model_empty": is_model_empty(web.conn, web.project.config, event_id),
        "put_back": _put_back_standing(web, event_id),
    }


def _put_back_standing(web: WebApp, event_id: int) -> bool:
    """True while a ranger's 'there is an animal' on a rule-empty event stands."""
    row = web.conn.execute("SELECT action FROM empty_decision WHERE event_id=? "
                           "ORDER BY id DESC LIMIT 1", (event_id,)).fetchone()
    return bool(row and row["action"] == "not_empty")


@router.get("/events/{event_id}/history")
def event_history(event_id: int, request: Request,
                  user: sqlite3.Row = Depends(require_user)) -> HistoryOut:  # noqa: B008
    """Everything done to the event, oldest first. An event waiting for this person's blind
    second review answers 404: its history would show them the first reviewer's labels."""
    web = web_of(request)
    _visible_event(web, user, event_id)
    if event_id in awaiting_second_review(web.project, user_id=user["id"]):
        raise HTTPException(status_code=404, detail="event not found")
    items: list[HistoryItem] = []
    for a in web.conn.execute(
            "SELECT ra.id, ra.action, ra.at, ra.note, ra.supersedes_id, u.name AS by, "
            "EXISTS (SELECT 1 FROM review_action n WHERE n.supersedes_id = ra.id) AS undone "
            "FROM review_action ra JOIN app_user u ON u.id = ra.user_id "
            "WHERE ra.event_id=? ORDER BY ra.id", (event_id,)).fetchall():
        labels = [r[0] for r in web.conn.execute(
            "SELECT COALESCE(s.scientific_name, eo.free_text_label) FROM event_observation eo "
            "LEFT JOIN species s ON s.id = eo.species_id WHERE eo.review_action_id=? "
            "ORDER BY eo.id", (a["id"],))]
        rejected = [r[0] for r in web.conn.execute(
            "SELECT COALESCE(s.scientific_name, er.free_text_label) FROM event_rejection er "
            "LEFT JOIN species s ON s.id = er.species_id WHERE er.review_action_id=? "
            "ORDER BY er.id", (a["id"],))]
        marker = a["supersedes_id"] is not None
        items.append(HistoryItem(
            id=a["id"], kind="undo" if marker else a["action"], at=a["at"], by=a["by"],
            labels=labels, rejected=rejected, note=None if marker else a["note"],
            undone=bool(a["undone"]), undoes_id=a["supersedes_id"]))
    for r in web.conn.execute(
            "SELECT sr.id, sr.at, sr.labels_json, sr.agrees, u.name AS by FROM second_review sr "
            "JOIN app_user u ON u.id = sr.reviewer_id WHERE sr.event_id=? ORDER BY sr.id",
            (event_id,)).fetchall():
        items.append(HistoryItem(
            id=r["id"], kind="second_review", at=r["at"], by=r["by"],
            labels=list(json.loads(r["labels_json"])), rejected=[], note=None, undone=False,
            undoes_id=None, agrees=bool(r["agrees"])))
    items.sort(key=lambda i: i.at)  # stable: same second keeps actions before second reviews
    return HistoryOut(items=items)


NOTE_MAX = 500


class DecisionBody(BaseModel):
    kind: str
    labels: list[Annotated[str, StringConstraints(max_length=MAX_LABEL)]] = Field(
        default_factory=list, max_length=MAX_LABELS)
    # Free text kept with the decision, forever (history is append-only): trimmed, at most 500.
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=NOTE_MAX)] | None = (
        None)
    wrong_ids: list[int] = Field(default_factory=list)
    counts: dict[str, int] | None = None
    detection_id: int | None = None
    # The standing action this decision replaces (null: none). When sent, a mismatch is a
    # 409, so a repeated POST or a decision on an event someone else just changed is refused.
    expected_action_id: int | None = None


def _changed(web: WebApp, event_id: int, body: BaseModel, field: str) -> bool:
    if field not in body.model_fields_set:
        return False
    standing = _latest_action(web.conn, event_id)
    return (standing["id"] if standing else None) != getattr(body, field)


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


@router.post("/events/{event_id}/decision", response_model=None)
def decision(event_id: int, body: DecisionBody, request: Request, camera: str | None = None,
             user: sqlite3.Row = Depends(require_csrf)) -> dict | JSONResponse:  # noqa: B008
    web = web_of(request)
    _visible_event(web, user, event_id, write=True)
    if _changed(web, event_id, body, "expected_action_id"):
        return _error(409, "this event changed since you opened it; it has been reloaded")
    next_id = _next_event_id(web, user, event_id, camera)
    if body.kind != "skip" and not _frames(web, event_id):
        return _error(409, "no images to judge yet: only Skip is possible")
    suggestions = [(r["id"], r["label"]) for r in web.conn.execute(
        "SELECT id, label FROM event_suggestion WHERE event_id=?", (event_id,))]
    try:
        action, labels, rejected = resolve_decision(
            body.kind, suggestions, body.labels, body.wrong_ids, body.detection_id)
        action_id = record_review(
            web.project, event_id, action, user_id=user["id"], labels=labels,
            rejected_suggestion_ids=rejected or None, detection_id=body.detection_id,
            note=body.note or None,
            counts=body.counts if action in ("accept", "correct") else None,
            actor=f"web:{user['name']}")
    except ReviewError as exc:
        return _error(400, str(exc))
    return {"action_id": action_id, "next_event_id": next_id}


class UndoBody(BaseModel):
    action_id: int | None = None  # the decision being undone; refused if no longer standing


@router.post("/events/{event_id}/put-back", response_model=None)
def put_back_event(event_id: int, request: Request,
                   user: sqlite3.Row = Depends(require_csrf)) -> dict | JSONResponse:  # noqa: B008
    """'There is an animal': an event the empty-frame rule marked empty returns to the queue.
    Appends a decision (D-220); same visibility and CSRF rules as any decision."""
    web = web_of(request)
    _visible_event(web, user, event_id, write=True)
    try:
        put_back(web.project, event_id, user_id=user["id"], actor=f"web:{user['name']}")
    except RestoreError as exc:
        return _error(409, str(exc))
    return {"event_id": event_id}


@router.post("/events/{event_id}/put-back/undo", response_model=None)
def undo_put_back_event(event_id: int, request: Request,
                        user: sqlite3.Row = Depends(require_csrf),  # noqa: B008
                        ) -> dict | JSONResponse:
    web = web_of(request)
    _visible_event(web, user, event_id, write=True)
    try:
        undo_put_back(web.project, event_id, user_id=user["id"], actor=f"web:{user['name']}")
    except RestoreError as exc:
        return _error(409, str(exc))
    return {"event_id": event_id}


@router.post("/events/{event_id}/undo", response_model=None)
def undo(event_id: int, request: Request, body: UndoBody | None = None,
         user: sqlite3.Row = Depends(require_csrf)) -> dict | JSONResponse:  # noqa: B008
    web = web_of(request)
    _visible_event(web, user, event_id, write=True)
    if body is not None and _changed(web, event_id, body, "action_id"):
        return _error(409, "someone changed this event since; nothing was undone")
    try:
        action_id = undo_last(web.project, event_id, user_id=user["id"],
                              actor=f"web:{user['name']}")
    except ReviewError as exc:
        return _error(409, str(exc))
    return {"action_id": action_id}


class SecondReviewBody(BaseModel):
    labels: list[Annotated[str, StringConstraints(max_length=MAX_LABEL)]] = Field(
        default_factory=list, max_length=MAX_LABELS)


@router.post("/events/{event_id}/second-review", response_model=None)
def second_review(event_id: int, body: SecondReviewBody, request: Request,
                  user: sqlite3.Row = Depends(require_csrf),  # noqa: B008
                  ) -> dict | JSONResponse:
    web = web_of(request)
    _visible_event(web, user, event_id, write=True)
    labels = [x.strip() for x in body.labels if x.strip()]
    if not labels:
        return _error(400, "pick at least one species")
    if not web.conn.execute("SELECT 1 FROM second_review_assignment WHERE event_id=?",
                            (event_id,)).fetchone():
        return _error(409, "this event is not in the second-review sample")
    if web.conn.execute("SELECT 1 FROM second_review WHERE event_id=?", (event_id,)).fetchone():
        return _error(409, "this event already has a second review")
    if not _frames(web, event_id):
        return _error(409, "no images to judge yet")
    next_id = _after(_second_review_ids(web, user), event_id, wrap=False)
    try:
        agrees = record_second_review(web.project, event_id, user_id=user["id"], labels=labels)
    except ReviewError as exc:
        return _error(400, str(exc))
    return {"agrees": agrees, "next_event_id": next_id}
