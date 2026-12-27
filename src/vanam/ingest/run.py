"""`vanam ingest`: checksummed, resumable, never-overwriting import of a camera card.

Behaviour follows docs/CONTEXT.md section 10 step 1. Fault seams used by tests are the
module-level functions `copy.copy_to_temp` and `_record_new_media`.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import stat
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from vanam.cameras import camera_id_for, flag_cross_camera
from vanam.db.repo import audit, transaction
from vanam.ingest import copy, faults
from vanam.ingest import hash as hashing
from vanam.ingest.hash import sha256_file
from vanam.ingest.lock import LockedError, ProjectLock
from vanam.ingest.paths import is_within, really_inside
from vanam.ingest.resume import (
    DONE_STATES,
    RecoveryReport,
    find_resumable_batch,
    mark_stale_batches,
    quarantine_file,
    recover_originals,
    same_card,
    same_listing,
)
from vanam.ingest.scan import Entry, int64, scan
from vanam.ingest.volume import volume_identity
from vanam.project import Project
from vanam.textsafe import storable
from vanam.timestamps import CaptureTime, resolve_capture_time
from vanam.timeutil import now_utc

log = logging.getLogger("vanam.ingest")

LOCK_FILE = ".ingest.lock"
LINK_NOT_FOLLOWED = "link not followed"


class IngestError(Exception):
    pass


class IngestStopped(Exception):
    """should_stop said so. What was copied is kept; the same card carries on from there."""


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


def ingest(project: Project, source: str | Path, camera: str | None = None,
           label: str | None = None, actor: str = "cli", *, record_job: bool = True,
           progress: Callable[[int, int], None] | None = None,
           on_batch: Callable[[int], None] | None = None,
           expect_batch: int | None = None,
           should_stop: Callable[[], bool] = lambda: False) -> IngestResult:
    """record_job=False when a caller's own job (the web "prepare" job) already tracks this
    run, so no second job row is written. progress(done, total) is called after each file.
    on_batch gets the batch id before the first copy; a caller that repeats a run passes it back as
    expect_batch, and the import is refused if another card is in the slot by then.
    should_stop() is asked during the scan and between files; when true, the batch is marked
    interrupted and IngestStopped is raised."""
    source = Path(source).resolve()
    if not source.is_dir():
        raise IngestError(f"source {source} is not a readable folder")
    if is_within(source, project.root) or is_within(project.root, source):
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
        return _ingest_locked(project, source, camera_id, label, actor, record_job, progress,
                              on_batch, expect_batch, should_stop)
    finally:
        lock.release()


def _ingest_locked(project: Project, source: Path, camera_id: int | None, label: str | None,
                   actor: str, record_job: bool = True,
                   progress: Callable[[int, int], None] | None = None,
                   on_batch: Callable[[int], None] | None = None,
                   expect_batch: int | None = None,
                   should_stop: Callable[[], bool] = lambda: False) -> IngestResult:
    conn = project.conn
    recovery = RecoveryReport()
    mark_stale_batches(project, actor, recovery)
    recover_originals(project, actor, recovery)

    # The card is listed before a batch is chosen: only its files can say which card it is.
    source_path, volume = storable(str(source)), volume_identity(source)
    entries = {}
    for e in scan(source):
        if should_stop():
            raise IngestStopped
        entries[e.relpath] = e
    if expect_batch is not None and not (same_card(conn, expect_batch, entries, volume)
                                         or same_listing(conn, expect_batch, entries, volume)):
        raise IngestError(f"the card in {source_path} is not the one this import started with, or "
                          "its files have changed. Put the first card back and press Retry, or "
                          "start a new import for this card")
    batch_id = find_resumable_batch(project, source_path, entries, volume)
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
                "INSERT INTO import_batch(started_at, source_label, source_path, source_volume, "
                "camera_id, status) VALUES (?, ?, ?, ?, ?, 'running')",
                (now_utc(), label, source_path, volume, camera_id)).lastrowid
            assert batch_id is not None
            audit(conn, actor, "batch_started", "import_batch", batch_id,
                  after={"source_path": source_path, "label": label, "camera_id": camera_id})
        conn.executemany("INSERT OR IGNORE INTO ingest_file(batch_id, source_relpath, src_size, "
                         "src_mtime_ns, state) VALUES (?, ?, ?, ?, 'seen')",
                         [(batch_id, e.relpath, e.size, e.mtime_ns) for e in entries.values()])
        job_id = conn.execute(
            "INSERT INTO job(kind, params_json, state, created_at, started_at) "
            "VALUES ('ingest', ?, 'running', ?, ?)",
            (json.dumps({"batch_id": batch_id, "source": source_path}), now_utc(),
             now_utc())).lastrowid if record_job else None

    result = IngestResult(batch_id=batch_id, status="running", resumed=resumed, counts={},
                          recovery=recovery)
    if on_batch is not None:
        on_batch(batch_id)
    try:
        if resumed:
            _requeue_broken(project, batch_id)
        todo = conn.execute(
            f"SELECT id, source_relpath, src_size, src_mtime_ns FROM ingest_file "
            f"WHERE batch_id=? AND state NOT IN "
            f"({','.join('?' * len(DONE_STATES))}) ORDER BY source_relpath",
            (batch_id, *DONE_STATES)).fetchall()
        total = len(entries)
        done = total - len(todo)
        for row in todo:
            if should_stop():
                raise IngestStopped
            if progress is not None:
                progress(done, total)
            done += 1
            rel, entry = row["source_relpath"], entries.get(row["source_relpath"])
            if entry is None:
                if rel.endswith("/") and os.path.isdir(source / rel):
                    # A folder that could not be listed before: its files now have their own rows.
                    _set_state(conn, row["id"], "skipped_type")
                else:
                    _set_state(conn, row["id"], "source_unreadable",
                               error="file no longer present on source")
                continue
            try:
                _process_file(project, source, batch_id, camera_id, row["id"], entry, actor,
                              result, (row["src_size"], row["src_mtime_ns"]))
            except Exception as e:      # one bad file never stops the card (D-071)
                log.warning("a file could not be imported", exc_info=True)
                _set_state(conn, row["id"], "copy_failed",
                           error=faults.describe(faults.UNEXPECTED, e))
    except (KeyboardInterrupt, IngestStopped):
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
    # Files that need attention: not done, or skipped with a note (a link that was not followed).
    result.problems = [(r[0], r[1], r[2] or "") for r in conn.execute(
        f"SELECT source_relpath, state, error FROM ingest_file WHERE batch_id=? AND (state NOT IN "
        f"({','.join('?' * len(DONE_STATES))}) OR (state='skipped_type' AND error IS NOT NULL)) "
        f"ORDER BY source_relpath", (batch_id, *DONE_STATES))]
    links = sum(error == LINK_NOT_FOLLOWED for _, _, error in result.problems)
    if links:
        log.warning("%d link(s) on the source were not followed; what they point to was not "
                    "imported", links)
    return result


def _requeue_broken(project: Project, batch_id: int) -> None:
    """On resume, a finished file whose stored original is gone or cut short is looked at again."""
    broken = [r["id"] for r in project.conn.execute(
        "SELECT f.id, m.stored_relpath, m.size_bytes FROM ingest_file f JOIN media m "
        "ON m.id=f.media_id WHERE f.batch_id=? AND f.state IN ('copied_verified','duplicate')",
        (batch_id,)) if _stored_fault(project, r["stored_relpath"], r["size_bytes"])]
    for file_id in broken:
        _set_state(project.conn, file_id, "seen")


def _set_state(conn: sqlite3.Connection, file_id: int, state: str, *, error: str | None = None,
               sha: str | None = None, media_id: int | None = None,
               capture_id: int | None = None) -> None:
    conn.execute(
        "UPDATE ingest_file SET state=?, error=?, src_sha256=coalesce(?, src_sha256), "
        "media_id=coalesce(?, media_id), capture_id=coalesce(?, capture_id) WHERE id=?",
        (state, error, sha, media_id, capture_id, file_id))


def _process_file(project: Project, source: Path, batch_id: int, camera_id: int | None,
                  file_id: int, entry: Entry, actor: str, result: IngestResult,
                  recorded: tuple[int | None, int | None]) -> None:
    conn = project.conn
    if entry.is_link:
        _set_state(conn, file_id, "skipped_type", error=LINK_NOT_FOLLOWED)
        return
    if entry.error:         # before the type check: an unreadable folder has no media extension
        _set_state(conn, file_id, "source_unreadable", error=entry.error)
        return
    kind = project.config.kind_for(entry.path)
    if kind is None:
        _set_state(conn, file_id, "skipped_type")
        return

    for attempt in range(2):
        # The scan may be long past: a folder can have been swapped for a link since (D-078).
        if not really_inside(entry.path, source):
            _set_state(conn, file_id, "skipped_type", error=LINK_NOT_FOLLOWED)
            return
        try:
            st = entry.path.stat()
            now_stat = (st.st_size, int64(st.st_mtime_ns))
            if now_stat != recorded:        # only a changed file costs a commit here
                conn.execute("UPDATE ingest_file SET src_size=?, src_mtime_ns=? WHERE id=?",
                             (*now_stat, file_id))
                recorded = now_stat
            sha = sha256_file(entry.path)
        except OSError as e:
            _set_state(conn, file_id, "source_unreadable",
                       error=faults.describe("source_unreadable", e))
            return
        if not really_inside(entry.path, source):
            _set_state(conn, file_id, "skipped_type", error=LINK_NOT_FOLLOWED)
            return
        _set_state(conn, file_id, "hashed", sha=sha)

        media = conn.execute("SELECT id, stored_relpath, size_bytes FROM media WHERE sha256=?",
                             (sha,)).fetchone()
        if media is not None:
            fault = _duplicate_fault(project, entry.path, media["stored_relpath"],
                                     media["size_bytes"], sha)
            if fault is not None:       # known, but not safely in the project (D-077)
                _set_state(conn, file_id, "copy_failed", error=fault, media_id=int(media["id"]))
                return
            _record_duplicate(project, batch_id, camera_id, file_id, entry, int(media["id"]), sha,
                              actor, result)
            return

        ext = entry.path.suffix.lower()
        rel = copy.content_relpath(sha, ext)
        dest = project.root / rel
        tmp = copy.temp_path_for(dest)
        try:
            problem = _copy_and_place(project, source, entry, st, sha, tmp, dest, actor)
        except Exception:
            _discard_temp(tmp)
            raise
        if problem is not None:
            _discard_temp(tmp)
            if problem[0] == "source_changed" and attempt == 0:
                continue
            _set_state(conn, file_id, problem[0], error=problem[1])
            return

        when = _capture_time(project, dest, kind, st.st_mtime_ns)
        _record_new_media(project, batch_id, camera_id, file_id, entry, sha, kind, st.st_size,
                          rel, when)
        result.new_media += 1
        result.new_captures += 1
        return


def _copy_and_place(project: Project, source: Path, entry: Entry, before: os.stat_result,
                    sha: str, tmp: Path, dest: Path, actor: str) -> tuple[str, str] | None:
    """None when the checked copy is in place, else the (state, error) to record."""
    try:
        copy.copy_to_temp(entry.path, tmp)
    except OSError as e:
        return "copy_failed", faults.describe("copy_failed", e)
    if not really_inside(entry.path, source):
        return "skipped_type", LINK_NOT_FOLLOWED
    try:
        after = entry.path.stat()
        changed = (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns)
    except OSError:
        changed = True
    if changed:
        return "source_changed", "source size or mtime changed during copy (after one retry)"
    copy_sha = sha256_file(tmp)
    if copy_sha != sha:
        return "hash_mismatch", f"copy hashed {copy_sha}, source hashed {sha}"
    _place(project, tmp, dest, sha, actor)
    return None


def _discard_temp(tmp: Path) -> None:
    try:
        copy.remove_temp(tmp)
    except OSError:
        log.warning("a temp file could not be removed; the next import cleans it up")


def _stored_fault(project: Project, rel: str, size: int) -> str | None:
    """Is the stored original still there with its recorded size? (Not a re-hash: `vanam verify`
    does that.)"""
    try:
        st = os.stat(project.root / rel)
    except OSError:
        return faults.ORIGINAL_MISSING
    if not stat.S_ISREG(st.st_mode):
        return faults.ORIGINAL_MISSING
    return None if st.st_size == size else faults.ORIGINAL_CHANGED


def _duplicate_fault(project: Project, source_file: Path, rel: str, size: int,
                     sha: str) -> str | None:
    """Does the stored original still hold the content just read from the source? Photos are
    hashed in full; a long video is compared with the source file at a few places (D-077)."""
    fault = _stored_fault(project, rel, size)
    if fault is not None:
        return fault
    stored = project.root / rel
    wanted = None if size <= hashing.FULL_CHECK_MAX else hashing.sample_file(source_file, size)
    try:
        same = (sha256_file(stored) == sha if wanted is None
                else hashing.sample_file(stored, size) == wanted)
    except OSError:
        return faults.ORIGINAL_MISSING
    return None if same else faults.ORIGINAL_CHANGED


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
        (media_id, batch_id, camera_id, storable(entry.path.name), entry.relpath, when.raw,
         when.source, when.quality, when.utc, when.note, int(duplicate), now_utc())).lastrowid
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
