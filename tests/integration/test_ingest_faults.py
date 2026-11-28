"""Gate G1, failure paths: crashes, resume, corruption and changing sources."""

from __future__ import annotations

import pytest
from conftest import SimulatedCrash, sha256

from vanam.cameras import add_camera
from vanam.ingest import copy as copy_mod
from vanam.ingest import hash as hash_mod
from vanam.ingest import run as run_mod
from vanam.ingest.lock import ProjectLock
from vanam.ingest.run import IngestError, ingest


def scalar(project, sql, *args):
    return project.conn.execute(sql, args).fetchone()[0]


def tmp_files(project):
    return [p for p in project.originals.rglob("*") if p.name.endswith(".tmp")]


def crash_on_nth_copy(monkeypatch, n):
    real = copy_mod.copy_to_temp
    calls = {"n": 0}

    def fake(src, tmp):
        calls["n"] += 1
        if calls["n"] == n:
            tmp.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(src.read_bytes()[:10])          # partial temp left behind
            raise SimulatedCrash()
        real(src, tmp)
    monkeypatch.setattr(copy_mod, "copy_to_temp", fake)


def test_killed_mid_copy_leaves_running_batch_then_resume_completes_it(
        project, card, monkeypatch):
    crash_on_nth_copy(monkeypatch, 5)
    with pytest.raises(SimulatedCrash):
        ingest(project, card.root)
    batch_id = scalar(project, "SELECT id FROM import_batch")
    assert scalar(project, "SELECT status FROM import_batch") == "running"
    assert len(tmp_files(project)) == 1
    monkeypatch.undo()

    result = ingest(project, card.root)
    assert result.resumed and result.batch_id == batch_id
    assert result.status == "complete"
    assert result.recovery.interrupted_batches == [batch_id]
    assert len(result.recovery.temps_deleted) == 1
    assert tmp_files(project) == []
    assert scalar(project, "SELECT count(*) FROM import_batch") == 1
    assert scalar(project, "SELECT count(*) FROM capture") == len(card.media_files)
    assert scalar(project, "SELECT count(*) FROM media") == len(card.media_files) - 1
    assert scalar(project, "SELECT state FROM job ORDER BY id LIMIT 1") == "failed"


def test_crash_after_rename_before_db_write_is_adopted_on_resume(project, card, monkeypatch):
    real = run_mod._record_new_media
    calls = {"n": 0}

    def fake(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 3:
            raise SimulatedCrash()
        return real(*args, **kwargs)
    monkeypatch.setattr(run_mod, "_record_new_media", fake)
    with pytest.raises(SimulatedCrash):
        ingest(project, card.root)
    on_disk = {p.relative_to(project.root).as_posix() for p in project.originals.rglob("*")
               if p.is_file()}
    in_db = {r[0] for r in project.conn.execute("SELECT stored_relpath FROM media")}
    orphans = on_disk - in_db
    assert len(orphans) == 1
    monkeypatch.undo()

    result = ingest(project, card.root)
    assert result.status == "complete"
    assert result.recovery.orphans_verified == sorted(orphans)
    in_db = {r[0] for r in project.conn.execute("SELECT stored_relpath FROM media")}
    assert orphans <= in_db


def test_keyboard_interrupt_marks_batch_interrupted(project, card, monkeypatch):
    def fake(src, tmp):
        raise KeyboardInterrupt
    monkeypatch.setattr(copy_mod, "copy_to_temp", fake)
    with pytest.raises(KeyboardInterrupt):
        ingest(project, card.root)
    assert scalar(project, "SELECT status FROM import_batch") == "interrupted"
    assert scalar(project, "SELECT state FROM job") == "cancelled"


def test_hash_mismatch_on_copy_is_flagged_temp_removed_no_media(project, card, monkeypatch):
    target = card.images[2]
    real = copy_mod.copy_to_temp

    def corrupting(src, tmp):
        real(src, tmp)
        if src == target:
            data = bytearray(tmp.read_bytes())
            data[-5] ^= 0xFF
            tmp.write_bytes(bytes(data))
    monkeypatch.setattr(copy_mod, "copy_to_temp", corrupting)
    result = ingest(project, card.root)
    assert result.status == "partial"
    assert result.counts["hash_mismatch"] == 1
    assert scalar(project, "SELECT count(*) FROM media WHERE sha256=?", sha256(target)) == 0
    assert tmp_files(project) == []


def test_source_changing_once_during_copy_is_retried_and_succeeds(project, card, monkeypatch):
    target = card.images[4]
    real = copy_mod.copy_to_temp
    state = {"done": False}

    def changing(src, tmp):
        real(src, tmp)
        if src == target and not state["done"]:
            state["done"] = True
            target.write_bytes(target.read_bytes() + b"appended by camera")
    monkeypatch.setattr(copy_mod, "copy_to_temp", changing)
    result = ingest(project, card.root)
    assert result.status == "complete"
    assert scalar(project, "SELECT count(*) FROM media WHERE sha256=?", sha256(target)) == 1


def test_source_that_keeps_changing_is_flagged_source_changed(project, card, monkeypatch):
    target = card.images[4]
    real = copy_mod.copy_to_temp

    def always_changing(src, tmp):
        real(src, tmp)
        if src == target:
            target.write_bytes(target.read_bytes() + b"x")
    monkeypatch.setattr(copy_mod, "copy_to_temp", always_changing)
    result = ingest(project, card.root)
    assert result.status == "partial"
    assert result.counts["source_changed"] == 1
    assert tmp_files(project) == []


def test_unreadable_source_file_is_flagged_and_others_continue(project, card, monkeypatch):
    target = card.images[6]
    real = hash_mod.sha256_file

    def failing(path):
        if path == target:
            raise PermissionError("simulated unreadable sector")
        return real(path)
    monkeypatch.setattr(run_mod, "sha256_file", failing)
    result = ingest(project, card.root)
    assert result.status == "partial"
    assert result.counts["source_unreadable"] == 1
    assert result.counts["copied_verified"] == len(card.media_files) - 2
    row = project.conn.execute("SELECT error, src_sha256, media_id FROM ingest_file "
                               "WHERE source_relpath=?", ("DCIM/100MEDIA/IMG_0007.JPG",)).fetchone()
    assert "unreadable" in row["error"] and row["src_sha256"] is None and row["media_id"] is None


def test_partial_batch_is_resumed_and_completes_once_source_is_readable(
        project, card, monkeypatch):
    target = card.images[6]
    real = hash_mod.sha256_file
    monkeypatch.setattr(run_mod, "sha256_file",
                        lambda p: (_ for _ in ()).throw(OSError("bad")) if p == target
                        else real(p))
    first = ingest(project, card.root)
    assert first.status == "partial"
    monkeypatch.undo()
    second = ingest(project, card.root)
    assert second.resumed and second.batch_id == first.batch_id
    assert second.status == "complete" and second.new_media == 1


def test_stray_complete_temp_is_adopted_and_incomplete_temp_deleted(project, card, tmp_path):
    good = card.images[0]
    sha = sha256(good)
    folder = project.originals / sha[:2]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f".{sha}.jpg.999.tmp").write_bytes(good.read_bytes())
    bad_sha = sha256(card.images[1])
    (project.originals / bad_sha[:2]).mkdir(exist_ok=True)
    (project.originals / bad_sha[:2] / f".{bad_sha}.jpg.999.tmp").write_bytes(b"partial")
    result = ingest(project, card.root)
    assert len(result.recovery.temps_adopted) == 1
    assert len(result.recovery.temps_deleted) == 1
    assert tmp_files(project) == []
    assert result.status == "complete"
    assert scalar(project, "SELECT count(*) FROM media WHERE sha256=?", sha) == 1


def test_orphan_with_wrong_content_is_quarantined_not_deleted(project, card):
    fake_sha = "ab" + "0" * 62
    (project.originals / "ab").mkdir(exist_ok=True)
    orphan = project.originals / "ab" / f"{fake_sha}.jpg"
    orphan.write_bytes(b"bytes that do not hash to the name")
    result = ingest(project, card.root)
    assert result.recovery.quarantined == [f"originals/ab/{fake_sha}.jpg"]
    assert not orphan.exists()
    moved = list(project.quarantine.iterdir())
    assert len(moved) == 1 and moved[0].read_bytes() == b"bytes that do not hash to the name"
    assert scalar(project, "SELECT count(*) FROM audit_log WHERE action='file_quarantined'") == 1


def test_second_concurrent_ingest_is_refused(project, card, monkeypatch):
    monkeypatch.setattr("vanam.ingest.lock.DEFAULT_WAIT_SECONDS", 0.2)
    with ProjectLock(project.root / run_mod.LOCK_FILE), pytest.raises(IngestError,
                                                                      match="another"):
        ingest(project, card.root)
    assert scalar(project, "SELECT count(*) FROM import_batch") == 0


def test_resume_with_a_different_camera_is_refused(project, card, monkeypatch):
    add_camera(project, "CAM-A")
    add_camera(project, "CAM-B")
    crash_on_nth_copy(monkeypatch, 2)
    with pytest.raises(SimulatedCrash):
        ingest(project, card.root, camera="CAM-A")
    monkeypatch.undo()
    with pytest.raises(IngestError, match="different camera"):
        ingest(project, card.root, camera="CAM-B")
