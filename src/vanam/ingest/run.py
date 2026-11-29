"""`vanam ingest`: checksummed, resumable, never-overwriting import of a camera card.

Behaviour follows docs/CONTEXT.md section 10 step 1. Fault seams used by tests are the
module-level functions `copy.copy_to_temp` and `_record_new_media`.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from vanam.cameras import camera_id_for, flag_cross_camera
from vanam.db.repo import audit, transaction
from vanam.ingest import copy
from vanam.ingest.hash import sha256_file
from vanam.ingest.lock import LockedError, ProjectLock
from vanam.ingest.resume import (
    RecoveryReport,
    find_resumable_batch,
    mark_stale_batches,
    quarantine_file,
    recover_originals,
)
from vanam.ingest.scan import Entry, scan
from vanam.project import Project
from vanam.timestamps import CaptureTime, resolve_capture_time
from vanam.timeutil import now_utc

DONE_STATES = ("copied_verified", "duplicate", "skipped_type")
LOCK_FILE = ".ingest.lock"


class IngestError(Exception):
    pass


@dataclass
class CrossCameraFlag:
    source_relpath: str
    sha256: str
    other_cameras: list[str]


@dataclass
class IngestResult:
    batch_id: int
    status: str
    resumed: bool
    counts: dict[str, int]
    new_media: int = 0
    new_captures: int = 0
    cross_camera: list[CrossCameraFlag] = field(default_factory=list)
    recovery: RecoveryReport = field(default_factory=RecoveryReport)
    problems: list[tuple[str, str, str]] = field(default_factory=list)  # (relpath, state, error)


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def ingest(project: Project, source: str | Path, camera: str | None = None,
           label: str | None = None, actor: str = "cli", *, record_job: bool = True,
           progress: Callable[[int, int], None] | None = None) -> IngestResult:
    """record_job=False when a caller's own job (the web "prepare" job) already tracks this
    run, so no second job row is written. progress(done, total) is called after each file."""
    source = Path(source).resolve()
    if not source.is_dir():
        raise IngestError(f"source {source} is not a readable folder")
    if _is_within(source, project.root) or _is_within(project.root, source):
        raise IngestError(f"source {source} overlaps the project folder; refusing to ingest "
                          "files inside the project")
    camera_id = None
    if camera is not None:
        camera_id = camera_id_for(project.conn, camera)
        if camera_id is None:
            raise IngestError(f"unknown camera {camera!r}; add it first with 'vanam camera add'")

    try:
        lock = ProjectLock(project.root / LOCK_FILE)
        lock.acquire()
    except LockedError as e:
        raise IngestError(str(e)) from e
    try:
        return _ingest_locked(project, source, camera_id, label, actor, record_job, progress)
    finally:
        lock.release()


def _ingest_locked(project: Project, source: Path, camera_id: int | None, label: str | None,
                   actor: str, record_job: bool = True,
                   progress: Callable[[int, int], None] | None = None) -> IngestResult:
    conn = project.conn
    recovery = RecoveryReport()
    mark_stale_batches(project, actor, recovery)
    recover_originals(project, actor, recovery)

    batch_id = find_resumable_batch(project, str(source))
    resumed = batch_id is not None
    with transaction(conn):
        if batch_id is not None:
            old = conn.execute("SELECT status, camera_id FROM import_batch WHERE id=?",
                               (batch_id,)).fetchone()
            if camera_id is not None and old["camera_id"] != camera_id:
                raise IngestError(f"batch {batch_id} from this source was started for a "
                                  "different camera; resolve that batch first")
            camera_id = old["camera_id"]
            conn.execute("UPDATE import_batch SET status='running', finished_at=NULL WHERE id=?",
                         (batch_id,))
            audit(conn, actor, "batch_resumed", "import_batch", batch_id,
                  before={"status": old["status"]}, after={"status": "running"})
        else:
            batch_id = conn.execute(
                "INSERT INTO import_batch(started_at, source_label, source_path, camera_id, "
                "status) VALUES (?, ?, ?, ?, 'running')",
                (now_utc(), label, str(source), camera_id)).lastrowid
            assert batch_id is not None
            audit(conn, actor, "batch_started", "import_batch", batch_id,
                  after={"source_path": str(source), "label": label, "camera_id": camera_id})
        job_id = conn.execute(
            "INSERT INTO job(kind, params_json, state, created_at, started_at) "
            "VALUES ('ingest', ?, 'running', ?, ?)",
            (json.dumps({"batch_id": batch_id, "source": str(source)}), now_utc(),
             now_utc())).lastrowid if record_job else None

    result = IngestResult(batch_id=batch_id, status="running", resumed=resumed, counts={},
                          recovery=recovery)
    try:
        entries = {e.relpath: e for e in scan(source)}
        for e in entries.values():
            conn.execute("INSERT OR IGNORE INTO ingest_file(batch_id, source_relpath, src_size, "
                         "src_mtime_ns, state) VALUES (?, ?, ?, ?, 'seen')",
                         (batch_id, e.relpath, e.size, e.mtime_ns))
        todo = conn.execute(
            f"SELECT id, source_relpath FROM ingest_file WHERE batch_id=? AND state NOT IN "
            f"({','.join('?' * len(DONE_STATES))}) ORDER BY source_relpath",
            (batch_id, *DONE_STATES)).fetchall()
        total = len(entries)
        done = total - len(todo)
        for row in todo:
            if progress is not None:
                progress(done, total)
            done += 1
            entry = entries.get(row["source_relpath"])
            if entry is None:
                _set_state(conn, row["id"], "source_unreadable",
                           error="file no longer present on source")
                continue
            _process_file(project, batch_id, camera_id, row["id"], entry, actor, result)
    except KeyboardInterrupt:
        with transaction(conn):
            conn.execute("UPDATE import_batch SET status='interrupted' WHERE id=?", (batch_id,))
            if job_id is not None:
                conn.execute("UPDATE job SET state='cancelled', finished_at=? WHERE id=?",
                             (now_utc(), job_id))
            audit(conn, actor, "batch_interrupted", "import_batch", batch_id,
                  before={"status": "running"}, after={"status": "interrupted"})
        raise

    counts = {r[0]: r[1] for r in conn.execute(
        "SELECT state, count(*) FROM ingest_file WHERE batch_id=? GROUP BY state", (batch_id,))}
    status = "complete" if set(counts) <= set(DONE_STATES) else "partial"
    with transaction(conn):
        conn.execute("UPDATE import_batch SET status=?, finished_at=? WHERE id=?",
                     (status, now_utc(), batch_id))
        if job_id is not None:
            conn.execute("UPDATE job SET state='done', finished_at=?, progress_json=? "
                         "WHERE id=?", (now_utc(), json.dumps(counts), job_id))
        audit(conn, actor, "batch_finished", "import_batch", batch_id,
              before={"status": "running"}, after={"status": status, "counts": counts})
    result.status = status
    result.counts = counts
    result.problems = [(r[0], r[1], r[2] or "") for r in conn.execute(
        f"SELECT source_relpath, state, error FROM ingest_file WHERE batch_id=? AND state NOT IN "
        f"({','.join('?' * len(DONE_STATES))}) ORDER BY source_relpath",
        (batch_id, *DONE_STATES))]
    return result


def _set_state(conn: sqlite3.Connection, file_id: int, state: str, *, error: str | None = None,
               sha: str | None = None, media_id: int | None = None,
               capture_id: int | None = None) -> None:
    conn.execute(
        "UPDATE ingest_file SET state=?, error=?, src_sha256=coalesce(?, src_sha256), "
        "media_id=coalesce(?, media_id), capture_id=coalesce(?, capture_id) WHERE id=?",
        (state, error, sha, media_id, capture_id, file_id))


def _process_file(project: Project, batch_id: int, camera_id: int | None, file_id: int,
                  entry: Entry, actor: str, result: IngestResult) -> None:
    conn = project.conn
    kind = project.config.kind_for(entry.relpath)
    if kind is None:
        _set_state(conn, file_id, "skipped_type")
        return
    if entry.error:
        _set_state(conn, file_id, "source_unreadable", error=entry.error)
        return

    for attempt in range(2):
        try:
            st = entry.path.stat()
            conn.execute("UPDATE ingest_file SET src_size=?, src_mtime_ns=? WHERE id=?",
                         (st.st_size, st.st_mtime_ns, file_id))
            sha = sha256_file(entry.path)
        except OSError as e:
            _set_state(conn, file_id, "source_unreadable", error=f"{type(e).__name__}: {e}")
            return
        _set_state(conn, file_id, "hashed", sha=sha)

        media = conn.execute("SELECT id FROM media WHERE sha256=?", (sha,)).fetchone()
        if media is not None:
            _record_duplicate(project, batch_id, camera_id, file_id, entry, int(media[0]), sha,
                              actor, result)
            return

        ext = entry.path.suffix.lower()
        rel = copy.content_relpath(sha, ext)
        dest = project.root / rel
        tmp = copy.temp_path_for(dest)
        try:
            copy.copy_to_temp(entry.path, tmp)
        except OSError as e:
            copy.remove_temp(tmp)
            _set_state(conn, file_id, "copy_failed", error=f"{type(e).__name__}: {e}")
            return

        try:
            st2 = entry.path.stat()
            changed = (st2.st_size, st2.st_mtime_ns) != (st.st_size, st.st_mtime_ns)
        except OSError:
            changed = True
        if changed:
            copy.remove_temp(tmp)
            if attempt == 0:
                continue
            _set_state(conn, file_id, "source_changed",
                       error="source size or mtime changed during copy (after one retry)")
            return

        copy_sha = sha256_file(tmp)
        if copy_sha != sha:
            copy.remove_temp(tmp)
            _set_state(conn, file_id, "hash_mismatch",
                       error=f"copy hashed {copy_sha}, source hashed {sha}")
            return

        _place(project, tmp, dest, sha, actor)
        when = _capture_time(project, dest, kind, st.st_mtime_ns)
        _record_new_media(project, batch_id, camera_id, file_id, entry, sha, kind, st.st_size,
                          rel, when)
        result.new_media += 1
        result.new_captures += 1
        return


def _place(project: Project, tmp: Path, dest: Path, sha: str, actor: str) -> None:
    """Atomically move a verified temp copy into place, reusing an identical existing file."""
    if dest.exists():
        if sha256_file(dest) == sha:
            copy.remove_temp(tmp)                # crash leftover with the same bytes: reuse it
            copy.make_read_only(dest)
            return
        quarantine_file(project, dest, "existing original did not match its name", actor)
    os.rename(tmp, dest)
    copy.fsync_dir(dest.parent)
    copy.make_read_only(dest)


def _capture_time(project: Project, stored: Path, kind: str,
                  src_mtime_ns: int | None) -> CaptureTime:
    cfg = project.config
    return resolve_capture_time(stored, kind, src_mtime_ns, tz=cfg.timezone,
                                video_container_time=cfg.video_container_time)


def _record_new_media(project: Project, batch_id: int, camera_id: int | None, file_id: int,
                      entry: Entry, sha: str, kind: str, size: int,
                      rel: str, when: CaptureTime) -> tuple[int, int]:
    """media + capture + ledger state in one transaction."""
    with transaction(project.conn) as conn:
        now = now_utc()
        media_id = conn.execute(
            "INSERT INTO media(sha256, kind, size_bytes, stored_relpath, created_at) "
            "VALUES (?, ?, ?, ?, ?)", (sha, kind, size, rel, now)).lastrowid
        assert media_id is not None
        capture_id = _insert_capture(conn, media_id, batch_id, camera_id, entry, when,
                                     duplicate=False)
        _set_state(conn, file_id, "copied_verified", media_id=media_id, capture_id=capture_id)
    return media_id, capture_id


def _insert_capture(conn: sqlite3.Connection, media_id: int, batch_id: int,
                    camera_id: int | None, entry: Entry, when: CaptureTime,
                    duplicate: bool) -> int:
    cid = conn.execute(
        "INSERT INTO capture(media_id, batch_id, camera_id, original_filename, original_relpath, "
        "captured_raw, captured_source, timestamp_quality, captured_utc, time_note, "
        "was_duplicate_content, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (media_id, batch_id, camera_id, entry.path.name, entry.relpath, when.raw, when.source,
         when.quality, when.utc, when.note, int(duplicate), now_utc())).lastrowid
    assert cid is not None
    return cid


def _record_duplicate(project: Project, batch_id: int, camera_id: int | None, file_id: int,
                      entry: Entry, media_id: int, sha: str, actor: str,
                      result: IngestResult) -> None:
    """Known content. Re-import of the same occurrence adds nothing; a new occurrence adds a
    capture (camera and time belong to the occurrence). See DECISIONS.md D-003."""
    conn = project.conn
    same = conn.execute(
        "SELECT id FROM capture WHERE media_id=? AND original_relpath=? AND camera_id IS ? "
        "ORDER BY id LIMIT 1", (media_id, entry.relpath, camera_id)).fetchone()
    if same is not None:
        _set_state(conn, file_id, "duplicate", media_id=media_id, capture_id=int(same[0]))
        return
    stored = conn.execute("SELECT kind, stored_relpath FROM media WHERE id=?",
                          (media_id,)).fetchone()
    when = _capture_time(project, project.root / stored["stored_relpath"], stored["kind"],
                         entry.mtime_ns)
    with transaction(conn):
        capture_id = _insert_capture(conn, media_id, batch_id, camera_id, entry, when,
                                     duplicate=True)
        _set_state(conn, file_id, "duplicate", media_id=media_id, capture_id=capture_id)
        others = flag_cross_camera(conn, capture_id, actor)
    result.new_captures += 1
    if others:
        result.cross_camera.append(CrossCameraFlag(entry.relpath, sha, others))
