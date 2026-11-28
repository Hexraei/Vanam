"""Raw capture-time readers. They return strings exactly as the file holds them; interpretation
happens in vanam.timestamps."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from PIL import Image, UnidentifiedImageError

EXIF_IFD = 0x8769
DATETIME_ORIGINAL = 0x9003


def read_exif_datetime_original(path: str | Path) -> str | None:
    """EXIF DateTimeOriginal as stored, or None if absent. Raises OSError if unreadable."""
    try:
        with Image.open(path) as img:
            value = img.getexif().get_ifd(EXIF_IFD).get(DATETIME_ORIGINAL)
    except UnidentifiedImageError as e:
        raise OSError(f"not a readable image: {e}") from e
    except (ValueError, SyntaxError) as e:          # Pillow raises these on broken EXIF
        raise OSError(f"EXIF unreadable: {e}") from e
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("ascii", errors="replace")
    return str(value)


def ffprobe_available() -> bool:
    return shutil.which("ffprobe") is not None


def parse_ffprobe_creation_time(output: str) -> str | None:
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return None
    tags = (data.get("format") or {}).get("tags") or {}
    value = tags.get("creation_time")
    return str(value) if value else None


def read_video_creation_time(path: str | Path) -> str | None:
    """Container creation_time via ffprobe. None if ffprobe is missing or finds nothing."""
    if not ffprobe_available():
        return None
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_entries",
             "format_tags=creation_time", str(path)],
            capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return parse_ffprobe_creation_time(proc.stdout)
