"""Frame extraction for video captures with ffmpeg (docs/CONTEXT.md section 10 step 3).

Frames are derived data: regenerable from the original, never a custody copy. One video yields
frames at a configurable interval (video.frame_interval_seconds), always including the first and
last frame; the rule is recorded verbatim in frame.extract_rule. Extraction is resumable: a media
whose frames for the current rule are all present on disk and in the index is skipped.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field

from vanam.db.repo import transaction
from vanam.ingest.exif import LOCAL_FILES_ONLY, find_tool
from vanam.project import Project
from vanam.video.probe import probe_video

JPEG_QUALITY = 3  # ffmpeg -q:v scale (2 best .. 31 worst); 3 is the run-of-record default

# ffmpeg 8.x refuses to open the mjpeg encoder for limited-range YUV input
# ("Non full-range YUV is non-standard") unless strictness is relaxed; older ffmpeg
# wrote the same limited-range JPEGs silently. Keep the historical output bytes and
# pass -strict unofficial on every mjpeg encode so CI (Ubuntu 26.04, ffmpeg 8.0) and
# older local installs (4.4+) behave identically.
MJPEG_STRICT = ["-strict", "unofficial"]


class FrameError(Exception):
    pass


@dataclass
class ExtractResult:
    media_processed: int = 0
    frames_written: int = 0
    media_skipped: int = 0
    probed: int = 0
    errors: list[str] = field(default_factory=list)


def _run_ffmpeg(args: list[str], timeout: int = 300) -> None:
    """args start with the options of the one input file, so the whitelist applies to it."""
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        raise FrameError("ffmpeg was not found on PATH")
    try:
        out = subprocess.run([ffmpeg, "-v", "error", "-y", *LOCAL_FILES_ONLY, *args],
                             capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as e:
        raise FrameError(f"ffmpeg timed out on {' '.join(args[:2])}") from e
    except OSError as e:
        raise FrameError(f"ffmpeg failed to start: {e}") from e
    if out.returncode != 0:
        raise FrameError(f"ffmpeg failed: {out.stderr.strip()[:300]}")


def _rule_string(interval: float) -> str:
    return f"fps={1.0 / interval:g};first_last"


def extract_media_frames(proj: Project, media_id: int, relpath: str, interval: float) -> int:
    """Extract frames for one video; returns the number of frames written. Not idempotent by
    itself: callers check skip state first."""
    src = proj.root / relpath  # stored_relpath includes the originals/ prefix
    probe = probe_video(src)
    duration = probe.duration_s if probe else None

    outdir = proj.root / "frames" / str(media_id)
    outdir.mkdir(parents=True, exist_ok=True)
    fps = 1.0 / interval
    grid_pattern = str(outdir / "grid_%04d.jpg")
    _run_ffmpeg(["-i", str(src), "-vf", f"fps={fps:g}", "-q:v", str(JPEG_QUALITY),
                 *MJPEG_STRICT, grid_pattern])
    grid_files = sorted(outdir.glob("grid_*.jpg"))
    if not grid_files:
        raise FrameError(f"ffmpeg produced no frames for media {media_id}")

    rule = _rule_string(interval)
    rows: list[tuple[int, float, str, str]] = []  # frame_index, t_offset_s, rule, relpath
    for i, gf in enumerate(grid_files):
        target = outdir / f"{i:04d}.jpg"
        gf.replace(target)
        rows.append((i, i * interval, rule, f"frames/{media_id}/{i:04d}.jpg"))

    # Always include the last frame (spec step 3), unless the grid already covers it.
    last_offset = None
    if duration is not None:
        last_offset = duration
        if rows and abs(rows[-1][1] - duration) < interval / 2:
            last_offset = None
    if last_offset is not None:
        idx = rows[-1][0] + 1 if rows else 0
        target = outdir / f"{idx:04d}.jpg"
        _run_ffmpeg(["-sseof", "-0.1", "-i", str(src), "-frames:v", "1",
                     "-q:v", str(JPEG_QUALITY), *MJPEG_STRICT, str(target)])
        if target.exists():
            rows.append((idx, last_offset, rule, f"frames/{media_id}/{idx:04d}.jpg"))

    with transaction(proj.conn):
        if probe is not None:
            proj.conn.execute(
                """UPDATE media SET
                     width = COALESCE(width, ?), height = COALESCE(height, ?),
                     duration_s = COALESCE(duration_s, ?), fps = COALESCE(fps, ?)
                   WHERE id = ?""",
                (probe.width, probe.height, probe.duration_s, probe.fps, media_id))
        proj.conn.executemany(
            """INSERT INTO frame (media_id, frame_index, t_offset_s, extract_rule, frame_relpath)
               VALUES (?, ?, ?, ?, ?)""", [(media_id, *r) for r in rows])
    return len(rows)


def extract_frames(proj: Project, *, batch_size: int = 50) -> ExtractResult:
    """Extract frames for all active video media missing the current rule's frame set."""
    if find_tool("ffmpeg") is None or find_tool("ffprobe") is None:
        raise FrameError(
            "ffmpeg and ffprobe are required for video frame extraction but were not found on "
            "PATH. Install them (Windows: choco install ffmpeg) and rerun.")
    if not proj.config.placeholder_thresholds_accepted:
        raise FrameError(
            "acceptance.placeholder_thresholds_accepted is false in vanam.toml: frame "
            "extraction uses the development placeholder video.frame_interval_seconds, which is "
            "not a validated value. Re-enable the acknowledgement or calibrate first (Phase 0).")
    interval = proj.config.frame_interval_seconds
    if interval is None:
        raise FrameError(
            "video.frame_interval_seconds is not set in vanam.toml; set it (see the template) "
            "before running extract-frames.")
    rule = _rule_string(interval)
    result = ExtractResult()
    videos = proj.conn.execute(
        "SELECT id, stored_relpath FROM media WHERE kind = 'video'"
        " ORDER BY id").fetchall()
    for row in videos:
        media_id, relpath = row["id"], row["stored_relpath"]
        existing = proj.conn.execute(
            "SELECT frame_index, t_offset_s, frame_relpath FROM frame "
            "WHERE media_id = ? AND extract_rule = ? ORDER BY frame_index",
            (media_id, rule)).fetchall()
        missing = [r for r in existing
                   if not (proj.root / r["frame_relpath"]).exists()]
        if existing and not missing:
            result.media_skipped += 1
            continue
        if existing:
            # Frame rows are append-only (schema trigger). Frames are derived data, so a file
            # gone from disk is regenerated at its recorded offset; rows are reused as-is.
            src = proj.root / relpath
            for r in missing:
                try:
                    _run_ffmpeg(["-ss", f"{r['t_offset_s']:.3f}", "-i", str(src),
                                 "-frames:v", "1", "-q:v", str(JPEG_QUALITY),
                                 *MJPEG_STRICT, str(proj.root / r["frame_relpath"])])
                except FrameError as e:
                    result.errors.append(f"media {media_id} ({relpath}): {e}")
                    break
            else:
                result.media_processed += 1
                result.frames_written += len(missing)
            continue
        try:
            n = extract_media_frames(proj, media_id, relpath, interval)
        except FrameError as e:
            result.errors.append(f"media {media_id} ({relpath}): {e}")
            continue
        result.media_processed += 1
        result.frames_written += n
        if batch_size and result.media_processed >= batch_size:
            break
    return result
