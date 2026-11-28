"""Gate G2: timestamp parsing, timezone handling and fallback rules (section 10 step 2)."""

from __future__ import annotations

import json
from datetime import datetime

import pytest
from fixtures.make_fixtures import jpeg_bytes

from vanam.ingest.exif import parse_ffprobe_creation_time, read_exif_datetime_original
from vanam.timestamps import (
    CaptureTime,
    local_to_utc_iso,
    parse_camera_datetime,
    resolve_capture_time,
)

TZ = "Asia/Kolkata"


@pytest.mark.parametrize("raw,expected", [
    ("2026:03:01 18:00:00", datetime(2026, 3, 1, 18, 0, 0)),
    ("2026:03:01 18:00:00.123", datetime(2026, 3, 1, 18, 0, 0)),
    ("2026-03-01 18:00:00", datetime(2026, 3, 1, 18, 0, 0)),
    ("2026:03:01 18:00:00\x00", datetime(2026, 3, 1, 18, 0, 0)),
    (" 2026:03:01 18:00:00 ", datetime(2026, 3, 1, 18, 0, 0)),
])
def test_parse_camera_datetime_accepts_common_camera_formats(raw, expected):
    assert parse_camera_datetime(raw) == expected


@pytest.mark.parametrize("raw", [
    "0000:00:00 00:00:00", "", "    :  :     :  :  ", "garbage", "2026:13:01 18:00:00",
    "2026:02:30 18:00:00",
])
def test_parse_camera_datetime_rejects_odd_values(raw):
    assert parse_camera_datetime(raw) is None


def test_local_time_is_interpreted_in_project_zone_and_stored_as_utc():
    assert local_to_utc_iso(datetime(2026, 3, 1, 18, 0, 0), TZ) == "2026-03-01T12:30:00+00:00"


def test_daylight_saving_zone_uses_the_offset_valid_on_that_date():
    assert local_to_utc_iso(datetime(2026, 7, 1, 12, 0), "Europe/London") == \
        "2026-07-01T11:00:00+00:00"
    assert local_to_utc_iso(datetime(2026, 1, 1, 12, 0), "Europe/London") == \
        "2026-01-01T12:00:00+00:00"


def test_read_exif_datetime_original(tmp_path):
    p = tmp_path / "a.jpg"
    p.write_bytes(jpeg_bytes(1, when=datetime(2026, 3, 1, 18, 0, 0)))
    assert read_exif_datetime_original(p) == "2026:03:01 18:00:00"


def test_read_exif_returns_none_without_exif(tmp_path):
    p = tmp_path / "a.jpg"
    p.write_bytes(jpeg_bytes(1))
    assert read_exif_datetime_original(p) is None


def test_read_exif_raises_oserror_on_non_image(tmp_path):
    p = tmp_path / "a.jpg"
    p.write_bytes(b"not an image")
    with pytest.raises(OSError):
        read_exif_datetime_original(p)


def test_ffprobe_creation_time_is_extracted_from_json():
    out = json.dumps({"format": {"tags": {"creation_time": "2026-03-01T18:00:00.000000Z"}}})
    assert parse_ffprobe_creation_time(out) == "2026-03-01T18:00:00.000000Z"
    assert parse_ffprobe_creation_time(json.dumps({"format": {}})) is None
    assert parse_ffprobe_creation_time("not json") is None


MTIME_NS = 1_772_368_200_000_000_000      # 2026-03-01T12:30:00Z


def test_exif_time_is_used_and_raw_string_kept(tmp_path):
    p = tmp_path / "a.jpg"
    p.write_bytes(jpeg_bytes(1, when=datetime(2026, 3, 1, 18, 0, 0)))
    t = resolve_capture_time(p, "image", MTIME_NS, tz=TZ)
    assert t == CaptureTime(raw="2026:03:01 18:00:00", source="exif", quality="exif",
                            utc="2026-03-01T12:30:00+00:00", note=None)


def test_missing_exif_falls_back_to_source_mtime_and_says_so(tmp_path):
    p = tmp_path / "a.jpg"
    p.write_bytes(jpeg_bytes(1))
    t = resolve_capture_time(p, "image", MTIME_NS, tz=TZ)
    assert t.quality == "fs_fallback" and t.source == "filesystem"
    assert t.utc == "2026-03-01T12:30:00+00:00"
    assert "no EXIF DateTimeOriginal" in t.note


def test_odd_exif_value_is_recorded_in_the_note_not_used(tmp_path):
    p = tmp_path / "a.jpg"
    p.write_bytes(jpeg_bytes(1, odd_exif="0000:00:00 00:00:00"))
    t = resolve_capture_time(p, "image", MTIME_NS, tz=TZ)
    assert t.quality == "fs_fallback"
    assert "0000:00:00 00:00:00" in t.note


def test_unreadable_image_falls_back_with_note(tmp_path):
    p = tmp_path / "a.jpg"
    p.write_bytes(b"not an image")
    t = resolve_capture_time(p, "image", MTIME_NS, tz=TZ)
    assert t.quality == "fs_fallback" and "unreadable" in t.note


def test_no_exif_and_no_mtime_is_unknown(tmp_path):
    p = tmp_path / "a.jpg"
    p.write_bytes(jpeg_bytes(1))
    t = resolve_capture_time(p, "image", None, tz=TZ)
    assert t.quality == "unknown" and t.source == "none" and t.utc is None
    assert t.note


def test_video_container_time_utc_and_local_interpretation(tmp_path, monkeypatch):
    from vanam import timestamps
    monkeypatch.setattr(timestamps, "read_video_creation_time",
                        lambda p: "2026-03-01T18:00:00.000000Z")
    p = tmp_path / "v.mp4"
    p.write_bytes(b"x")
    utc = resolve_capture_time(p, "video", MTIME_NS, tz=TZ, video_container_time="utc")
    assert utc.quality == "container" and utc.utc == "2026-03-01T18:00:00+00:00"
    assert utc.raw == "2026-03-01T18:00:00.000000Z"
    local = resolve_capture_time(p, "video", MTIME_NS, tz=TZ, video_container_time="local")
    assert local.utc == "2026-03-01T12:30:00+00:00"


def test_video_without_container_time_falls_back(tmp_path, monkeypatch):
    from vanam import timestamps
    monkeypatch.setattr(timestamps, "read_video_creation_time", lambda p: None)
    p = tmp_path / "v.mp4"
    p.write_bytes(b"x")
    t = resolve_capture_time(p, "video", MTIME_NS, tz=TZ)
    assert t.quality == "fs_fallback" and "container" in t.note


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg not installed")
def test_real_mp4_container_time_via_ffprobe(tmp_path):
    import subprocess
    out = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "quiet", "-f", "lavfi", "-i",
                    "color=c=black:s=64x48:d=1", "-metadata",
                    "creation_time=2026-03-01T18:00:00Z", "-y", str(out)], check=True)
    t = resolve_capture_time(out, "video", MTIME_NS, tz=TZ)
    assert t.quality == "container" and t.source == "container"
    assert t.utc == "2026-03-01T18:00:00+00:00"
    assert t.raw.startswith("2026-03-01T18:00:00")
