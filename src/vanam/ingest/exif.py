"""Raw capture-time readers. They return strings exactly as the file holds them; interpretation
happens in vanam.timestamps."""

from __future__ import annotations

import json
import os
import subprocess
import sys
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
    except OSError:
        raise
    except Exception as e:   # broken EXIF, a decompression-bomb header, or a parser fault
        raise OSError(f"EXIF unreadable: {type(e).__name__}") from e
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("ascii", errors="replace")
    return str(value)


def find_tool(name: str) -> str | None:
    """Absolute path of a program on PATH, or None. The current folder is never searched, not
    even when PATH names it: Vanam may be started from a card, and Windows would run the card's
    program first (shutil.which and CreateProcess both look there)."""
    here = os.path.normcase(os.path.realpath(os.curdir))
    filename = f"{name}.exe" if sys.platform == "win32" else name
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        folder = folder.strip('"')
        if not os.path.isabs(folder) or os.path.normcase(os.path.realpath(folder)) == here:
            continue
        candidate = os.path.join(folder, filename)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


# An input option: a video file can name other files or addresses to open (D-079).
LOCAL_FILES_ONLY = ("-protocol_whitelist", "file")


def ffprobe_available() -> bool:
    return find_tool("ffprobe") is not None


def parse_ffprobe_creation_time(output: str) -> str | None:
    try:
        value = json.loads(output)["format"]["tags"]["creation_time"]
    except (ValueError, KeyError, TypeError, IndexError, RecursionError):
        return None
    return str(value) if value else None


def read_video_creation_time(path: str | Path) -> str | None:
    """Container creation_time via ffprobe. None if ffprobe is missing or finds nothing."""
    ffprobe = find_tool("ffprobe")
    if ffprobe is None:
        return None
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "quiet", *LOCAL_FILES_ONLY, "-print_format", "json",
             "-show_entries", "format_tags=creation_time", str(path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            check=False)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return parse_ffprobe_creation_time(proc.stdout)
