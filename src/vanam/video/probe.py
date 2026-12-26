"""ffprobe wrapper: read container facts about a video file.

Facts are used to fill the probe columns of `media` (width, height, duration_s, fps), which the
schema allows to change once, from NULL to a value (D-005). ffprobe is never required to be
present: callers get None when it is missing or the file cannot be probed.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from vanam.ingest.exif import LOCAL_FILES_ONLY, find_tool


@dataclass(frozen=True)
class ProbeResult:
    width: int | None
    height: int | None
    duration_s: float | None
    fps: float | None


def ffprobe_path() -> str | None:
    return find_tool("ffprobe")


def _parse_fps(value: str | None) -> float | None:
    if not value:
        return None
    if "/" in value:
        num, _, den = value.partition("/")
        try:
            d = float(den)
            return float(num) / d if d else None
        except ValueError:
            return None
    try:
        return float(value)
    except ValueError:
        return None


def probe_video(path: str | Path, *, timeout: int = 60) -> ProbeResult | None:
    """Probe one video file. Returns None when ffprobe is absent or the file is unreadable."""
    exe = ffprobe_path()
    if exe is None:
        return None
    try:
        out = subprocess.run(
            [exe, "-v", "error", *LOCAL_FILES_ONLY, "-print_format", "json", "-show_streams",
             "-show_format", "--", str(path)],
            capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    try:
        data = json.loads(out.stdout or "{}")
    except json.JSONDecodeError:
        return None
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        return None
    duration = None
    for candidate in (video.get("duration"), (data.get("format") or {}).get("duration")):
        try:
            if candidate is not None and float(candidate) > 0:
                duration = float(candidate)
                break
        except (TypeError, ValueError):
            continue
    fps = _parse_fps(video.get("avg_frame_rate")) or _parse_fps(video.get("r_frame_rate"))
    return ProbeResult(
        width=video.get("width") if isinstance(video.get("width"), int) else None,
        height=video.get("height") if isinstance(video.get("height"), int) else None,
        duration_s=duration,
        fps=fps if fps and fps > 0 else None)
