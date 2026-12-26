"""Archive API (D-090 to D-095): possible empties, manual archive, restore, random audit, policy.

Thin routes over main's own archive code. "Archived" is a state in the database: no file moves
and none is deleted. A manual archive is one person's choice to set an event aside. It is not a
statement that a human confirmed the event to be empty, so no review_action is written for it.
Nothing here can switch auto-archive on.
"""

from __future__ import annotations

import json
import math
import secrets
import sqlite3
import tomllib

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from vanam.archive.audit_sample import AUDIT_RESULTS, draw_sample, record_result
from vanam.archive.policy import ArchiveError, restore_event
from vanam.config import CONFIG_FILE
from vanam.db.repo import audit, transaction
from vanam.review import (
    RESTRICTED_SQL,
    active_run_id,
    event_is_restricted,
    events_as_queue,
    may_view_restricted,
)
from vanam.timeutil import now_utc
from vanam.web.api.deps import require_csrf, require_user, web_of
from vanam.web.api.media import frame_is_checked, frame_is_restricted
from vanam.web.api.review import queue_rows
from vanam.web.session import WebApp

router = APIRouter(prefix="/archive")

ARCHIVE_ROLES = ("ranger", "range_officer", "admin")
AUDIT_ROLES = ("range_officer", "admin")  # as the CLI asks for audit-record (D-041)
MAX_BATCH = 200
FOUND = ("animal_found", "person_found", "vehicle_found")
# archive_decision wants a calibration id and a threshold. A manual archive has no calibration, and
# only events without any box at any score qualify: this marker and 0.0 say exactly that (D-090).
MANUAL = "manual"

_EVENT_FRAMES = """event_capture ec JOIN capture c ON c.id = ec.capture_id
    JOIN frame f ON f.media_id = c.media_id WHERE ec.event_id = e.id"""
_DONE = """SELECT 1 FROM frame_analysis fa JOIN model_run mr ON mr.id = fa.model_run_id
    WHERE fa.frame_id = f.id AND fa.stage = 'detect' AND fa.state = 'done'"""
_NOT_ANALYSED = f"EXISTS (SELECT 1 FROM {_EVENT_FRAMES} AND NOT EXISTS ({_DONE}))"
_PENDING = f"""e.grouping_run_id = ? AND e.review_state = 'pending'
    AND EXISTS (SELECT 1 FROM {_EVENT_FRAMES}) AND (? = 0 OR NOT {RESTRICTED_SQL})"""
# A possible empty: no box at any score in any run, every photo analysed, and no audit has found
# something in it. frame_analysis is the proof that a photo was analysed. event.analysis_coverage
# cannot be used: fusion leaves it at 'none' for an event without any detection (D-091).
_EMPTY = f"""{_PENDING} AND e.priority_class <> 'protection' AND e.has_person = 0
    AND e.has_vehicle = 0 AND NOT {_NOT_ANALYSED}
    AND NOT EXISTS (SELECT 1 FROM event_suggestion s WHERE s.event_id = e.id)
    AND NOT EXISTS (SELECT 1 FROM {_EVENT_FRAMES}
        AND EXISTS (SELECT 1 FROM detection d WHERE d.frame_id = f.id))
    AND NOT EXISTS (SELECT 1 FROM {_EVENT_FRAMES} AND EXISTS (
        SELECT 1 FROM archive_decision ad WHERE ad.frame_id = f.id
        AND ad.audit_result IN ('animal_found', 'person_found', 'vehicle_found')))"""
# Rangers get no photo that a real model has not checked (D-065), so they cannot judge these.
_UNCHECKED = f"""EXISTS (SELECT 1 FROM {_EVENT_FRAMES}
    AND NOT EXISTS ({_DONE} AND mr.is_mock = 0))"""


def _need(user: sqlite3.Row, roles: tuple[str, ...]) -> sqlite3.Row:
    if user["role"] not in roles:
        raise HTTPException(status_code=403, detail="your role cannot do this in the archive")
    return user


def require_archiver(user: sqlite3.Row = Depends(require_csrf)) -> sqlite3.Row:  # noqa: B008
    return _need(user, ARCHIVE_ROLES)


def require_auditor(user: sqlite3.Row = Depends(require_user)) -> sqlite3.Row:  # noqa: B008
    return _need(user, AUDIT_ROLES)


def require_auditor_csrf(user: sqlite3.Row = Depends(require_csrf)) -> sqlite3.Row:  # noqa: B008
    return _need(user, AUDIT_ROLES)


def _refuse(status: int, code: str, message: str, **extra: object) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}, **extra},
                        status_code=status)


# --- policy values: never a silent default ---------------------------------------------------

def _settings(web: WebApp) -> dict:
    """The two open policy values, or None. The keys are new on purpose: the project template
    writes audit_sample_size = 30, which nobody in the division chose (D-093)."""
    try:
        text = (web.project.root / CONFIG_FILE).read_text(encoding="utf-8")
        table = tomllib.loads(text).get("archive", {})
    except (OSError, ValueError):
        table = {}
    size, limit = table.get("audit_sample_photos"), table.get("miss_rate_limit")
    size_ok = isinstance(size, int) and not isinstance(size, bool) and 1 <= size <= 10000
    limit_ok = isinstance(limit, int | float) and not isinstance(limit, bool) and 0 < limit < 1
    return {"audit_sample_photos": size if size_ok else None,
            "miss_rate_limit": float(limit) if limit_ok else None}


@router.get("/policy")
def policy(request: Request, user: sqlite3.Row = Depends(require_user)) -> dict:  # noqa: B008
    """Read-only. No route or setting changes "off"."""
    return {"state": "off", **_settings(web_of(request))}


# --- possible empties ------------------------------------------------------------------------

def _args(web: WebApp, role: str) -> list:
    """The active grouping run (-1 matches nothing), and whether to hide restricted events."""
    return [active_run_id(web.conn) or -1, 0 if may_view_restricted(role) else 1]


def _candidate_where(web: WebApp, role: str) -> tuple[str, list]:
    where = _EMPTY if may_view_restricted(role) else f"{_EMPTY} AND NOT {_UNCHECKED}"
    return where, _args(web, role)


def _count(web: WebApp, where: str, args: list) -> int:
    return int(web.conn.execute(f"SELECT count(*) FROM event e WHERE {where}", args).fetchone()[0])


def _rows(web: WebApp, user: sqlite3.Row, ids: list[int]) -> list[dict]:
    rows = queue_rows(web, user, events_as_queue(web.project, ids, role=user["role"]))
    for row in rows:
        row["frame_ids"] = [r[0] for r in web.conn.execute(
            f"SELECT DISTINCT f.id FROM event e, {_EVENT_FRAMES} AND e.id = ? ORDER BY f.id",
            (row["event_id"],))]
    return rows


def _page(limit: int, offset: int) -> tuple[int, int]:
    return max(1, min(limit, MAX_BATCH)), max(0, offset)


@router.get("/candidates")
def candidates(request: Request, limit: int = 60, offset: int = 0,
               user: sqlite3.Row = Depends(require_user)) -> dict:  # noqa: B008
    web = web_of(request)
    where, args = _candidate_where(web, user["role"])
    ids = [r[0] for r in web.conn.execute(
        f"""SELECT e.id FROM event e LEFT JOIN camera cam ON cam.id = e.camera_id WHERE {where}
            ORDER BY cam.code IS NULL, cam.code, e.start_utc IS NULL, e.start_utc, e.id
            LIMIT ? OFFSET ?""", [*args, *_page(limit, offset)])]
    sees_all = may_view_restricted(user["role"])
    waiting = 0 if sees_all else _count(
        web, f"{_EMPTY} AND {_UNCHECKED}", args)
    partly = _count(web, f"{_PENDING} AND {_NOT_ANALYSED}", args)
    return {"total": _count(web, where, args), "rows": _rows(web, user, ids),
            "not_fully_analysed": partly, "photos_not_checked": waiting}


class ArchiveBody(BaseModel):
    event_ids: list[int] = Field(min_length=1, max_length=MAX_BATCH)


def _can_see_photos(web: WebApp, user: sqlite3.Row, event_id: int) -> bool:
    if may_view_restricted(user["role"]):
        return True
    frames = [r[0] for r in web.conn.execute(
        f"SELECT DISTINCT f.id FROM event e, {_EVENT_FRAMES} AND e.id = ?", (event_id,))]
    return all(frame_is_checked(web.conn, f) and not frame_is_restricted(web.conn, f)
               for f in frames)


@router.post("/events", response_model=None)
def archive_events(body: ArchiveBody, request: Request,
                   user: sqlite3.Row = Depends(require_archiver),  # noqa: B008
                   ) -> dict | JSONResponse:
    """Archive the ticked events, all or none: each is checked again inside the transaction."""
    web = web_of(request)
    conn = web.conn
    ids = list(dict.fromkeys(body.event_ids))
    archived = []
    with transaction(conn):
        where, args = _candidate_where(web, user["role"])
        fits = {r[0] for r in conn.execute(
            f"SELECT e.id FROM event e WHERE {where} "
            "AND e.id IN (SELECT value FROM json_each(?))", [*args, json.dumps(ids)])}
        changed = [i for i in ids if i not in fits or not _can_see_photos(web, user, i)]
        for event_id in [] if changed else ids:
            conn.execute(
                "INSERT INTO archive_decision(capture_id, frame_id, model_run_id, "
                "calibration_id, threshold, decided_at) "
                "SELECT min(c.id), f.id, (SELECT max(fa.model_run_id) FROM frame_analysis fa "
                "WHERE fa.frame_id = f.id AND fa.stage = 'detect' AND fa.state = 'done'), "
                f"?, 0.0, ? FROM event e, {_EVENT_FRAMES} AND e.id = ? GROUP BY f.id",
                (MANUAL, now_utc(), event_id))
            conn.execute("UPDATE event SET review_state='archived_auto' WHERE id=?", (event_id,))
            # A person's choice hangs on this grouping, so it is frozen like after a review.
            conn.execute("UPDATE grouping_run SET has_reviews=1 WHERE id="
                         "(SELECT grouping_run_id FROM event WHERE id=?)", (event_id,))
            audit(conn, f"web:{user['name']}", "manual_archive", "event", event_id,
                  before={"state": "pending"}, after={"user_id": user["id"]})
            archived.append({"event_id": event_id, "archive_id": conn.execute(
                "SELECT last_insert_rowid()").fetchone()[0]})
    if changed:
        return _refuse(409, "candidates_changed", "some events changed; nothing was archived",
                       event_ids=changed)
    return {"archived": archived}


# --- the archive -----------------------------------------------------------------------------

def _archive_log(conn: sqlite3.Connection, event_ids: list[int]) -> dict[int, dict]:
    """How each event last got into the archive, from the append-only audit log."""
    out = {}
    for r in conn.execute(
            """SELECT l.id, l.at, l.action, l.entity_id, l.after_json FROM audit_log l
               WHERE l.id IN (SELECT max(id) FROM audit_log WHERE entity = 'event'
                   AND action IN ('manual_archive', 'auto_archive')
                   AND entity_id IN (SELECT value FROM json_each(?)) GROUP BY entity_id)""",
            (json.dumps(event_ids),)):
        manual = r["action"] == "manual_archive"
        out[r["entity_id"]] = {"archive_id": r["id"], "archived_at": r["at"], "manual": manual,
                               "user_id": json.loads(r["after_json"])["user_id"]
                               if manual else None}
    return out


@router.get("/events")
def archived_events(request: Request, limit: int = 60, offset: int = 0,
                    user: sqlite3.Row = Depends(require_user)) -> dict:  # noqa: B008
    web = web_of(request)
    where = ("e.grouping_run_id = ? AND e.review_state = 'archived_auto' "
             f"AND (? = 0 OR NOT {RESTRICTED_SQL})")
    args = _args(web, user["role"])
    ids = [r[0] for r in web.conn.execute(
        f"SELECT e.id FROM event e WHERE {where} ORDER BY e.start_utc DESC, e.id DESC "
        "LIMIT ? OFFSET ?", [*args, *_page(limit, offset)])]
    log = _archive_log(web.conn, ids)
    names = {r["id"]: r["name"] for r in web.conn.execute("SELECT id, name FROM app_user")}
    rows = _rows(web, user, ids)
    for row in rows:
        how = log.get(row["event_id"])
        manual = bool(how and how["manual"])
        row.update(archive_id=how["archive_id"] if how else None,
                   archived_at=how["archived_at"] if how else None, manual=manual,
                   archived_by=names.get(how["user_id"]) if how else None,
                   can_restore=how is not None and _may_restore(user, manual))
    return {"total": _count(web, where, args), "rows": rows}


def _may_restore(user: sqlite3.Row, manual: bool) -> bool:
    """An auto-archived event needs an officer, as in the CLI (D-041)."""
    return user["role"] in (ARCHIVE_ROLES if manual else AUDIT_ROLES)


class RestoreItem(BaseModel):
    event_id: int
    archive_id: int  # the archive action being reversed; refused if it is no longer the latest


class RestoreBody(BaseModel):
    items: list[RestoreItem] = Field(min_length=1, max_length=MAX_BATCH)


@router.post("/restore")
def restore(body: RestoreBody, request: Request,
            user: sqlite3.Row = Depends(require_archiver)) -> dict:  # noqa: B008
    """Return events to review. Each is one logged action; Undo after an archive uses this too."""
    web = web_of(request)
    log = _archive_log(web.conn, [i.event_id for i in body.items])
    restored, refused = [], []
    for item in body.items:
        how = log.get(item.event_id)
        hidden = (not may_view_restricted(user["role"])
                  and event_is_restricted(web.conn, item.event_id))
        if how is None or hidden:
            refused.append({"event_id": item.event_id, "error": "not found"})
        elif not _may_restore(user, how["manual"]):
            refused.append({"event_id": item.event_id, "error": "an officer must restore this"})
        elif how["archive_id"] != item.archive_id:
            refused.append({"event_id": item.event_id, "error": "changed since; left as it is"})
        else:
            try:
                restore_event(web.project, item.event_id, user_id=user["id"],
                              actor=f"web:{user['name']}")
            except ArchiveError as exc:
                refused.append({"event_id": item.event_id, "error": str(exc)})
                continue
            restored.append(item.event_id)
    return {"restored": restored, "refused": refused}


# --- random audit ----------------------------------------------------------------------------

def exact_interval(hits: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """The exact binomial (Clopper-Pearson) interval, by bisection on the binomial tail."""
    if not 0 <= hits <= n or n < 1:
        raise ValueError("need 0 <= hits <= n and n >= 1")
    tail = (1.0 - level) / 2.0

    def at_most(k: int, p: float) -> float:
        logs = (math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
                + i * math.log(p) + (n - i) * math.log1p(-p) for i in range(k + 1))
        return math.fsum(math.exp(x) for x in logs)

    def solve(k: int, target: float) -> float:
        lo, hi = 0.0, 1.0  # at_most(k, p) falls as p grows
        for _ in range(50):
            mid = (lo + hi) / 2.0
            lo, hi = (mid, hi) if at_most(k, mid) > target else (lo, mid)
        return (lo + hi) / 2.0

    return (0.0 if hits == 0 else solve(hits - 1, 1.0 - tail),
            1.0 if hits == n else solve(hits, tail))


def _undrawn(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT count(*) FROM archive_decision WHERE restored_at IS NULL "
                            "AND audit_sampled = 0").fetchone()[0])


def _event_of(conn: sqlite3.Connection, capture_id: int) -> int | None:
    row = conn.execute(
        "SELECT e.id FROM event_capture ec JOIN event e ON e.id = ec.event_id "
        "WHERE ec.capture_id = ? ORDER BY e.grouping_run_id = ? DESC, e.id DESC LIMIT 1",
        (capture_id, active_run_id(conn) or -1)).fetchone()
    return int(row[0]) if row else None


def _sample(web: WebApp, row: sqlite3.Row, limit: float | None) -> tuple[dict, list[sqlite3.Row]]:
    drawn = json.loads(row["after_json"])
    items = web.conn.execute(
        """SELECT ad.*, mr.is_mock FROM archive_decision ad
           JOIN model_run mr ON mr.id = ad.model_run_id
           WHERE ad.id IN (SELECT value FROM json_each(?))""",
        (json.dumps(drawn["decision_ids"]),)).fetchall()
    by_id = {i["id"]: i for i in items}
    items = [by_id[i] for i in drawn["decision_ids"]]  # in the order they were drawn
    answers = [i["audit_result"] for i in items if i["audit_result"] is not None]
    mock = any(i["is_mock"] for i in items)
    out = {"id": row["id"], "drawn_at": row["at"], "population": drawn["population"],
           "drawn": len(items), "answered": len(answers), "mock": mock, "counts": None,
           "found": None, "interval": None, "limit_shown_met": None}
    if len(answers) == len(items):  # no rate from an unfinished sample
        found = sum(a in FOUND for a in answers)
        low, high = exact_interval(found, len(items))
        out.update(counts={r: answers.count(r) for r in AUDIT_RESULTS}, found=found,
                   interval={"low": low, "high": high},
                   limit_shown_met=None if limit is None else high <= limit and not mock)
    return out, items


def _drawn_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT id, at, after_json FROM audit_log "
                        "WHERE action = 'archive_audit_drawn' ORDER BY id DESC").fetchall()


def _audit_view(web: WebApp, user: sqlite3.Row) -> dict:
    settings = _settings(web)
    samples, todo = [], []
    for row in _drawn_rows(web.conn):
        summary, items = _sample(web, row, settings["miss_rate_limit"])
        samples.append(summary)
        waiting = [i for i in items if i["audit_result"] is None]
        events = {i["id"]: _event_of(web.conn, i["capture_id"]) for i in waiting}
        log = _archive_log(web.conn, [e for e in events.values() if e is not None])
        for i in waiting:
            event_id = events[i["id"]]
            how = log.get(event_id) if event_id is not None else None
            todo.append({"id": i["id"], "frame_id": i["frame_id"], "event_id": event_id,
                         "archived_by_you": bool(how and how["user_id"] == user["id"])})
    return {**settings, "not_drawn_yet": _undrawn(web.conn), "samples": samples, "todo": todo}


@router.get("/audit")
def audit_view(request: Request,
               user: sqlite3.Row = Depends(require_auditor)) -> dict:  # noqa: B008
    return _audit_view(web_of(request), user)


@router.post("/audit", response_model=None)
def draw(request: Request,
         user: sqlite3.Row = Depends(require_auditor_csrf),  # noqa: B008
         ) -> dict | JSONResponse:
    """Draw a random sample of archived photos with main's draw_sample. One at a time."""
    web = web_of(request)
    size = _settings(web)["audit_sample_photos"]
    if size is None:
        return _refuse(422, "sample_size_not_set", "the audit sample size is not configured")
    if _audit_view(web, user)["todo"]:
        return _refuse(409, "audit_open", "the current sample is not finished")
    population = _undrawn(web.conn)
    if population == 0:
        return _refuse(409, "nothing_to_draw", "there is no archived photo left to draw")
    seed = secrets.randbits(53)  # kept, so that the draw can be repeated
    actor = f"web:{user['name']}"
    ids = draw_sample(web.project, size=size, seed=seed, actor=actor).decision_ids
    with transaction(web.conn):
        audit(web.conn, actor, "archive_audit_drawn", "archive_decision", None,
              after={"decision_ids": ids, "population": population, "seed": seed,
                     "size": size, "user_id": user["id"]})
    return _audit_view(web, user)


class ResultBody(BaseModel):
    result: str


def _hide_photo(conn: sqlite3.Connection, frame_id: int, event_id: int | None,
                actor: str, result: str) -> None:
    """A person or vehicle was found: hide the photo from rangers wherever it occurs, and put the
    event with the others that need protection review."""
    with transaction(conn):
        conn.execute("UPDATE capture SET restricted=1 WHERE media_id="
                     "(SELECT media_id FROM frame WHERE id=?)", (frame_id,))
        conn.execute("UPDATE event SET priority_class='protection' WHERE id=?", (event_id,))
        audit(conn, actor, "archive_audit_restricted", "event", event_id,
              after={"frame_id": frame_id, "result": result})


@router.post("/audit/{decision_id}/result", response_model=None)
def result(decision_id: int, body: ResultBody, request: Request,
           user: sqlite3.Row = Depends(require_auditor_csrf),  # noqa: B008
           ) -> dict | JSONResponse:
    """Record what one drawn photo shows, once. A find also returns the event to review. The order
    matters: if the server stops midway, the photo is hidden and back in review, and the answer is
    still open, never the other way round."""
    web = web_of(request)
    conn = web.conn
    if body.result not in AUDIT_RESULTS:
        return _refuse(422, "unknown_result", "unknown audit result")
    item = conn.execute("SELECT * FROM archive_decision WHERE id=? AND audit_sampled=1",
                        (decision_id,)).fetchone()
    if item is None:
        raise HTTPException(status_code=404, detail="not in an audit sample")
    if item["audit_result"] is not None:
        return _refuse(409, "already_answered", "this photo already has an answer")
    actor = f"web:{user['name']}"
    event_id = _event_of(conn, item["capture_id"])
    if body.result in ("person_found", "vehicle_found"):
        _hide_photo(conn, item["frame_id"], event_id, actor, body.result)
    if body.result in FOUND and event_id is not None:
        state = conn.execute("SELECT review_state FROM event WHERE id=?", (event_id,)).fetchone()
        if state[0] == "archived_auto":
            restore_event(web.project, event_id, user_id=user["id"], actor=actor)
    record_result(web.project, decision_id, body.result, user_id=user["id"], actor=actor)
    return _audit_view(web, user)
