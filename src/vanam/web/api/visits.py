"""Visits API: a card's detection events on one page, and 'Prepare visits' (D-080 to D-083).

A visit on screen is an ``event`` of the active grouping run. Nothing here detects, groups or
fuses: preparing queues the existing import job (vanam.jobs) for files that are already copied, and
its worker does the rest. Visits with a person or vehicle do not exist for a role that may not view
them, and no answer hints at them. Counts are of visits and files, never of animals.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from vanam.config import Config
from vanam.db.repo import audit, transaction
from vanam.empty_frames import model_empty_sql
from vanam.ingest.exif import find_tool
from vanam.jobs import ACTIVE, STEPS, _fresh_progress
from vanam.review import RESTRICTED_SQL, active_run_id, may_view_restricted
from vanam.species import label_view
from vanam.timeutil import now_utc
from vanam.web.api.deps import require_user, require_user_passive, web_of
from vanam.web.api.imports import require_importer_csrf
from vanam.web.api.media import frame_is_checked, frame_is_restricted
from vanam.web.api.review import _frames, _lang, _visible_event
from vanam.web.session import WebApp

router = APIRouter()

MAX_BATCHES = 50
ROW_FRAMES = 3
# One import's visits in the active run, in time order. Parameters: run, batch, hide restricted.
_EVENTS = f"""FROM event e WHERE e.grouping_run_id = ? AND e.id IN (
    SELECT ec.event_id FROM capture c JOIN event_capture ec ON ec.capture_id = c.id
    WHERE c.batch_id = ?) AND (? = 0 OR NOT {RESTRICTED_SQL})"""
# Fused before its frames were read, and nobody has looked at it since: fusing it again adds what
# is missing and overwrites nothing. (Coverage is also 'none' when the models found nothing.)
_FUSED_EMPTY = """e.analysis_coverage = 'none' AND e.review_state = 'pending'
    AND NOT e.has_person AND NOT e.has_vehicle
    AND NOT EXISTS (SELECT 1 FROM review_action ra WHERE ra.event_id = e.id)
    AND NOT EXISTS (SELECT 1 FROM event_suggestion s WHERE s.event_id = e.id)"""



def _missing_settings(cfg: Config) -> list[str]:
    """Settings the job needs and vanam.toml does not give. There is no default for any of them."""
    needed = {
        "events.event_gap_seconds": cfg.event_gap_seconds,
        "acceptance.placeholder_thresholds_accepted": cfg.placeholder_thresholds_accepted or None,
        "fusion.protection_conf": cfg.protection_conf,
        "fusion.suggest_min_score": cfg.suggest_min_score,
        "model.classify_min_conf": cfg.classify_min_conf,
    }
    return [key for key, value in needed.items() if value is None]


def _video_problem(cfg: Config) -> str | None:
    """Why still pictures cannot be taken from videos now. Photos are prepared all the same."""
    if find_tool("ffmpeg") is None or find_tool("ffprobe") is None:
        return "ffmpeg_missing"
    return "interval_missing" if cfg.frame_interval_seconds is None else None


def _job(conn: sqlite3.Connection, batch_id: int) -> dict | None:
    """The import's newest job, without its texts: those may hold paths."""
    row = conn.execute("SELECT id, state, progress_json FROM job WHERE kind='prepare' "
                       "AND batch_id=? ORDER BY id DESC LIMIT 1", (batch_id,)).fetchone()
    if row is None:
        return None
    progress = json.loads(row["progress_json"] or "null") or _fresh_progress()
    states = {s: progress["steps"].get(s, {}).get("state", "pending") for s in STEPS}
    step = next((s for s in STEPS if states[s] in ("running", "failed")), None)
    return {"id": row["id"], "state": row["state"], "step": step,
            "waiting": progress.get("waiting") is not None}


def _left_to_do(conn: sqlite3.Connection, run_id: int, batch_id: int,
                video_problem: str | None) -> tuple[bool, int]:
    """(whether preparing would change anything, videos without still pictures).

    The unary + keeps SQLite on ix_event_capture_capture: without it the planner walks every
    event of the run for every capture (tens of seconds at 20k captures)."""
    ungrouped, unread, videos = conn.execute(
        """SELECT count(*) FILTER (WHERE NOT EXISTS (
                      SELECT 1 FROM event_capture ec JOIN event e ON e.id = +ec.event_id
                      WHERE ec.capture_id = c.id AND e.grouping_run_id = ?)),
                  count(*) FILTER (WHERE m.kind = 'image' AND NOT EXISTS (
                      SELECT 1 FROM frame f JOIN frame_analysis a ON a.frame_id = f.id
                      WHERE f.media_id = m.id AND a.stage = 'detect')),
                  count(DISTINCT m.id) FILTER (WHERE m.kind = 'video' AND NOT EXISTS (
                      SELECT 1 FROM frame f WHERE f.media_id = m.id))
           FROM capture c JOIN media m ON m.id = c.media_id
           WHERE c.batch_id = ? AND c.state <> 'quarantined'""", (run_id, batch_id)).fetchone()
    unfused = conn.execute(
        f"""SELECT 1 FROM batch_event b JOIN event e ON e.id = b.event_id
            WHERE b.batch_id = ? AND e.grouping_run_id = ? AND (b.fused_at IS NULL
              OR ({_FUSED_EMPTY} AND EXISTS (
                SELECT 1 FROM event_capture ec JOIN capture c ON c.id = ec.capture_id
                JOIN frame f ON f.media_id = c.media_id JOIN detection d ON d.frame_id = f.id
                JOIN model_run r ON r.id = d.model_run_id
                WHERE ec.event_id = e.id AND r.finished_at IS NOT NULL)))
            LIMIT 1""", (batch_id, run_id)).fetchone()
    todo = ungrouped or unread or unfused is not None or (videos and video_problem is None)
    return bool(todo), videos


def _blocked(cfg: Config, status: str, job: dict | None, todo: bool) -> str | None:
    """Why 'Prepare visits' cannot start now; None when it can. The page and the route share it."""
    if job is not None and job["state"] in ACTIVE:
        return "running"
    if status != "complete":
        return "copy_unfinished"
    if not todo:
        return "nothing_to_prepare"
    return "settings_missing" if _missing_settings(cfg) else None


def _batch_view(web: WebApp, row: sqlite3.Row, hide: int, video_problem: str | None) -> dict:
    conn, run_id = web.conn, active_run_id(web.conn) or -1
    todo, videos = _left_to_do(conn, run_id, row["id"], video_problem)
    job = _job(conn, row["id"])
    return {
        "id": row["id"], "label": row["source_label"], "camera": row["camera"],
        "started_at": row["started_at"], "status": row["status"],
        "files": conn.execute("SELECT count(*) FROM capture WHERE batch_id=?",
                              (row["id"],)).fetchone()[0],
        "visits": conn.execute(f"SELECT count(*) {_EVENTS}",
                               (run_id, row["id"], hide)).fetchone()[0],
        "videos_waiting": videos, "needs_prepare": todo,
        "blocked": _blocked(web.project.config, row["status"], job, todo), "job": job,
    }


_BATCH = """SELECT b.*, c.code AS camera FROM import_batch b
            LEFT JOIN camera c ON c.id = b.camera_id"""


@router.get("/visits/batches")
def batches(request: Request,
            user: sqlite3.Row = Depends(require_user_passive)) -> dict:  # noqa: B008
    """The latest imports and whether each is ready. The page polls it while a job runs."""
    web = web_of(request)
    cfg = web.project.config
    problem = _video_problem(cfg)
    hide = 0 if may_view_restricted(user["role"]) else 1
    rows = web.conn.execute(f"{_BATCH} ORDER BY b.id DESC LIMIT ?", (MAX_BATCHES,)).fetchall()
    return {
        "settings": {"missing": _missing_settings(cfg), "country": cfg.country,
                     "admin1": cfg.admin1},
        "video": {"ready": problem is None, "reason": problem},
        "batches": [_batch_view(web, r, hide, problem) for r in rows],
    }



def _refuse(code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=409)


REFUSED = {
    "running": "this import is already being worked on",
    "copy_unfinished": "the copy of this import did not finish",
    "nothing_to_prepare": "there is nothing left to prepare in this import",
    "settings_missing": "settings are missing in vanam.toml",
}


@router.post("/visits/batches/{batch_id}/prepare", status_code=202, response_model=None)
def prepare(batch_id: int, request: Request,
            user: sqlite3.Row = Depends(require_importer_csrf),  # noqa: B008
            ) -> dict | JSONResponse:
    """Queue the import job for a card that is already copied: its copy step counts as done, so
    the card is not needed. The import's own job runs again if it has one."""
    web = web_of(request)
    conn = web.conn
    row = conn.execute(f"{_BATCH} WHERE b.id = ?", (batch_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no such import")
    try:
        with transaction(conn):
            blocked = _batch_view(web, row, 0, _video_problem(web.project.config))["blocked"]
            if blocked is None:
                job_id = _queue(conn, row, user["id"])
    except sqlite3.IntegrityError:  # another import of the same card is queued or running
        blocked = "running"
    if blocked is not None:
        return _refuse(blocked, REFUSED[blocked])
    return {"job_id": job_id}


def _queue(conn: sqlite3.Connection, batch: sqlite3.Row, user_id: int) -> int:
    progress = _fresh_progress()
    progress["batch_id"] = batch["id"]
    old = conn.execute("SELECT id, progress_json FROM job WHERE kind='prepare' AND batch_id=? "
                       "ORDER BY id DESC LIMIT 1", (batch["id"],)).fetchone()
    copied = (json.loads(old["progress_json"] or "null") or {}) if old is not None else {}
    progress["steps"]["copy"] = {**copied.get("steps", {}).get("copy", {}), "state": "done"}
    if old is not None:
        job_id = int(old["id"])
        conn.execute("UPDATE job SET state='queued', error=NULL, finished_at=NULL, "
                     "progress_json=? WHERE id=?", (json.dumps(progress), job_id))
    else:
        params = {"source": batch["source_path"] or f"import {batch['id']}",
                  "camera": batch["camera"], "label": batch["source_label"]}
        new = conn.execute(
            "INSERT INTO job(kind, params_json, state, progress_json, created_at, created_by, "
            "batch_id) VALUES ('prepare', ?, 'queued', ?, ?, ?, ?)",
            (json.dumps(params, sort_keys=True), json.dumps(progress), now_utc(), user_id,
             batch["id"])).lastrowid
        assert new is not None
        job_id = new
    conn.execute(
        f"""UPDATE batch_event SET fused_at = NULL WHERE batch_id = ? AND event_id IN (
            SELECT e.id FROM event e WHERE e.grouping_run_id = ? AND {_FUSED_EMPTY})""",
        (batch["id"], active_run_id(conn) or -1))
    audit(conn, f"user:{user_id}", "visits_prepare_queued", "job", job_id,
          after={"batch_id": batch["id"]})
    return job_id



def _facts(web: WebApp, run_id: int, batch_id: int, hide: int) -> list[dict]:
    """Every visit of the import this role may see, with its counts, in the order shown."""
    conn = web.conn
    events = conn.execute(f"SELECT e.* {_EVENTS} ORDER BY e.start_utc IS NULL, e.start_utc, e.id",
                          (run_id, batch_id, hide)).fetchall()
    ids = json.dumps([e["id"] for e in events])
    files = {r["event_id"]: r for r in conn.execute(
        """SELECT ec.event_id, sum(m.kind = 'image') AS photos, sum(m.kind = 'video') AS videos,
                  sum(NOT EXISTS (SELECT 1 FROM frame f WHERE f.media_id = m.id)) AS unread,
                  max(c.timestamp_quality = 'fs_fallback') AS estimated
           FROM event_capture ec JOIN capture c ON c.id = ec.capture_id
           JOIN media m ON m.id = c.media_id
           WHERE ec.event_id IN (SELECT value FROM json_each(?)) GROUP BY ec.event_id""", (ids,))}
    frames = {r["event_id"]: r for r in conn.execute(
        """SELECT x.event_id, sum(x.run_id IS NULL) AS unchecked,
                  max(EXISTS (SELECT 1 FROM detection d WHERE d.frame_id = x.frame_id
                      AND d.model_run_id = x.run_id AND d.category = 'animal' AND d.conf >= ?))
                    AS animal
           FROM (SELECT DISTINCT ec.event_id, f.id AS frame_id,
                        (SELECT max(a.model_run_id) FROM frame_analysis a
                         WHERE a.frame_id = f.id AND a.stage = 'detect' AND a.state = 'done')
                          AS run_id
                 FROM event_capture ec JOIN capture c ON c.id = ec.capture_id
                 JOIN frame f ON f.media_id = c.media_id
                 WHERE ec.event_id IN (SELECT value FROM json_each(?))) x
           GROUP BY x.event_id""", (web.project.config.classify_min_conf or 0.0, ids))}
    suggested = {r[0] for r in conn.execute(
        "SELECT event_id FROM event_suggestion WHERE event_id IN (SELECT value FROM json_each(?))",
        (ids,))}
    # D-220: an event the empty-frame rule marked empty is not counted as a visit with an animal;
    # it keeps its row and is counted on its own.
    empty = {r[0] for r in conn.execute(
        f"SELECT e.id FROM event e WHERE e.id IN (SELECT value FROM json_each(?)) "
        f"AND {model_empty_sql(web.project.config)}", (ids,))}
    out = []
    for number, e in enumerate(events, start=1):
        f, seen = files[e["id"]], frames.get(e["id"])
        unchecked = f["unread"] + (seen["unchecked"] if seen else 0)
        model_empty = e["id"] in empty
        animal = bool(seen and seen["animal"]) and not model_empty
        out.append({
            "model_empty": model_empty,
            "event": e, "number": number, "photos": f["photos"], "videos": f["videos"],
            "estimated": bool(f["estimated"]), "unchecked": unchecked, "animal": animal,
            "detected": bool(animal or e["has_person"] or e["has_vehicle"]),
            "suggested": e["id"] in suggested and not model_empty,
            "no_animal": not (unchecked or animal or model_empty or e["has_person"]
                              or e["has_vehicle"])})
    return out


def _local(utc: str | None, zone: ZoneInfo) -> str | None:
    if utc is None:
        return None
    return datetime.fromisoformat(utc).astimezone(zone).isoformat(timespec="seconds")


def _viewable(web: WebApp, user: sqlite3.Row, frame_id: int) -> bool:
    """The media route's own rule, so the page never asks for a photo it would be refused."""
    return may_view_restricted(user["role"]) or (
        frame_is_checked(web.conn, frame_id) and not frame_is_restricted(web.conn, frame_id))


def _best(web: WebApp, user: sqlite3.Row, e: sqlite3.Row) -> dict | None:
    """The visit's strongest detection: of the person or vehicle it is flagged for, else animal."""
    categories = [c for c in ("person", "vehicle") if e[f"has_{c}"]] or ["animal"]
    row = web.conn.execute(
        f"""SELECT d.frame_id, d.category, d.conf, d.bbox_json FROM event_capture ec
            JOIN capture c ON c.id = ec.capture_id JOIN frame f ON f.media_id = c.media_id
            JOIN detection d ON d.frame_id = f.id
            WHERE ec.event_id = ? AND d.conf >= ?
              AND d.category IN ({','.join('?' * len(categories))})
              AND d.model_run_id = (SELECT max(a.model_run_id) FROM frame_analysis a
                WHERE a.frame_id = f.id AND a.stage = 'detect' AND a.state = 'done')
            ORDER BY d.conf DESC, d.id LIMIT 1""",
        (e["id"], web.project.config.classify_min_conf or 0.0, *categories)).fetchone()
    if row is None:
        return None
    viewable = _viewable(web, user, row["frame_id"])
    return {"frame_id": row["frame_id"], "viewable": viewable, "category": row["category"],
            "score": row["conf"], "bbox": json.loads(row["bbox_json"]) if viewable else None}


def _row(web: WebApp, user: sqlite3.Row, fact: dict, zone: ZoneInfo) -> dict:
    conn, e = web.conn, fact["event"]
    suggestions = [
        {"id": s["id"], "score": round(float(s["fused_score"]), 4), "rule": s["fusion_rule"],
         "label": asdict(label_view(conn, s["label"], _lang(user)))}
        for s in conn.execute("SELECT * FROM event_suggestion WHERE event_id=? ORDER BY rank",
                              (e["id"],))]
    scores = {} if not suggestions else {r[0]: r[1] for r in conn.execute(
        """SELECT d.frame_id, max(k.score) FROM event_suggestion s
           JOIN event_suggestion_evidence x ON x.suggestion_id = s.id
           JOIN detection d ON d.id = x.detection_id
           JOIN classification k ON k.detection_id = d.id AND k.label = s.label
           WHERE s.id = ? GROUP BY d.frame_id""", (suggestions[0]["id"],))}
    frames = conn.execute(
        """SELECT DISTINCT f.id FROM event_capture ec JOIN capture c ON c.id = ec.capture_id
           JOIN frame f ON f.media_id = c.media_id WHERE ec.event_id = ? ORDER BY f.id LIMIT ?""",
        (e["id"], ROW_FRAMES)).fetchall()
    camera = conn.execute("SELECT code FROM camera WHERE id=?", (e["camera_id"],)).fetchone()
    row = {
        "event_id": e["id"], "number": fact["number"], "camera": camera[0] if camera else None,
        "start_local": _local(e["start_utc"], zone), "time_unknown": bool(e["time_unknown"]),
        "time_estimated": fact["estimated"], "review_state": e["review_state"],
        "photos": fact["photos"], "videos": fact["videos"], "unchecked": fact["unchecked"],
        "animal": fact["animal"], "no_animal": fact["no_animal"],
        "model_empty": fact["model_empty"],
        "uncertain": e["priority_class"] == "uncertain", "suggestions": suggestions,
        "frames": [{"frame_id": f[0], "viewable": _viewable(web, user, f[0]),
                    "label_score": scores.get(f[0])} for f in frames],
        "best": _best(web, user, e),
    }
    if may_view_restricted(user["role"]):
        row.update(has_person=bool(e["has_person"]), has_vehicle=bool(e["has_vehicle"]))
    return row


def _models(conn: sqlite3.Connection, event_ids: list[int]) -> dict:
    """Names of the models of the newest run on these visits, for the page's subtitle."""
    run = conn.execute(
        """SELECT * FROM model_run WHERE id = (
             SELECT max(a.model_run_id) FROM event_capture ec
             JOIN capture c ON c.id = ec.capture_id JOIN frame f ON f.media_id = c.media_id
             JOIN frame_analysis a ON a.frame_id = f.id AND a.state = 'done'
             WHERE ec.event_id IN (SELECT value FROM json_each(?)))""",
        (json.dumps(event_ids),)).fetchone()

    def name(column: str) -> str | None:
        info = json.loads(run[column] or "{}") if run is not None else {}
        return " ".join(str(info[k]) for k in ("name", "version") if info.get(k)) or None

    return {"detector": name("detector_json"), "classifier": name("classifier_json"),
            "mock": bool(run is not None and run["is_mock"])}


@router.get("/visits")
def visits(request: Request, batch_id: int,
           limit: int = Query(default=50, ge=1, le=200),  # noqa: B008
           offset: int = Query(default=0, ge=0),  # noqa: B008
           show: Literal["all", "detected", "suggested"] = "all",
           user: sqlite3.Row = Depends(require_user)) -> dict:  # noqa: B008
    """One page of an import's visits, and totals over all of them. ``show`` picks the visits with
    a detection or a suggestion; each keeps its number."""
    web = web_of(request)
    if web.conn.execute("SELECT 1 FROM import_batch WHERE id=?", (batch_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="no such import")
    full = may_view_restricted(user["role"])
    run_id = active_run_id(web.conn) or -1
    facts = _facts(web, run_id, batch_id, 0 if full else 1)
    summary = {
        "visits": len(facts), "files": sum(f["photos"] + f["videos"] for f in facts),
        "animal": sum(f["animal"] for f in facts),
        "no_animal": sum(f["no_animal"] for f in facts),
        "model_empty": sum(f["model_empty"] for f in facts),
        "unchecked": sum(f["unchecked"] > 0 for f in facts),
        "suggested": sum(f["suggested"] for f in facts),
    }
    if full:
        summary["person"] = sum(f["event"]["has_person"] for f in facts)
        summary["vehicle"] = sum(f["event"]["has_vehicle"] for f in facts)
    gap = web.conn.execute("SELECT gap_seconds FROM grouping_run WHERE id=?", (run_id,)).fetchone()
    chosen = facts if show == "all" else [f for f in facts if f[show]]
    zone = ZoneInfo(web.project.config.timezone)
    return {
        "batch_id": batch_id, "total": len(chosen), "summary": summary,
        # Cards added to a run are grouped with the setting of that day, which the run does not
        # record; when the two differ, the gap of these visits is not known.
        "gap_seconds": gap[0] if gap and gap[0] == web.project.config.event_gap_seconds else None,
        "models": _models(web.conn, [f["event"]["id"] for f in facts]),
        "rows": [_row(web, user, f, zone) for f in chosen[offset:offset + limit]],
    }


@router.get("/visits/{event_id}")
def visit(event_id: int, request: Request,
          user: sqlite3.Row = Depends(require_user)) -> dict:  # noqa: B008
    """Every frame of one visit, with its boxes. Frames this role may not open have no boxes."""
    web = web_of(request)
    e = _visible_event(web, user, event_id)
    full = may_view_restricted(user["role"])
    frames = []
    for f in _frames(web, e["id"]):
        viewable = _viewable(web, user, f["id"])
        boxes = [{"category": b["category"], "score": b["conf"], "bbox": b["bbox"]}
                 for b in f["boxes"] if viewable and (full or b["category"] == "animal")]
        frames.append({"frame_id": f["id"], "viewable": viewable,
                       "t_offset_s": f["t_offset_s"], "boxes": boxes})
    return {"event_id": e["id"], "frames": frames}
