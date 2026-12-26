"""Shape of the synthetic SD-card generator (scripts/make_synthetic_card.py). Deterministic parts
only; nothing here proves anything about real cards."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "make_synthetic_card.py"
spec = importlib.util.spec_from_file_location("make_synthetic_card", SCRIPT)
assert spec is not None and spec.loader is not None
msc = importlib.util.module_from_spec(spec)
sys.modules["make_synthetic_card"] = msc
spec.loader.exec_module(msc)

needs_ffmpeg = pytest.mark.skipif(msc.find_tool("ffmpeg") is None, reason="ffmpeg is not installed")


def tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(root).as_posix().encode("utf-8", "surrogatepass"))
            h.update(p.read_bytes())
    return h.hexdigest()


def test_card_a_shape_and_exif_cases(tmp_path):
    info = msc.build_card(tmp_path / "a", seed=1, bulk=3, videos=False)
    root = tmp_path / "a" / "DCIM"
    assert {p.name for p in root.iterdir()} == {"100RECNX", "101RECNX", "102RECNX", "103RECNX"}
    assert len(list((root / "100RECNX").glob("RCNX*.JPG"))) == 18       # 6 events x 3 shots
    assert len(list((root / "102RECNX").glob("RCNX10*.JPG"))) == 3      # the bulk photos
    assert (tmp_path / "a" / "Thumbs.db").is_file()
    assert (root / "101RECNX" / "RCNX0200.THM").is_file()
    assert (tmp_path / "a" / "MISC" / "SETUP.DAT").is_file()
    assert list((root / "103RECNX").iterdir()) == []                     # empty: callers lock it
    assert info["skipped"] == []
    odd = (root / "101RECNX" / "RCNX0103.JPG").read_bytes()
    assert b"0001:01:01" in odd                                         # year 0001 in the EXIF
    assert b"2001:05:05" in (root / "101RECNX" / "RCNX0102.JPG").read_bytes()
    assert b"Exif" not in (root / "101RECNX" / "RCNX0101.JPG").read_bytes()


def test_same_seed_gives_same_bytes_other_seed_differs(tmp_path):
    msc.build_card(tmp_path / "x", seed=4, bulk=2, videos=False)
    msc.build_card(tmp_path / "y", seed=4, bulk=2, videos=False)
    msc.build_card(tmp_path / "z", seed=5, bulk=2, videos=False)
    assert tree_hash(tmp_path / "x") == tree_hash(tmp_path / "y")
    assert tree_hash(tmp_path / "x") != tree_hash(tmp_path / "z")


def test_card_b_has_the_same_names_but_other_content(tmp_path):
    msc.build_card(tmp_path / "a", seed=2, bulk=2, variant="a", videos=False)
    msc.build_card(tmp_path / "b", seed=2, bulk=2, variant="b", videos=False)

    def files(card: Path) -> dict[str, bytes]:
        return {p.relative_to(card).as_posix(): p.read_bytes()
                for p in card.rglob("*.JPG") if p.stat().st_size}
    a, b = files(tmp_path / "a"), files(tmp_path / "b")
    assert set(a) == set(b)
    assert all(a[k] != b[k] for k in a if k.startswith("DCIM/100RECNX/"))


def test_clone_keeps_names_sizes_and_times_but_changes_bytes(tmp_path):
    msc.build_card(tmp_path / "a", seed=3, bulk=2, videos=False)
    msc.build_clone(tmp_path / "a", tmp_path / "c")
    changed = 0
    for p in (tmp_path / "a").rglob("*.JPG"):
        q = tmp_path / "c" / p.relative_to(tmp_path / "a")
        assert q.stat().st_size == p.stat().st_size
        assert q.stat().st_mtime_ns == p.stat().st_mtime_ns
        changed += q.read_bytes() != p.read_bytes()
    assert changed > 10


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junction and odd names")
def test_hazard_card_has_junction_odd_names_and_zero_byte(tmp_path):
    outside = tmp_path / "outside"
    info = msc.build_card(tmp_path / "h", seed=1, hazards=True, outside=outside, videos=False)
    try:
        assert "junction DCIM/LINKOUT" in info["made"]
        assert (tmp_path / "h" / "DCIM" / "LINKOUT" / "OUTSIDE_SECRET.JPG").is_file()
        d = tmp_path / "h" / "DCIM" / "102RECNX"
        assert (d / "RCNX0300.JPG").stat().st_size == 0
        assert any("\udc80" in n for n in os.listdir(d))
        assert (outside / "OUTSIDE_SECRET.JPG").is_file()
    finally:
        msc.remove_tree(tmp_path / "h")
    assert (outside / "OUTSIDE_SECRET.JPG").is_file()    # removing the card never follows the link


@needs_ffmpeg
def test_videos_carry_a_creation_time(tmp_path):
    import subprocess
    msc.ensure_tools_on_path()
    msc.build_card(tmp_path / "a", seed=1, bulk=0)
    clip = tmp_path / "a" / "DCIM" / "101RECNX" / "RCNX0200.MP4"
    out = subprocess.run([msc.find_tool("ffprobe") or "ffprobe", "-v", "error", "-show_entries",
                          "format_tags=creation_time", "-of", "default=nw=1", str(clip)],
                         capture_output=True, text=True, check=True).stdout
    assert "2026-03-01T" in out or "2026-03-02T" in out
