"""Gate G2 at ingest: capture times stored with quality, raw preserved; camera assignment."""

from __future__ import annotations

import os

import pytest

from vanam.cameras import CameraError, add_camera, assign_batch_camera
from vanam.db.repo import current_version
from vanam.ingest.run import ingest
from vanam.timestamps import fill_missing_times, time_quality_summary

MTIME = 1_772_368_200   # 2026-03-01T12:30:00Z


def cap(project, relpath):
    return project.conn.execute("SELECT * FROM capture WHERE original_relpath=?",
                                (relpath,)).fetchone()


def test_migration_002_adds_time_note(project):
    assert current_version(project.conn) >= 2
    cols = {r[1] for r in project.conn.execute("PRAGMA table_info(capture)")}
    assert "time_note" in cols


def test_exif_time_is_stored_raw_and_as_utc(project, card):
    ingest(project, card.root)
    c = cap(project, "DCIM/100MEDIA/IMG_0001.JPG")
    assert c["captured_raw"] == "2026:03:01 18:00:00"
    assert c["captured_source"] == "exif" and c["timestamp_quality"] == "exif"
    assert c["captured_utc"] == "2026-03-01T12:30:00+00:00"
    assert c["captured_corrected_utc"] is None and c["clock_offset_id"] is None


def test_missing_exif_uses_card_mtime_labelled_fs_fallback(project, card):
    os.utime(card.images[7], (MTIME, MTIME))             # IMG_0008 has no EXIF time
    ingest(project, card.root)
    c = cap(project, "DCIM/100MEDIA/IMG_0008.JPG")
    assert c["timestamp_quality"] == "fs_fallback" and c["captured_source"] == "filesystem"
    assert c["captured_utc"] == "2026-03-01T12:30:00+00:00"
    assert "no EXIF" in c["time_note"]


def test_odd_exif_is_noted_and_not_used(project, card):
    ingest(project, card.root)
    c = cap(project, "DCIM/100MEDIA/IMG_0009.JPG")
    assert c["timestamp_quality"] == "fs_fallback"
    assert "0000:00:00 00:00:00" in c["time_note"]


def test_corrupt_file_and_placeholder_videos_fall_back(project, card):
    ingest(project, card.root)
    assert cap(project, "DCIM/101MEDIA/IMG_9001.JPG")["timestamp_quality"] == "fs_fallback"
    assert cap(project, "DCIM/101MEDIA/VID_0001.MP4")["timestamp_quality"] == "fs_fallback"


def test_summary_counts_capture_time_quality(project, card):
    result = ingest(project, card.root)
    summary = time_quality_summary(project.conn, result.batch_id)
    assert sum(summary.values()) == len(card.media_files)
    assert summary["exif"] > 0 and summary["fs_fallback"] > 0


def test_backfill_fills_captures_never_read_and_leaves_others(project, card):
    ingest(project, card.root)
    project.conn.execute(
        "UPDATE capture SET captured_source='none', timestamp_quality='unknown', "
        "captured_raw=NULL, captured_utc=NULL, time_note=NULL "
        "WHERE original_relpath LIKE 'DCIM/100MEDIA/%'")
    untouched = cap(project, "DCIM/101MEDIA/IMG_9002.JPG")
    filled = fill_missing_times(project, actor="tester")
    assert filled == 30
    assert cap(project, "DCIM/100MEDIA/IMG_0001.JPG")["captured_utc"] == \
        "2026-03-01T12:30:00+00:00"
    assert dict(cap(project, "DCIM/101MEDIA/IMG_9002.JPG")) == dict(untouched)
    assert fill_missing_times(project, actor="tester") == 0
    n = project.conn.execute("SELECT count(*) FROM audit_log WHERE action='times_filled'")
    assert n.fetchone()[0] == 1


def test_assign_camera_to_batch_imported_without_one(project, card):
    result = ingest(project, card.root)
    add_camera(project, "CAM-01")
    n = assign_batch_camera(project, result.batch_id, "CAM-01", actor="tester")
    assert n == len(card.media_files)
    cams = {r[0] for r in project.conn.execute("SELECT camera_id FROM capture")}
    assert len(cams) == 1 and None not in cams
    assert project.conn.execute("SELECT camera_id FROM import_batch").fetchone()[0] in cams
    assert project.conn.execute("SELECT count(*) FROM audit_log WHERE "
                                "action='batch_camera_assigned'").fetchone()[0] == 1


def test_assign_camera_never_silently_reassigns(project, card):
    add_camera(project, "CAM-01")
    add_camera(project, "CAM-02")
    result = ingest(project, card.root, camera="CAM-01")
    with pytest.raises(CameraError, match="already"):
        assign_batch_camera(project, result.batch_id, "CAM-02", actor="tester")


def test_assign_camera_flags_cross_camera_duplicates(project, card, tmp_path):
    add_camera(project, "CAM-A")
    add_camera(project, "CAM-B")
    ingest(project, card.root, camera="CAM-A")
    other = tmp_path / "card_b"
    (other / "DCIM").mkdir(parents=True)
    (other / "DCIM" / "X.JPG").write_bytes(card.images[3].read_bytes())
    second = ingest(project, other)
    assign_batch_camera(project, second.batch_id, "CAM-B", actor="tester")
    assert project.conn.execute("SELECT count(*) FROM audit_log WHERE "
                                "action='flag_cross_camera_duplicate'").fetchone()[0] == 1
