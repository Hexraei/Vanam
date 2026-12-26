"""Import and prepare a card as one resumable background job (UI design "Import a card", D-055).

Steps, in order: copy (checksummed ingest) -> frames (video frame extraction) -> analyse
(detector + classifier) -> group (this card's own captures into new events, then fusion).

Crash safety: every step is idempotent and its outcome is written to the job row when it
finishes. A process that dies leaves the job 'running'; recover_jobs() (called once when the
server starts, before the worker runs) puts it back to 'queued', and running it again repeats
only unfinished work: ingest resumes its own batch from the file ledger, frame extraction and
analysis only do what is missing, grouping takes only this batch's ungrouped captures, and
fusion only this batch's unfused events (batch_event.fused_at, set in fusion's transaction).
A job never creates a second job row or a second import batch for the same run.

An import can be stopped until its copy is over. The request is a mark on the job row, so it
outlives a restart; the job ends 'cancelled' and Retry carries on. A second copy ('backup') and a
check of the stored files ('recheck') are jobs of their own in the same queue. They store only a
fixed code when they fail (D-120, D-121).
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

from vanam.analyze import AnalyzeError, analyze
from vanam.backup import BackupError, backup_media
from vanam.backup_targets import TargetError, batch_origin, resolve_target
from vanam.db.repo import audit, transaction
from vanam.events.fusion import FusionError, fuse_events
from vanam.events.grouping import GroupError, group_batch
from vanam.ingest.faults import is_disk_full
from vanam.ingest.lock import LockedError, ProjectLock
from vanam.ingest.resume import RecoveryReport, mark_stale_batches
from vanam.ingest.run import DONE_STATES, LOCK_FILE, IngestError, IngestStopped, ingest
from vanam.project import Project
from vanam.review import RESTRICTED_SQL
from vanam.timeutil import now_utc
from vanam.verify import record_verify_run, verify
from vanam.video.frames import FrameError, extract_frames

log = logging.getLogger("vanam.jobs")

STEPS = ("copy", "frames", "analyse", "group")
ACTIVE = ("queued", "running")
PROGRESS_EVERY_S = 0.5
ACTIONS = ("backup", "recheck")
WORKER_KINDS_SQL = "kind IN ('prepare', 'backup', 'recheck')"
COPYING = ("pending", "running")        # copy step states in which an import can be stopped


class JobError(Exception):
    pass


class ActionError(JobError):
    """A refused stop, second copy or re-check. code: nothing_running | not_stoppable |
    import_running | not_found | not_yours"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _Waiting(Exception):
    """Another import or analysis holds the project lock: try again later."""


# --- submit / recover / retry --------------------------------------------------------------

def submit_import(project: Project, *, source: str, camera: str | None, label: str | None,
                  user_id: int | None) -> tuple[int, bool]:
    """Queue an import of a folder or card. Returns (job_id, created); a card that already has
    a queued or running import returns that job instead of starting a second one."""
    resolved = str(Path(source).expanduser().resolve())
    params = {"source": resolved, "camera": camera or None, "label": (label or "").strip() or None}
    conn = project.conn
    existing = _active_for(conn, resolved)
    if existing is not None:
        return existing, False
    try:
        with transaction(conn):
            job_id = conn.execute(
                "INSERT INTO job(kind, params_json, state, progress_json, created_at, created_by) "
                "VALUES ('prepare', ?, 'queued', ?, ?, ?)",
                (json.dumps(params, sort_keys=True), json.dumps(_fresh_progress()), now_utc(),
                 user_id)).lastrowid
            assert job_id is not None
            audit(conn, f"user:{user_id}", "import_queued", "job", job_id, after=params)
    except sqlite3.IntegrityError:  # a second request won the race for this card
        existing = _active_for(conn, resolved)
        if existing is None:
            raise
        return existing, False
    return job_id, True


def _active_for(conn: sqlite3.Connection, source: str) -> int | None:
    row = conn.execute(
        "SELECT id FROM job WHERE kind='prepare' AND state IN ('queued','running') "
        "AND json_extract(params_json, '$.source') = ?", (source,)).fetchone()
    return None if row is None else int(row[0])


def recover_jobs(project: Project, *, actor: str) -> list[int]:
    """At server start, before the worker runs: jobs left 'running' belong to a dead process.
    They are queued again (not failed): every step is safe to repeat. Batches it left 'running'
    are marked interrupted, unless another program is importing now."""
    conn = project.conn
    ids = [r[0] for r in conn.execute(
        f"SELECT id FROM job WHERE {WORKER_KINDS_SQL} AND state='running' ORDER BY id")]
    with transaction(conn):
        for job_id in ids:
            conn.execute("UPDATE job SET state='queued' WHERE id=?", (job_id,))
            audit(conn, actor, "import_resumed_after_restart", "job", job_id)
    try:
        with ProjectLock(project.root / LOCK_FILE, wait_seconds=0):
            mark_stale_batches(project, actor, RecoveryReport())
    except LockedError:
        pass
    return ids


def retry_job(project: Project, job_id: int, *, actor: str) -> None:
    """Queue a failed or stopped import, or a finished one with files left behind, to run again."""
    view = job_view(project, job_id)
    if not view["can_retry"]:
        raise JobError("this import has nothing to retry")
    conn = project.conn
    try:
        with transaction(conn):
            row = conn.execute("SELECT state, progress_json FROM job WHERE id=?",
                               (job_id,)).fetchone()
            if row["state"] != view["state"]:
                raise JobError("this import has nothing to retry")
            progress = json.loads(row["progress_json"] or "null") or _fresh_progress()
            if progress["steps"]["copy"]["state"] != "done":
                progress["steps"]["copy"] = {"state": "pending"}
            conn.execute("UPDATE job SET state='queued', error=NULL, finished_at=NULL, "
                         "stop_requested_at=NULL, stop_requested_by=NULL, progress_json=? "
                         "WHERE id=?", (json.dumps(progress), job_id))
            audit(conn, actor, "import_retry", "job", job_id, before={"state": view["state"]})
    except sqlite3.IntegrityError as e:
        raise JobError("this card is already being imported") from e


STOP_ANY_ROLES = ("range_officer", "admin")


def request_stop(project: Project, *, user_id: int,
                 role: str | None = None) -> tuple[int, int | None]:
    """Stop the running import, or cancel the oldest waiting one. Returns (job_id, batch_id).
    Only the person who started it, a range officer or an admin may stop it (D-162); a caller
    that passes no role is the CLI or a test, which is trusted.
    Decided in one transaction with the copy step's own end, so a stop is honoured or refused,
    never accepted and forgotten. Asking twice changes nothing."""
    conn = project.conn
    with transaction(conn):
        job = conn.execute(
            f"SELECT * FROM job WHERE {WORKER_KINDS_SQL} AND state IN ('queued', 'running') "
            "ORDER BY state = 'running' DESC, id LIMIT 1").fetchone()
        if job is None:
            raise ActionError("nothing_running")
        if job["kind"] != "prepare" or not _copying(job):
            raise ActionError("not_stoppable")
        if (role is not None and role not in STOP_ANY_ROLES
                and job["created_by"] != user_id):
            raise ActionError("not_yours")
        conn.execute("UPDATE job SET stop_requested_at=coalesce(stop_requested_at, ?), "
                     "stop_requested_by=coalesce(stop_requested_by, ?) WHERE id=?",
                     (now_utc(), user_id, job["id"]))
        if job["state"] == "queued":
            conn.execute("UPDATE job SET state='cancelled', finished_at=? WHERE id=?",
                         (now_utc(), job["id"]))
        if job["stop_requested_at"] is None:
            audit(conn, f"user:{user_id}", "import_stop_requested", "job", job["id"],
                  after={"batch_id": job["batch_id"]})
    return int(job["id"]), job["batch_id"]


def _copying(job: sqlite3.Row) -> bool:
    progress = json.loads(job["progress_json"] or "null") or _fresh_progress()
    return progress["steps"]["copy"]["state"] in COPYING


def active_for_batch(conn: sqlite3.Connection, batch_id: int) -> sqlite3.Row | None:
    """The job at work on (or waiting for) this batch's files: an import that is still copying, a
    second copy or a check. Analysis does not count."""
    for job in conn.execute(
            f"SELECT * FROM job WHERE batch_id=? AND {WORKER_KINDS_SQL} "
            "AND state IN ('queued', 'running') ORDER BY state = 'running' DESC, id", (batch_id,)):
        if job["kind"] != "prepare" or _copying(job):
            return job
    return None


def submit_action(project: Project, kind: str, batch_id: int, *, user_id: int,
                  target_id: str | None = None) -> int:
    """Queue a second copy or a check of one import's stored files. Returns the job id."""
    assert kind in ACTIONS
    conn = project.conn
    params = {"batch_id": batch_id, "target_id": target_id}
    with transaction(conn):
        if conn.execute("SELECT 1 FROM import_batch WHERE id=?", (batch_id,)).fetchone() is None:
            raise ActionError("not_found")
        if active_for_batch(conn, batch_id) is not None:
            raise ActionError("import_running")
        job_id = conn.execute(
            "INSERT INTO job(kind, params_json, state, created_at, batch_id, created_by) "
            "VALUES (?, ?, 'queued', ?, ?, ?)",
            (kind, json.dumps(params, sort_keys=True), now_utc(), batch_id, user_id)).lastrowid
        assert job_id is not None
        audit(conn, f"user:{user_id}", f"{kind}_requested", "import_batch", batch_id,
              after={"job_id": job_id})
    return job_id


# --- running -------------------------------------------------------------------------------

def run_next(project: Project, *, actor: str) -> int | None:
    """Run the oldest queued job to its end. Returns its id, or None if nothing ran (no
    job, or the next one has to wait for another import/analysis to finish)."""
    row = project.conn.execute(
        f"SELECT id, kind FROM job WHERE {WORKER_KINDS_SQL} AND state='queued' ORDER BY id LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    job_id = int(row[0])
    try:
        (_run if row["kind"] == "prepare" else _run_action)(project, job_id, actor)
    except _Waiting as w:
        _update(project, job_id, state="queued", waiting=str(w))
        return None
    return job_id


def _run(project: Project, job_id: int, actor: str) -> None:
    conn = project.conn
    job = conn.execute("SELECT * FROM job WHERE id=?", (job_id,)).fetchone()
    params = json.loads(job["params_json"])
    progress = json.loads(job["progress_json"] or "null") or _fresh_progress()
    progress["waiting"] = None
    progress["summary"] = None
    progress["error_code"] = None
    if not _claim(project, job_id, json.dumps(progress)):
        return
    try:
        batch_id = _step_copy(project, job_id, params, progress, actor)
        _step_frames(project, job_id, batch_id, progress)
        _step_analyse(project, job_id, progress, actor)
        _step_group(project, job_id, batch_id, progress, actor)
    except _Waiting:
        raise
    except _Stopped:
        _finish(project, job_id, progress, state="cancelled", error=None, actor=actor)
        return
    except _Failed as f:
        progress["error_code"] = f.code
        _finish(project, job_id, progress, state="failed", error=str(f), actor=actor)
        return
    except Exception as e:  # unexpected: say so plainly, nothing copied is lost
        log.exception("import job %s stopped unexpectedly", job_id)
        progress["error_code"] = "unexpected"
        _finish(project, job_id, progress, state="failed", actor=actor,
                error=f"Import stopped unexpectedly ({type(e).__name__}: {e}). Files already "
                      "copied are safe; press Retry.")
        return
    progress["summary"] = summary(project, batch_id)
    _finish(project, job_id, progress, state="done", error=None, actor=actor)


class _Failed(Exception):
    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


class _Stopped(Exception):
    """Somebody pressed Stop."""


def _claim(project: Project, job_id: int, progress_json: str | None) -> bool:
    """Take a queued job. False when it was cancelled since it was picked."""
    with transaction(project.conn) as conn:
        return conn.execute(
            "UPDATE job SET state='running', started_at=coalesce(started_at, ?), "
            "progress_json=? WHERE id=? AND state='queued'",
            (now_utc(), progress_json, job_id)).rowcount == 1


def _stop_requested(conn: sqlite3.Connection, job_id: int) -> bool:
    return conn.execute("SELECT stop_requested_at FROM job WHERE id=?",
                        (job_id,)).fetchone()[0] is not None


def _run_action(project: Project, job_id: int, actor: str) -> None:
    """A second copy or a check. Runs to its end; the outcome is a code, never exception text."""
    conn = project.conn
    job = conn.execute("SELECT * FROM job WHERE id=?", (job_id,)).fetchone()
    params, kind, batch_id = json.loads(job["params_json"]), job["kind"], int(job["batch_id"])
    who = actor if job["created_by"] is None else f"user:{job['created_by']}"
    if not _claim(project, job_id, None):
        return
    lock = ProjectLock(project.root / LOCK_FILE, what=kind)
    try:
        lock.acquire()
    except LockedError as e:
        raise _Waiting("Waiting for another import to finish.") from e
    code: str | None
    try:
        if kind == "backup":
            code = _second_copy(project, batch_id, params["target_id"], who)
        else:
            started = now_utc()
            record_verify_run(project, verify(project, [batch_id]), batch_id, started, who)
            code = None
    except Exception:
        log.exception("%s of import %d failed unexpectedly", kind, batch_id)
        code = "copy_failed" if kind == "backup" else "unexpected"
    finally:
        lock.release()
    state = "failed" if code else "done"
    with transaction(conn):
        conn.execute("UPDATE job SET state=?, error=?, finished_at=? WHERE id=?",
                     (state, code, now_utc(), job_id))
        audit(conn, who, f"{kind}_{state}", "import_batch", batch_id,
              after={"job_id": job_id, "reason": code})


def _second_copy(project: Project, batch_id: int, target_id: str, actor: str) -> str | None:
    """None when every file is verified on the target, else one code the person can act on."""
    try:
        # Again, right before use: the folder may have been swapped since the request.
        target = resolve_target(project.config.backup_roots, project.root, target_id,
                                batch_origin(project.conn, batch_id))
    except TargetError as e:
        return "target_overlaps" if e.code.startswith("overlaps") else "target_gone"
    try:
        report = backup_media(project, target.path, batch_id, actor)
    except BackupError as e:
        return e.code
    except OSError as e:
        log.exception("the second copy could not be made")
        if is_disk_full(e):
            return "target_full"
        return "copy_failed" if target.path.is_dir() else "target_gone"
    if not report.failed:
        return None
    return next((c for c in ("target_gone", "target_link", "target_full")
                 if c in report.failure_codes), "copy_failed")


def _step(project: Project, job_id: int, progress: dict, name: str, state: str,
          **detail: Any) -> None:
    progress["steps"][name] = {"state": state, **detail}
    _update(project, job_id, progress=progress)


def _step_copy(project: Project, job_id: int, params: dict, progress: dict, actor: str) -> int:
    conn = project.conn
    batch_id = progress.get("batch_id")
    if _stop_requested(conn, job_id):       # asked for before a restart
        raise _Stopped
    if batch_id is not None and progress["steps"]["copy"]["state"] == "done":
        status = conn.execute("SELECT status FROM import_batch WHERE id=?",
                              (batch_id,)).fetchone()[0]
        if status == "complete":
            return int(batch_id)  # already copied in full: never import the card twice
    if not Path(params["source"]).is_dir():
        _step(project, job_id, progress, "copy", "failed")
        raise _Failed(f"The card or folder {params['source']} is not available. Insert the "
                      "card (or check the folder) and press Retry.", "card_removed")
    last = [0.0]

    def report(done: int, total: int) -> None:
        now = time.monotonic()
        if now - last[0] >= PROGRESS_EVERY_S:
            last[0] = now
            _step(project, job_id, progress, "copy", "running", done=done, total=total)

    def started(batch: int) -> None:
        # Known before the first copy, so a run repeated after a crash can tell its own card.
        progress["batch_id"] = batch
        with transaction(conn):
            conn.execute("UPDATE job SET batch_id=?, progress_json=? WHERE id=?",
                         (batch, json.dumps(progress), job_id))

    _step(project, job_id, progress, "copy", "running")
    try:
        result = ingest(project, params["source"], camera=params["camera"], label=params["label"],
                        actor=actor, record_job=False, progress=report, on_batch=started,
                        expect_batch=batch_id,
                        should_stop=lambda: _stop_requested(conn, job_id))
    except IngestStopped as e:
        _step(project, job_id, progress, "copy", "pending")
        raise _Stopped from e
    except IngestError as e:
        if isinstance(e.__cause__, LockedError):
            _step(project, job_id, progress, "copy", "pending")
            raise _Waiting("Waiting for another import to finish.") from e
        _step(project, job_id, progress, "copy", "failed")
        raise _Failed(f"The import could not start: {e}") from e
    total = sum(result.counts.values())
    problems = total - sum(result.counts.get(s, 0) for s in DONE_STATES)
    progress["steps"]["copy"] = {"state": "problem" if problems else "done",
                                 "done": total, "total": total, "problems": problems}
    with transaction(conn):     # from here on request_stop refuses; one that came first counts
        conn.execute("UPDATE job SET progress_json=? WHERE id=?", (json.dumps(progress), job_id))
        stop = _stop_requested(conn, job_id)
    if stop:
        raise _Stopped
    return result.batch_id


def _step_frames(project: Project, job_id: int, batch_id: int, progress: dict) -> None:
    videos = project.conn.execute(
        "SELECT count(DISTINCT m.id) FROM capture c JOIN media m ON m.id = c.media_id "
        "WHERE c.batch_id = ? AND m.kind = 'video'", (batch_id,)).fetchone()[0]
    if not videos:
        _step(project, job_id, progress, "frames", "skipped")
        return
    _step(project, job_id, progress, "frames", "running", videos=videos)
    try:
        result = extract_frames(project)
    except FrameError as e:  # e.g. ffmpeg missing: photos go on; the videos wait
        _step(project, job_id, progress, "frames", "problem", videos=videos, message=str(e))
        return
    _step(project, job_id, progress, "frames", "problem" if result.errors else "done",
          videos=videos, errors=len(result.errors))


def _step_analyse(project: Project, job_id: int, progress: dict, actor: str) -> None:
    _step(project, job_id, progress, "analyse", "running")
    try:
        result = analyze(project, actor=actor)
    except AnalyzeError as e:
        if isinstance(e.__cause__, LockedError):
            _step(project, job_id, progress, "analyse", "pending")
            raise _Waiting("Waiting for another analysis to finish.") from e
        _step(project, job_id, progress, "analyse", "failed")
        raise _Failed(f"The photos were safely copied, but analysis could not run: {e}. "
                      "Fix this and press Retry.") from e
    errors = result.detect_errors + result.classify_errors
    _step(project, job_id, progress, "analyse", "problem" if errors else "done",
          frames=result.frames_todo, errors=errors, mock=result.is_mock)


def _step_group(project: Project, job_id: int, batch_id: int, progress: dict,
                actor: str) -> None:
    conn = project.conn
    _step(project, job_id, progress, "group", "running")
    try:
        group_batch(project, batch_id, job_id=job_id, actor=actor)
        unfused = [r[0] for r in conn.execute(
            "SELECT event_id FROM batch_event WHERE batch_id=? AND fused_at IS NULL "
            "ORDER BY event_id", (batch_id,))]
        if unfused:
            run_id = conn.execute("SELECT grouping_run_id FROM event WHERE id=?",
                                  (unfused[0],)).fetchone()[0]
            fuse_events(project, run_id, event_ids=unfused, on_fused=_mark_fused)
    except (GroupError, FusionError) as e:
        _step(project, job_id, progress, "group", "failed")
        raise _Failed(f"The photos were safely copied and analysed, but could not be grouped "
                      f"into events: {e}") from e
    events = conn.execute("SELECT count(*) FROM batch_event WHERE batch_id=?",
                          (batch_id,)).fetchone()[0]
    _step(project, job_id, progress, "group", "done", events=events)


def _mark_fused(conn: sqlite3.Connection, event_id: int) -> None:
    conn.execute("UPDATE batch_event SET fused_at=? WHERE event_id=? AND fused_at IS NULL",
                 (now_utc(), event_id))


def _finish(project: Project, job_id: int, progress: dict, *, state: str, error: str | None,
            actor: str) -> None:
    conn = project.conn
    with transaction(conn):
        conn.execute("UPDATE job SET state=?, error=?, finished_at=?, progress_json=? WHERE id=?",
                     (state, error, now_utc(), json.dumps(progress), job_id))
        audit(conn, actor, f"import_{state}", "job", job_id,
              after={"batch_id": progress.get("batch_id"), "error": error})


def _update(project: Project, job_id: int, *, state: str | None = None,
            progress: dict | None = None, waiting: str | None = None) -> None:
    conn = project.conn
    with transaction(conn):
        if progress is None:
            row = conn.execute("SELECT progress_json FROM job WHERE id=?", (job_id,)).fetchone()
            progress = json.loads(row[0] or "null") or _fresh_progress()
            progress["waiting"] = waiting
        conn.execute("UPDATE job SET progress_json=?, state=coalesce(?, state) WHERE id=?",
                     (json.dumps(progress), state, job_id))


def _fresh_progress() -> dict:
    return {"batch_id": None, "waiting": None, "summary": None,
            "steps": {s: {"state": "pending"} for s in STEPS}}


# --- reading -------------------------------------------------------------------------------

PROBLEM_STATES = ("source_unreadable", "source_changed", "copy_failed", "hash_mismatch")


def summary(project: Project, batch_id: int) -> dict:
    """Counts for the plain-language summary. Counts only: no images, no file contents."""
    conn = project.conn
    files = {r[0]: r[1] for r in conn.execute(
        "SELECT state, count(*) FROM ingest_file WHERE batch_id=? GROUP BY state", (batch_id,))}
    ev = conn.execute(
        """SELECT count(*), sum(e.has_person OR e.has_vehicle),
                  sum(e.review_state = 'pending'), sum(e.analysis_coverage <> 'complete')
           FROM batch_event b JOIN event e ON e.id = b.event_id WHERE b.batch_id = ?""",
        (batch_id,)).fetchone()
    status = conn.execute("SELECT status FROM import_batch WHERE id=?", (batch_id,)).fetchone()[0]
    # Copied but never processed (undecodable photo, unreadable video): the operator must
    # see these. Content-identical duplicates are represented by their twin, not lost.
    not_processed = conn.execute(
        "SELECT count(*) FROM capture WHERE batch_id=? AND state='imported' "
        "AND was_duplicate_content=0", (batch_id,)).fetchone()[0]
    return {
        "copied": files.get("copied_verified", 0),
        "not_processed": not_processed,
        "already_had": files.get("duplicate", 0),
        "not_media": files.get("skipped_type", 0),
        "problems": sum(files.get(s, 0) for s in PROBLEM_STATES),
        "partial": status == "partial",
        "new_events": ev[0] or 0,
        "protection_events": ev[1] or 0,
        "events_in_review": ev[2] or 0,
        "events_not_fully_analysed": ev[3] or 0,
    }


def _without_protection(project: Project, view: dict) -> None:
    """Take every trace of protection events out of a job view. Leaving out only their own
    count is not enough: the other totals minus the reader's own queue would give it back."""
    pending, partial, events = 0, 0, 0
    if view["batch_id"] is not None:
        events, pending, partial = project.conn.execute(
            f"""SELECT count(*), coalesce(sum(e.review_state = 'pending'), 0),
                       coalesce(sum(e.analysis_coverage <> 'complete'), 0)
                FROM batch_event b JOIN event e ON e.id = b.event_id
                WHERE b.batch_id = ? AND NOT {RESTRICTED_SQL}""", (view["batch_id"],)).fetchone()
    if view["summary"] is not None:
        view["summary"] = {k: v for k, v in view["summary"].items() if k != "protection_events"}
        view["summary"].update(new_events=events, events_in_review=pending,
                               events_not_fully_analysed=partial)
    for step in view["steps"]:
        if "events" in step:
            step["events"] = events


FIXED_FAILURE = ("The import stopped. Files already copied are safe; press Retry. "
                 "Ask an officer to look at the log if it happens again.")
_FIXED_PROBLEM_TEXT = ("the video frames could not be read", "the file could not be decoded")
_CODE_ONLY = re.compile(r"[a-z_]+(?: \(\w+\))?")


def _plain_view(view: dict, *, show_paths: bool) -> None:
    """What a browser may see (D-162): no raw exception text, no paths a ranger need not have.
    Problem files keep only their short code ('hash_mismatch'), never free text."""
    view["error"] = FIXED_FAILURE if view["error"] else None
    for p in view["problems"]:
        ok = _CODE_ONLY.fullmatch(p["error"] or "") or p["error"] in _FIXED_PROBLEM_TEXT
        p["error"] = p["error"] if ok else ""
    if not show_paths:
        view["source"] = Path(str(view["source"]).replace("\\", "/")).name


def job_view(project: Project, job_id: int, *, show_protection: bool = True,
             plain: bool = False, show_paths: bool = True) -> dict:
    conn = project.conn
    job = conn.execute("SELECT * FROM job WHERE id=? AND kind='prepare'", (job_id,)).fetchone()
    if job is None:
        raise JobError("no such import")
    params = json.loads(job["params_json"])
    progress = json.loads(job["progress_json"] or "null") or _fresh_progress()
    batch_id = job["batch_id"]
    batch = conn.execute("SELECT status, camera_id FROM import_batch WHERE id=?",
                         (batch_id,)).fetchone() if batch_id is not None else None
    problems = [] if batch_id is None else [
        {"file": r[0], "state": r[1], "error": r[2] or ""} for r in conn.execute(
            f"SELECT source_relpath, state, error FROM ingest_file WHERE batch_id=? AND state IN "
            f"({','.join('?' * len(PROBLEM_STATES))}) ORDER BY source_relpath LIMIT 200",
            (batch_id, *PROBLEM_STATES))]
    unprocessed = 0
    # Captures sit in state 'imported' until analysis reaches them, so they are only "not
    # processed" once the analyse step has finished; before that they are just waiting.
    analysed = progress["steps"].get("analyse", {}).get("state") in ("done", "problem")
    if batch_id is not None and analysed:
        unprocessed = conn.execute(
            "SELECT count(*) FROM capture WHERE batch_id=? AND state='imported' "
            "AND was_duplicate_content=0", (batch_id,)).fetchone()[0]
        problems += [
            {"file": r[0], "state": "not_analysed",
             "error": ("the video frames could not be read" if r[1] == "video"
                       else "the file could not be decoded")}
            for r in conn.execute(
                "SELECT c.original_relpath, m.kind FROM capture c "
                "JOIN media m ON m.id=c.media_id WHERE c.batch_id=? AND c.state='imported' "
                "AND c.was_duplicate_content=0 ORDER BY c.original_relpath LIMIT 200",
                (batch_id,))]
    partial = batch is not None and batch["status"] == "partial"
    view = {
        "id": job["id"], "state": job["state"],
        "stopping": job["state"] == "running" and job["stop_requested_at"] is not None,
        "source": params["source"],
        "camera": params.get("camera"), "label": params.get("label"),
        "created_at": job["created_at"], "started_at": job["started_at"],
        "finished_at": job["finished_at"], "error": job["error"],
        "waiting": progress.get("waiting"), "batch_id": batch_id,
        "steps": [{"name": s, **progress["steps"].get(s, {"state": "pending"})} for s in STEPS],
        "summary": progress.get("summary"), "problems": problems,
        "can_retry": job["state"] in ("failed", "cancelled")
        or (job["state"] == "done" and (partial or unprocessed > 0)),
    }
    if not show_protection:
        _without_protection(project, view)
    if plain:
        _plain_view(view, show_paths=show_paths)
    return view


def list_jobs(project: Project, limit: int = 50, *,
              show_protection: bool = True, plain: bool = False,
              show_paths: bool = True) -> list[dict]:
    ids = [r[0] for r in project.conn.execute(
        "SELECT id FROM job WHERE kind='prepare' ORDER BY id DESC LIMIT ?", (limit,))]
    return [job_view(project, i, show_protection=show_protection, plain=plain,
                     show_paths=show_paths) for i in ids]
