"""`vanam verify` (section 11.2) and verified second copies (section 10 step 1.8)."""

from __future__ import annotations

import os
import stat

from conftest import sha256

from vanam.backup import backup_media, backup_project, second_copy_status
from vanam.ingest import copy as copy_mod
from vanam.ingest.run import ingest
from vanam.verify import verify


def stored(project, n=0):
    rel = project.conn.execute("SELECT stored_relpath FROM media ORDER BY id LIMIT 1 OFFSET ?",
                               (n,)).fetchone()[0]
    return project.root / rel


def test_verify_is_clean_after_ingest(project, card):
    ingest(project, card.root)
    report = verify(project)
    assert report.ok
    assert report.checked == len(card.media_files) - 1


def test_verify_reports_changed_and_missing_originals_without_repairing(project, card):
    ingest(project, card.root)
    changed, missing = stored(project, 0), stored(project, 1)
    os.chmod(changed, stat.S_IWRITE | stat.S_IREAD)
    changed.write_bytes(b"bit rot")
    os.chmod(missing, stat.S_IWRITE | stat.S_IREAD)
    missing.unlink()
    report = verify(project)
    assert not report.ok
    assert report.changed == [changed.relative_to(project.root).as_posix()]
    assert report.missing == [missing.relative_to(project.root).as_posix()]
    assert changed.read_bytes() == b"bit rot"            # reported, never auto-repaired


def test_verify_reports_orphans_and_temp_files(project, card):
    ingest(project, card.root)
    (project.originals / "zz").mkdir()
    (project.originals / "zz" / "unknown.jpg").write_bytes(b"x")
    (project.originals / "zz" / f".{'z' * 64}.jpg.1.tmp").write_bytes(b"x")
    report = verify(project)
    assert not report.ok
    assert report.orphans == ["originals/zz/unknown.jpg"]
    assert report.temps == [f"originals/zz/.{'z' * 64}.jpg.1.tmp"]


def test_verify_can_be_limited_to_recent_batches(project, card, make_card):
    first = ingest(project, card.root)
    card_b = make_card("card_b", seed=2, n_images=3)
    second = ingest(project, card_b.root)
    report = verify(project, batch_ids=[second.batch_id])
    assert report.ok and report.checked == len(card_b.media_files) - 1   # unique content only
    assert first.batch_id != second.batch_id


def test_without_backup_status_says_no_verified_second_copy(project, card):
    result = ingest(project, card.root)
    status = second_copy_status(project.conn, result.batch_id)
    assert status.verified == 0 and status.total == len(card.media_files) - 1
    assert not status.complete


def test_backup_writes_hash_verified_read_only_copies_and_records_each(
        project, card, tmp_path):
    result = ingest(project, card.root)
    target = tmp_path / "second_disk"
    report = backup_media(project, target, batch_id=result.batch_id)
    assert report.failed == [] and report.verified == len(card.media_files) - 1
    for (rel, sha) in project.conn.execute("SELECT stored_relpath, sha256 FROM media"):
        copy = target / rel
        assert sha256(copy) == sha
        assert not os.stat(copy).st_mode & stat.S_IWRITE
    assert second_copy_status(project.conn, result.batch_id).complete
    rows = project.conn.execute("SELECT count(*) FROM backup_copy WHERE state='verified'")
    assert rows.fetchone()[0] == report.verified


def test_backup_is_incremental(project, card, tmp_path):
    result = ingest(project, card.root)
    target = tmp_path / "second_disk"
    backup_media(project, target, batch_id=result.batch_id)
    again = backup_media(project, target, batch_id=result.batch_id)
    assert again.verified == 0 and again.already_verified == len(card.media_files) - 1


def test_backup_copy_mismatch_is_recorded_as_failed_and_not_counted(
        project, card, tmp_path, monkeypatch):
    result = ingest(project, card.root)
    real = copy_mod.copy_to_temp

    def corrupting(src, tmp):
        real(src, tmp)
        tmp.write_bytes(b"corrupted on the way")
    monkeypatch.setattr(copy_mod, "copy_to_temp", corrupting)
    report = backup_media(project, tmp_path / "second_disk", batch_id=result.batch_id)
    assert report.verified == 0 and len(report.failed) == len(card.media_files) - 1
    assert not second_copy_status(project.conn, result.batch_id).complete
    leftovers = [p for p in (tmp_path / "second_disk").rglob("*") if p.is_file()]
    assert leftovers == []


def test_existing_wrong_file_at_target_is_never_overwritten(project, card, tmp_path):
    result = ingest(project, card.root)
    target = tmp_path / "second_disk"
    rel = stored(project, 0).relative_to(project.root)
    (target / rel).parent.mkdir(parents=True)
    (target / rel).write_bytes(b"someone else's file")
    report = backup_media(project, target, batch_id=result.batch_id)
    assert len(report.failed) == 1
    assert (target / rel).read_bytes() == b"someone else's file"


def test_backup_project_also_snapshots_the_database(project, card, tmp_path):
    ingest(project, card.root)
    report = backup_project(project, tmp_path / "second_disk")
    assert report.db_snapshot is not None and report.db_snapshot.is_file()
    import sqlite3
    snap = sqlite3.connect(report.db_snapshot)
    assert snap.execute("SELECT count(*) FROM media").fetchone()[0] == len(card.media_files) - 1
    snap.close()
