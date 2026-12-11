"""Burst reuse gate (burst_gate_v1): detect once per static burst (D-056).

Camera traps fire bursts (usually 3 stills in 1-2 s, or video frames at a fixed interval). A
follow-up frame that is nearly identical to the last frame sent to the detector can reuse that
frame's detections instead of running the detector again. This module holds the pure parts:
a cheap image change measure, and burst planning. analyze.py does the database work.

Change measure (measured on 2,377 labelled LILA camera-trap images; see README and D-056):
- load: greyscale, decoded small (JPEG draft), resized to 320x240, 16 rows cropped top and
  bottom (camera info bars), then a gamma lift a = sqrt(a) * 16 so dark regions (night, dusk)
  are not flattened to near zero.
- change(a, b, z): subtract each image's mean (a global brightness shift alone is not a
  change), split into a 6 x 8 tile grid, and per tile count the fraction of pixels whose 3x3
  box-blurred absolute difference exceeds z times the tile's own spread (with a floor of 6.0).
  The result is the largest tile fraction, in [0, 1].

The thresholds are development placeholders, not validated values. Nothing here decides what
an animal is: it only decides whether a frame looks the same as one the detector already saw.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from PIL import Image

if TYPE_CHECKING:
    import numpy as np

GATE_VERSION = "burst_gate_v1"
SIZE = (320, 240)          # (width, height) after resize
CROP_ROWS = 16             # dropped top and bottom (camera info bars)
GRID = (6, 8)              # tile rows, tile cols
STD_FLOOR = 6.0            # lower bound on a tile's spread, so flat tiles are not noise-driven

Fingerprint = Any  # numpy.ndarray; numpy is imported lazily (see numpy_available)


def numpy_available() -> bool:
    """The gate needs numpy. It ships with the 'stock' extra, not the base install, so that a
    plain install on Python 3.13+ needs no compiler (numpy 1.26 has no wheels there)."""
    try:
        import numpy  # noqa: F401
    except ImportError:
        return False
    return True


def rule_string(z: float, max_change: float, window_seconds: float) -> str:
    """The rule recorded in frame_reuse.rule and in the run's params."""
    return f"{GATE_VERSION};z={z};max={max_change};win={window_seconds}"


def load_fingerprint(path: str) -> Fingerprint | None:
    """Greyscale, small, cropped, gamma-lifted image; None when it cannot be read.

    An unreadable image is never reused (the caller treats None as changed), so a corrupt
    follow-up frame still goes to the detector and gets its own per-file error."""
    import numpy as np

    try:
        with Image.open(path) as im:
            im.draft("L", (640, 480))
            grey = im.convert("L").resize(SIZE, Image.Resampling.BILINEAR)
            a = np.asarray(grey, dtype=np.float32)
    except Exception:  # noqa: BLE001 - any decode failure means "do not reuse"
        return None
    if a.shape != (SIZE[1], SIZE[0]):
        return None
    a = a[CROP_ROWS:SIZE[1] - CROP_ROWS]
    return np.sqrt(a) * 16.0


def _box3(x: np.ndarray) -> np.ndarray:
    """3x3 box blur, valid region only (output is 2 smaller in each dimension)."""
    import numpy as np

    h, w = x.shape
    out = np.zeros((h - 2, w - 2), dtype=np.float32)
    for dy in range(3):
        for dx in range(3):
            out += x[dy:dy + h - 2, dx:dx + w - 2]
    return out / 9.0


def _bounds(n: int, parts: int) -> list[int]:
    """Tile edges like numpy.array_split: the first n % parts tiles get one extra row."""
    base, extra = divmod(n, parts)
    edges = [0]
    for i in range(parts):
        edges.append(edges[-1] + base + (1 if i < extra else 0))
    return edges


def change(a: Fingerprint, b: Fingerprint, z: float) -> float:
    """Largest per-tile fraction of changed pixels between two fingerprints, in [0, 1]."""
    import numpy as np

    if a.shape != b.shape:
        return 1.0
    a = a - float(a.mean())
    b = b - float(b.mean())
    rows = _bounds(a.shape[0], GRID[0])
    cols = _bounds(a.shape[1], GRID[1])
    worst = 0.0
    for r0, r1 in zip(rows, rows[1:], strict=False):
        for c0, c1 in zip(cols, cols[1:], strict=False):
            ta, tb = a[r0:r1, c0:c1], b[r0:r1, c0:c1]
            s = max(float(ta.std()), float(tb.std()), STD_FLOOR)
            d = _box3(np.abs(ta - tb))
            frac = float(np.mean(d / s > z))
            worst = max(worst, frac)
    return worst


@dataclass(frozen=True)
class GateFrame:
    """One frame as burst planning sees it."""
    frame_id: int
    media_id: int
    frame_index: int | None          # None for a still
    camera_id: int | None            # stills: the one camera of its captures, else None
    time_utc: str | None             # stills: corrected else raw capture time


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts).astimezone(UTC)


def group_bursts(frames: Sequence[GateFrame], window_seconds: float) -> list[list[int]]:
    """Ordered bursts of frame ids.

    - Video: the frames of one media, ordered by frame_index, form one burst.
    - Stills: per camera, ordered by time; a still joins the previous still's burst when it is
      within window_seconds of it. A still with no camera or no time is a burst of its own
      (as in events/grouping.py, nothing is merged across media without a camera).
    """
    bursts: list[list[int]] = []
    videos: dict[int, list[GateFrame]] = {}
    cams: dict[int, list[GateFrame]] = {}
    for f in frames:
        if f.frame_index is not None:
            videos.setdefault(f.media_id, []).append(f)
        elif f.camera_id is None or f.time_utc is None:
            bursts.append([f.frame_id])
        else:
            cams.setdefault(f.camera_id, []).append(f)
    for items in videos.values():
        items.sort(key=lambda f: (f.frame_index or 0, f.frame_id))
        bursts.append([f.frame_id for f in items])
    for items in cams.values():
        items.sort(key=lambda f: (_parse(f.time_utc or ""), f.frame_id))
        current: list[int] = []
        prev: datetime | None = None
        for f in items:
            t = _parse(f.time_utc or "")
            if prev is not None and (t - prev).total_seconds() <= window_seconds:
                current.append(f.frame_id)
            else:
                if current:
                    bursts.append(current)
                current = [f.frame_id]
            prev = t
        if current:
            bursts.append(current)
    bursts.sort(key=lambda b: b[0])
    return bursts


@dataclass(frozen=True)
class Reuse:
    frame_id: int
    source_frame_id: int
    change_score: float


def plan_burst(burst: Sequence[int], fingerprint: Callable[[int], Fingerprint | None], *,
               z: float, max_change: float,
               fixed: dict[int, str] | None = None) -> tuple[list[int], list[Reuse]]:
    """Which frames of one burst go to the detector and which reuse an earlier frame.

    The first frame is detected. Each next frame is compared with the reference (the last
    frame sent to the detector): unchanged (change <= max_change) means reuse the reference,
    otherwise it is detected and becomes the reference. Unreadable frames are detected.

    fixed marks frames already handled in this model run (on resume): "ref" frames were sent
    to the detector and become the reference without a comparison; "skip" frames (already
    reused) are passed over. Only one reference fingerprint is held at a time."""
    fixed = fixed or {}
    detect: list[int] = []
    reuse: list[Reuse] = []
    ref_id: int | None = None
    ref_fp: Fingerprint | None = None
    ref_loaded = False
    for fid in burst:
        state = fixed.get(fid)
        if state == "skip":
            continue
        if state == "ref" or ref_id is None:
            if state != "ref":
                detect.append(fid)
            ref_id, ref_fp, ref_loaded = fid, None, False
            continue
        fp = fingerprint(fid)
        if not ref_loaded:
            ref_fp, ref_loaded = fingerprint(ref_id), True
        score = 1.0 if fp is None or ref_fp is None else change(fp, ref_fp, z)
        if fp is not None and ref_fp is not None and score <= max_change:
            reuse.append(Reuse(fid, ref_id, round(score, 6)))
        else:
            detect.append(fid)
            ref_id, ref_fp, ref_loaded = fid, fp, True
    return detect, reuse
