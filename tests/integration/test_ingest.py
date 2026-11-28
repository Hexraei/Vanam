"""Gate G1: safe ingest (docs/CONTEXT.md section 10 step 1)."""

from __future__ import annotations

import os
import stat

import pytest
from conftest import sha256, snapshot

from vanam.cameras import add_camera
from vanam.ingest.run import IngestError, ingest


def rows(project, sql, *args):
    return project.conn.execute(sql, args).fetchall()


def scalar(project, sql, *args):
    return project.conn.execute(sql, args).fetchone()[0]


def test_ingest_copies_every_media_file_verified_and_content_named(project, card):
    result = ingest(project, card.root, label="card A")
    assert result.status == "complete"
    assert result.counts["copied_verified"] == len(card.media_files) - 1   # one duplicate
    assert result.counts["duplicate"] == 1
    assert result.counts["skipped_type"] == len(card.unsupported)
    for m in rows(project, "SELECT sha256, stored_relpath FROM media"):
        stored = project.root / m["stored_relpath"]
        assert stored.parent.name == m["sha256"][:2]
        assert stored.stem == m["sha256"]
        assert sha256(stored) == m["sha256"]


def test_ledger_records_every_directory_entry_with_stat(project, card):
    result = ingest(project, card.root)
    n = scalar(project, "SELECT count(*) FROM ingest_file WHERE batch_id=?", result.batch_id)
    assert n == len(card.media_files) + len(card.unsupported)
    assert scalar(project, "SELECT count(*) FROM ingest_file WHERE src_size IS NULL "
                           "OR src_mtime_ns IS NULL") == 0
    thm = rows(project, "SELECT state, src_sha256 FROM ingest_file WHERE source_relpath LIKE ?",
               "%IMG_0001.THM")[0]
    assert thm["state"] == "skipped_type"


def test_original_name_kept_as_capture_metadata(project, card):
    ingest(project, card.root)
    names = {r[0] for r in rows(project, "SELECT original_relpath FROM capture")}
    assert "DCIM/100MEDIA/IMG_0001.JPG" in names
    assert "DCIM/101MEDIA/COPY_OF_IMG_0001.JPG" in names
    cap = rows(project, "SELECT * FROM capture WHERE original_relpath=?",
               "DCIM/100MEDIA/IMG_0005.JPG")[0]
    assert cap["original_filename"] == "IMG_0005.JPG"
    assert cap["timestamp_quality"] == "unknown"          # filled in M2, never guessed here


def test_originals_are_read_only(project, card):
    ingest(project, card.root)
    for (rel,) in rows(project, "SELECT stored_relpath FROM media"):
        mode = os.stat(project.root / rel).st_mode
        assert not mode & stat.S_IWRITE


def test_source_card_is_never_modified(project, card):
    before = snapshot(card.root)
    ingest(project, card.root)
    assert snapshot(card.root) == before


def test_corrupt_and_truncated_files_are_preserved_byte_for_byte(project, card):
    ingest(project, card.root)
    for src in (card.corrupt, card.truncated):
        rel = rows(project, "SELECT m.stored_relpath FROM media m JOIN capture c "
                            "ON c.media_id=m.id WHERE c.original_filename=?", src.name)[0][0]
        assert (project.root / rel).read_bytes() == src.read_bytes()


def test_same_content_under_two_names_is_one_media_two_captures(project, card):
    ingest(project, card.root)
    a, b = card.same_content
    caps = rows(project, "SELECT c.original_filename, c.media_id, c.was_duplicate_content "
                         "FROM capture c WHERE c.original_filename IN (?, ?) "
                         "AND c.original_relpath NOT LIKE '%101MEDIA/IMG_0002%' "
                         "ORDER BY c.id", a.name, b.name)
    assert len(caps) == 2
    assert caps[0]["media_id"] == caps[1]["media_id"]
    assert [c["was_duplicate_content"] for c in caps] == [0, 1]


def test_same_filename_different_content_keeps_both(project, card):
    ingest(project, card.root)
    a, b = card.same_name
    shas = {r[0] for r in rows(project, "SELECT m.sha256 FROM media m JOIN capture c "
                                        "ON c.media_id=m.id WHERE c.original_filename=?", a.name)}
    assert shas == {sha256(a), sha256(b)}


def test_ingesting_the_same_card_twice_adds_no_media_and_no_captures(project, card):
    first = ingest(project, card.root)
    media_before = scalar(project, "SELECT count(*) FROM media")
    captures_before = scalar(project, "SELECT count(*) FROM capture")
    second = ingest(project, card.root)
    assert second.batch_id != first.batch_id
    assert second.status == "complete"
    assert second.new_media == 0 and second.new_captures == 0
    assert second.counts["duplicate"] == len(card.media_files)
    assert scalar(project, "SELECT count(*) FROM media") == media_before
    assert scalar(project, "SELECT count(*) FROM capture") == captures_before


def test_identical_bytes_on_two_cameras_are_two_captures_one_media_and_flagged(
        project, card, tmp_path):
    add_camera(project, "CAM-A")
    add_camera(project, "CAM-B")
    ingest(project, card.root, camera="CAM-A")
    other = tmp_path / "card_b"
    (other / "DCIM").mkdir(parents=True)
    (other / "DCIM" / "X.JPG").write_bytes(card.images[3].read_bytes())
    result = ingest(project, other, camera="CAM-B")
    assert result.new_media == 0 and result.new_captures == 1
    caps = rows(project, "SELECT c.media_id, cam.code FROM capture c JOIN camera cam "
                         "ON cam.id=c.camera_id JOIN media m ON m.id=c.media_id "
                         "WHERE m.sha256=? ORDER BY c.id", sha256(card.images[3]))
    assert [c["code"] for c in caps] == ["CAM-A", "CAM-B"]
    assert len({c["media_id"] for c in caps}) == 1
    assert len(result.cross_camera) == 1
    assert scalar(project, "SELECT count(*) FROM audit_log "
                           "WHERE action='flag_cross_camera_duplicate'") == 1


def test_unknown_camera_code_is_refused_before_anything_is_written(project, card):
    with pytest.raises(IngestError, match="camera"):
        ingest(project, card.root, camera="NOPE")
    assert scalar(project, "SELECT count(*) FROM import_batch") == 0


def test_source_inside_project_is_refused(project):
    with pytest.raises(IngestError, match="inside the project"):
        ingest(project, project.root / "originals")


def test_batch_and_job_are_recorded_and_audited(project, card):
    result = ingest(project, card.root, label="card A", actor="tester")
    batch = rows(project, "SELECT * FROM import_batch WHERE id=?", result.batch_id)[0]
    assert batch["status"] == "complete" and batch["finished_at"]
    assert batch["source_label"] == "card A"
    job = rows(project, "SELECT * FROM job WHERE kind='ingest'")[0]
    assert job["state"] == "done"
    actions = [r[0] for r in rows(project, "SELECT action FROM audit_log WHERE entity="
                                           "'import_batch' AND entity_id=? ORDER BY id",
                                  result.batch_id)]
    assert actions[0] == "batch_started" and actions[-1] == "batch_finished"
