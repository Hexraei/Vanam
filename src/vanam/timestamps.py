"""Capture-time interpretation (docs/CONTEXT.md section 10 step 2).

Raw strings are kept as read. Camera clocks carry no timezone, so local times are interpreted in
the project timezone and stored as UTC. A filesystem fallback is labelled as such and never
presented as a true capture time.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from vanam.db.repo import audit, transaction
from vanam.ingest.exif import read_exif_datetime_original, read_video_creation_time
from vanam.project import Project
from vanam.textsafe import storable

_CAMERA_DT = re.compile(
    r"^(\d{4})[:\-](\d{2})[:\-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})(?:[.,]\d+)?$")


@dataclass(frozen=True)
class CaptureTime:
    raw: str | None          # the string the time was derived from, exactly as read
    source: str              # exif | container | filesystem | none
    quality: str             # exif | container | fs_fallback | unknown
    utc: str | None          # UTC ISO-8601, seconds precision
    note: str | None         # why a fallback was used, or what odd value was seen


def parse_camera_datetime(raw: str) -> datetime | None:
    """'YYYY:MM:DD HH:MM:SS' (also '-' date separators, fractional seconds). None if odd."""
    m = _CAMERA_DT.match(raw.strip().strip("\x00").strip())
    if not m:
        return None
    year, month, day, hour, minute, second = (int(g) for g in m.groups())
    try:
        return datetime(year, month, day, hour, minute, second)
    except ValueError:
        return None


def local_to_utc_iso(local: datetime, tz: str) -> str:
    aware = local.replace(tzinfo=ZoneInfo(tz))
    return aware.astimezone(UTC).isoformat(timespec="seconds")


def utc_iso_to_local(utc_iso: str, tz: str) -> str:
    """For display to operators: local wall time in the project zone."""
    return datetime.fromisoformat(utc_iso).astimezone(ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M:%S")


def _parse_container_time(raw: str, tz: str, interpret_as: str) -> str | None:
    text = raw.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.year < 1971:                 # 1970/1904 epochs mean "not set"
        return None
    naive = parsed.replace(tzinfo=None)
    if interpret_as == "local":
        return local_to_utc_iso(naive, tz)
    return naive.replace(tzinfo=UTC).isoformat(timespec="seconds")


def _fallback(src_mtime_ns: int | None, note: str) -> CaptureTime:
    if src_mtime_ns is None:
        return CaptureTime(None, "none", "unknown", None, note + "; no filesystem time either")
    try:
        utc = datetime.fromtimestamp(src_mtime_ns / 1e9, UTC).isoformat(timespec="seconds")
    except (OSError, OverflowError, ValueError):       # a damaged card can claim any file time
        return CaptureTime(None, "none", "unknown", None,
                           note + "; the card file's modification time is out of range")
    return CaptureTime(utc, "filesystem", "fs_fallback", utc,
                       note + "; using the card file's modification time (low quality)")


def resolve_capture_time(path: str | Path, kind: str, src_mtime_ns: int | None, *, tz: str,
                         video_container_time: str = "utc") -> CaptureTime:
    """Best available capture time for one stored file. Never raises for bad files: whatever a
    reader or a conversion trips over becomes a fallback, with the reason in the note."""
    try:
        return _best_capture_time(path, kind, src_mtime_ns, tz, video_container_time)
    except Exception as e:
        return _fallback(src_mtime_ns, f"capture time could not be read ({type(e).__name__})")


def _best_capture_time(path: str | Path, kind: str, src_mtime_ns: int | None, tz: str,
                       video_container_time: str) -> CaptureTime:
    if kind == "image":
        try:
            raw = read_exif_datetime_original(path)
        except OSError as e:
            return _fallback(src_mtime_ns, f"image unreadable for EXIF ({type(e).__name__})")
        if raw is None:
            return _fallback(src_mtime_ns, "no EXIF DateTimeOriginal")
        local = parse_camera_datetime(raw)
        if local is None:
            return _fallback(src_mtime_ns, f"EXIF DateTimeOriginal unparseable: {raw!r}")
        try:
            exif_utc = local_to_utc_iso(local, tz)
        except (OverflowError, ValueError):            # year 1 or 9999 has no UTC equivalent
            return _fallback(src_mtime_ns, f"EXIF DateTimeOriginal out of range: {raw!r}")
        return CaptureTime(raw, "exif", "exif", exif_utc, None)

    raw = read_video_creation_time(path)
    if raw is None:
        return _fallback(src_mtime_ns, "no container creation time (or ffprobe unavailable)")
    raw = storable(raw)
    utc = _parse_container_time(raw, tz, video_container_time)
    if utc is None:
        return _fallback(src_mtime_ns, f"container creation time unparseable: {raw!r}")
    note = None if video_container_time == "utc" else "container time interpreted as local"
    return CaptureTime(raw, "container", "container", utc, note)


def time_quality_summary(conn: sqlite3.Connection, batch_id: int | None = None) -> dict[str, int]:
    sql = "SELECT timestamp_quality, count(*) FROM capture"
    args: tuple[int, ...] = ()
    if batch_id is not None:
        sql += " WHERE batch_id=?"
        args = (batch_id,)
    return {r[0]: r[1] for r in conn.execute(sql + " GROUP BY timestamp_quality", args)}


def fill_missing_times(project: Project, batch_id: int | None = None,
                       actor: str = "cli") -> int:
    """Read times for captures never read before (imported before M2). Never touches a capture
    that already has a time, a note, or a confirmed offset. Returns how many were filled."""
    conn = project.conn
    sql = ("SELECT c.id, m.kind, m.stored_relpath, f.src_mtime_ns FROM capture c "
           "JOIN media m ON m.id=c.media_id "
           "LEFT JOIN ingest_file f ON f.capture_id=c.id AND f.batch_id=c.batch_id "
           "WHERE c.captured_source='none' AND c.timestamp_quality='unknown' "
           "AND c.captured_utc IS NULL AND c.time_note IS NULL AND c.clock_offset_id IS NULL")
    args: tuple[int, ...] = ()
    if batch_id is not None:
        sql += " AND c.batch_id=?"
        args = (batch_id,)
    rows = conn.execute(sql + " ORDER BY c.id", args).fetchall()
    if not rows:
        return 0
    cfg = project.config
    results = [(r["id"], resolve_capture_time(project.root / r["stored_relpath"], r["kind"],
                                              r["src_mtime_ns"], tz=cfg.timezone,
                                              video_container_time=cfg.video_container_time))
               for r in rows]
    with transaction(conn):
        for capture_id, t in results:
            conn.execute("UPDATE capture SET captured_raw=?, captured_source=?, "
                         "timestamp_quality=?, captured_utc=?, time_note=? WHERE id=?",
                         (t.raw, t.source, t.quality, t.utc, t.note, capture_id))
        quality: dict[str, int] = {}
        for _, t in results:
            quality[t.quality] = quality.get(t.quality, 0) + 1
        audit(conn, actor, "times_filled", "capture", None,
              after={"batch_id": batch_id, "count": len(results), "quality": quality,
                     "capture_ids": [c for c, _ in results]})
    return len(results)
