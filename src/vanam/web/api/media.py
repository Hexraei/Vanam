"""Frame images and thumbnails, served only through role and restriction checks (step 8)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from PIL import UnidentifiedImageError

from vanam.review import event_is_restricted, may_view_restricted
from vanam.web.api.deps import require_user, web_of
from vanam.web.session import WebApp
from vanam.web.thumbs import thumbnail_for

router = APIRouter()
# Never stored by the browser: on a shared laptop a cached frame would reach the next user
# without the role check running.
CACHE = {"Cache-Control": "private, no-store"}


def frame_is_restricted(conn: sqlite3.Connection, frame_id: int) -> bool:
    """Restricted if any capture of the frame's media is restricted, or sits in an event with
    a person or vehicle (the same media can belong to several captures and events)."""
    if conn.execute(
            "SELECT 1 FROM frame f JOIN capture c ON c.media_id=f.media_id "
            "WHERE f.id=? AND c.restricted=1 LIMIT 1", (frame_id,)).fetchone():
        return True
    events = conn.execute(
        "SELECT DISTINCT ec.event_id FROM frame f JOIN capture c ON c.media_id=f.media_id "
        "JOIN event_capture ec ON ec.capture_id=c.id WHERE f.id=?", (frame_id,)).fetchall()
    return any(event_is_restricted(conn, e[0]) for e in events)


def frame_is_checked(conn: sqlite3.Connection, frame_id: int) -> bool:
    """True once a real (not mock) model has finished looking for people in this frame. Until
    then nothing marks the photo as restricted, so it must not count as unrestricted (D-065)."""
    return conn.execute(
        "SELECT 1 FROM frame_analysis a JOIN model_run r ON r.id=a.model_run_id "
        "WHERE a.frame_id=? AND a.stage='detect' AND a.state='done' AND r.is_mock=0 LIMIT 1",
        (frame_id,)).fetchone() is not None


def event_photos_hidden(conn: sqlite3.Connection, role: str | None, event_id: int) -> bool:
    """True if this role could not open at least one photo of the event (the same rule as the
    photo route). An event with no photos hides nothing."""
    if may_view_restricted(role):
        return False
    if event_is_restricted(conn, event_id):
        return True
    frames = conn.execute(
        "SELECT DISTINCT f.id FROM event_capture ec JOIN capture c ON c.id=ec.capture_id "
        "JOIN frame f ON f.media_id=c.media_id WHERE ec.event_id=?", (event_id,)).fetchall()
    return any(not frame_is_checked(conn, f[0]) or frame_is_restricted(conn, f[0])
               for f in frames)


def _frame_source(web: WebApp, user: sqlite3.Row, frame_id: int) -> Path:
    row = web.conn.execute(
        "SELECT f.frame_relpath, m.stored_relpath, m.kind FROM frame f "
        "JOIN media m ON m.id=f.media_id WHERE f.id=?", (frame_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="frame not found")
    if not may_view_restricted(user["role"]) and (
            not frame_is_checked(web.conn, frame_id) or frame_is_restricted(web.conn, frame_id)):
        # The same answer as an id that does not exist: ids are sequential and easy to guess.
        raise HTTPException(status_code=404, detail="frame not found")
    # An image is its own frame (frame_relpath NULL); videos use extracted JPEGs.
    relpath = row["frame_relpath"] or (row["stored_relpath"] if row["kind"] == "image" else None)
    if relpath is None:
        raise HTTPException(status_code=404, detail="frame not found")
    root = web.project.root.resolve()
    path = (root / relpath).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="frame not found")
    return path


@router.get("/frames/{frame_id}")
def frame(frame_id: int, request: Request,
          user: sqlite3.Row = Depends(require_user)) -> FileResponse:  # noqa: B008
    path = _frame_source(web_of(request), user, frame_id)
    return FileResponse(path, media_type="image/jpeg", headers=CACHE)


@router.get("/frames/{frame_id}/thumb")
def thumb(frame_id: int, request: Request,
          user: sqlite3.Row = Depends(require_user)) -> FileResponse:  # noqa: B008
    web = web_of(request)
    source = _frame_source(web, user, frame_id)
    try:
        out = thumbnail_for(web.project, frame_id, source)
    except (OSError, UnidentifiedImageError) as exc:
        raise HTTPException(status_code=404, detail="frame not readable") from exc
    return FileResponse(out, media_type="image/jpeg", headers=CACHE)
