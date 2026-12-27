"""Shared helpers for the labelled species evaluation set (see eval/README.md).

The manifest (eval/MANIFEST.csv) is the single source of truth. Images live outside the repo.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MANIFEST = REPO / "eval" / "MANIFEST.csv"
DEFAULT_IMAGE_ROOT = Path("D:/vanam-misc/vanam-eval-data/images")
USER_AGENT = "vanam-eval/1.0 (open-licence wildlife evaluation set builder)"
MAX_EDGE = 1280

COLUMNS = [
    "file", "species_label", "species_slug", "scientific_name", "source", "source_url",
    "author", "licence", "source_type", "country", "split", "sha256", "width", "height",
    "image_url",
]  # fmt: skip

# Only these licences may appear in the manifest.
ALLOWED_LICENCES = {"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "CC-BY-3.0", "CC-BY-SA-3.0",
                    "PD", "CDLA-Permissive-1.0"}  # fmt: skip
SOURCE_TYPES = {"camera_trap", "field_photo"}
SPLITS = {"tune", "test"}
SHA_RE = re.compile(r"^[0-9a-f]{64}$")

HEADER_COMMENT = (
    "# Vanam species evaluation set. The 'test' split is LOCKED: never use it to choose "
    "thresholds, prompts or settings.\n"
)


def read_manifest(path: Path = MANIFEST) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as f:
        lines = [ln for ln in f if not ln.startswith("#")]
    return list(csv.DictReader(lines))


def write_manifest(rows: list[dict[str, str]], path: Path = MANIFEST) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        f.write(HEADER_COMMENT)
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def validate_rows(rows: list[dict[str, str]]) -> list[str]:
    """Return a list of problems (empty when the manifest is valid)."""
    problems: list[str] = []
    seen_sha: dict[str, str] = {}
    seen_file: set[str] = set()
    for n, row in enumerate(rows, start=2):
        missing = [c for c in COLUMNS if c not in row]
        if missing:
            problems.append(f"row {n}: missing columns {missing}")
            continue
        required = ("file", "species_label", "species_slug", "source", "source_url", "author",
                    "image_url")
        for c in required:
            if not (row[c] or "").strip():
                problems.append(f"row {n}: empty {c}")
        if row["licence"] not in ALLOWED_LICENCES:
            problems.append(f"row {n}: licence {row['licence']!r} not allowed")
        if row["source_type"] not in SOURCE_TYPES:
            problems.append(f"row {n}: bad source_type {row['source_type']!r}")
        if row["split"] not in SPLITS:
            problems.append(f"row {n}: bad split {row['split']!r}")
        if not SHA_RE.match(row["sha256"] or ""):
            problems.append(f"row {n}: bad sha256")
        elif row["sha256"] in seen_sha:
            problems.append(f"row {n}: duplicate sha256 (also {seen_sha[row['sha256']]})")
        else:
            seen_sha[row["sha256"]] = row["file"]
        if row["file"] in seen_file:
            problems.append(f"row {n}: duplicate file {row['file']}")
        seen_file.add(row["file"])
        for c in ("width", "height"):
            if not (row[c] or "").isdigit():
                problems.append(f"row {n}: {c} not an integer")
    return problems


def process_image(data: bytes) -> tuple[bytes, int, int]:
    """Decode, fix EXIF rotation, resize to MAX_EDGE on the long edge, return JPEG bytes."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        return buf.getvalue(), im.width, im.height


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
