"""Cached review thumbnails: derived JPEGs under frames/thumbs/, never next to originals."""

from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageOps

from vanam.project import Project

THUMB_MAX_SIDE = 320
THUMB_QUALITY = 80


def thumbnail_for(project: Project, frame_id: int, source: Path) -> Path:
    """Return frames/thumbs/<frame_id>.jpg, creating it once from ``source``.

    Written to a temp name and renamed, so a half-written thumbnail is never served."""
    out_dir = project.root / "frames" / "thumbs"
    out = out_dir / f"{frame_id}.jpg"
    if out.is_file():
        return out
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / f".{frame_id}.{os.getpid()}.tmp"
    try:
        with Image.open(source) as opened:
            img = ImageOps.exif_transpose(opened)
            img.thumbnail((THUMB_MAX_SIDE, THUMB_MAX_SIDE))
            img.convert("RGB").save(tmp, "JPEG", quality=THUMB_QUALITY)
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)  # a failed write never leaves a half file behind
    return out
