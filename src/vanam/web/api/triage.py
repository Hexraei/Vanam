"""Grid triage routes: summary, a page of eligible events, batch decide and batch undo."""

from __future__ import annotations

import sqlite3
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from vanam import triage
from vanam.review import (
    ReviewError,
    _latest_action,
    record_review,
    undo_last,
)
from vanam.species import label_view
from vanam.web.api.deps import require_csrf, require_user, web_of
from vanam.web.api.media import event_photos_hidden
from vanam.web.api.review import _lang, queue_rows
from vanam.web.api.schemas import MAX_LABEL

router = APIRouter()

MAX_BATCH = 200


@router.get("/triage")
def summary(request: Request, user: sqlite3.Row = Depends(require_user)) -> dict:  # noqa: B008
    web = web_of(request)
    s = triage.summary(web.project, role=user["role"])
    lang = _lang(user)
    return {"empty": s["empty"],
            "species": [{"raw": label, "count": n,
                         "label": asdict(label_view(web.conn, label, lang))}
                        for label, n in s["species"]]}


@router.get("/triage/events")
def events(request: Request, kind: str, label: str | None = None, limit: int = 60,
           offset: int = 0, user: sqlite3.Row = Depends(require_user)) -> dict:  # noqa: B008
    web = web_of(request)
    try:
        total, items = triage.triage_events(web.project, kind, role=user["role"], label=label,
                                            limit=max(1, min(limit, MAX_BATCH)),
                                            offset=max(0, offset))
    except ReviewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"total": total, "rows": queue_rows(web, user, items)}


class DecideBody(BaseModel):
    kind: str
    label: str | None = Field(default=None, max_length=MAX_LABEL)
    event_ids: list[int] = Field(min_length=1, max_length=MAX_BATCH)


def _hidden(conn: sqlite3.Connection, user: sqlite3.Row, event_id: int) -> bool:
    return event_photos_hidden(conn, user["role"], event_id)


@router.post("/triage/decide")
def decide(body: DecideBody, request: Request,
           user: sqlite3.Row = Depends(require_csrf)) -> dict:  # noqa: B008
    """Each event is re-checked and saved on its own; ineligible ones are reported, not
    saved, so a stale grid can never decide an event that changed meanwhile."""
    web = web_of(request)
    if body.kind not in triage.KINDS or (body.kind == "species" and not body.label):
        raise HTTPException(status_code=400, detail="unknown triage decision")
    saved, refused = [], []
    for eid in dict.fromkeys(body.event_ids):
        # A hidden event and an id that does not exist get the same answer.
        if _hidden(web.conn, user, eid) or web.conn.execute(
                "SELECT 1 FROM event WHERE id=?", (eid,)).fetchone() is None:
            refused.append({"event_id": eid, "error": "not found"})
            continue
        if not triage.eligible(web.project, eid, body.kind, role=user["role"],
                               label=body.label):
            refused.append({"event_id": eid, "error": "no longer fits this grid"})
            continue
        try:
            action_id = record_review(
                web.project, eid, "mark_empty" if body.kind == "empty" else "accept",
                user_id=user["id"], labels=None if body.kind == "empty" else [body.label or ""],
                actor=f"web:{user['name']}:triage")
        except ReviewError as exc:
            refused.append({"event_id": eid, "error": str(exc)})
            continue
        saved.append({"event_id": eid, "action_id": action_id})
    return {"saved": saved, "refused": refused}


class UndoItem(BaseModel):
    event_id: int
    action_id: int


class UndoBody(BaseModel):
    actions: list[UndoItem] = Field(min_length=1, max_length=MAX_BATCH)


@router.post("/triage/undo")
def undo(body: UndoBody, request: Request,
         user: sqlite3.Row = Depends(require_csrf)) -> dict:  # noqa: B008
    """Undo a batch: only events whose standing decision is still the one this batch saved."""
    web = web_of(request)
    undone, refused = [], []
    for item in body.actions:
        standing = _latest_action(web.conn, item.event_id)
        if _hidden(web.conn, user, item.event_id) or standing is None \
                or standing["id"] != item.action_id:
            refused.append({"event_id": item.event_id,
                            "error": "changed since; left as it is"})
            continue
        undo_last(web.project, item.event_id, user_id=user["id"],
                  actor=f"web:{user['name']}:triage")
        undone.append(item.event_id)
    return {"undone": undone, "refused": refused}
