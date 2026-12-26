"""A second copy is only what is on this target now (D-120)."""

from __future__ import annotations

import errno
import shutil

import pytest
from test_ingest_links import make_dir_link, remove_dir_link

from vanam.backup import BackupError, backup_media, backup_project, second_copy_status
from vanam.ingest import copy as copy_mod
from vanam.ingest.run import ingest
from vanam.web.api.notices import no_verified_copy_notice


def files(root):
    return [p for p in root.rglob("*") if p.is_file()]


@pytest.fixture
def batch(project, card):
    return ingest(project, card.root).batch_id


@pytest.mark.parametrize("where", ["project", "elsewhere"])
def test_link_below_the_target_is_never_followed(project, batch, tmp_path, where):
    second, outside = tmp_path / "second", tmp_path / "outside"
    second.mkdir()
    outside.mkdir()
    link = second / "originals"
    make_dir_link(link, project.originals if where == "project" else outside)
    try:
        report = backup_media(project, second, batch)
    finally:
        remove_dir_link(link)
    assert report.verified == 0 and report.already_verified == 0
    assert report.failed and report.failure_codes == {"target_link"}
    assert files(outside) == []
    assert second_copy_status(project.conn, batch).verified == 0


def test_link_deeper_in_the_target_is_refused_for_those_files(project, batch, tmp_path):
    second, outside = tmp_path / "second", tmp_path / "outside"
    outside.mkdir()
    rel = project.conn.execute("SELECT stored_relpath FROM media ORDER BY id").fetchone()[0]
    (second / "originals").mkdir(parents=True)
    link = (second / rel).parent
    make_dir_link(link, outside)
    try:
        report = backup_media(project, second, batch)
        assert files(outside) == []
    finally:
        remove_dir_link(link)
    assert report.failure_codes == {"target_link"} and report.verified > 0


@pytest.mark.parametrize("sub", ["", "backups/second"])
def test_target_inside_the_project_is_refused(project, batch, sub):
    with pytest.raises(BackupError) as ei:
        backup_media(project, project.root / sub, batch)
    assert ei.value.code == "target_overlaps"
    assert not (project.root / "backups" / "second").exists()


def test_target_that_resolves_into_the_project_is_refused(project, batch, tmp_path):
    link = tmp_path / "looks_outside"
    make_dir_link(link, project.root / "backups")
    try:
        with pytest.raises(BackupError):
            backup_media(project, link, batch)
        with pytest.raises(BackupError):
            backup_project(project, link)
    finally:
        remove_dir_link(link)
    assert files(project.root / "backups") == []


def test_emptied_target_is_copied_again(project, batch, tmp_path):
    second = tmp_path / "second"
    n = backup_media(project, second, batch).verified
    second.rename(tmp_path / "disk1")
    second.mkdir()                                   # another, empty disk at the same path
    report = backup_media(project, second, batch)
    assert report.already_verified == 0 and report.verified == n
    assert len(files(second)) == n


def test_emptied_target_that_cannot_be_written_is_not_verified(
        project, batch, tmp_path, monkeypatch):
    second = tmp_path / "second"
    backup_media(project, second, batch)
    assert second_copy_status(project.conn, batch).complete
    assert no_verified_copy_notice(project.conn) is None
    shutil.move(second, tmp_path / "disk1")
    second.mkdir()

    def full(src, tmp):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(copy_mod, "copy_to_temp", full)
    report = backup_media(project, second, batch)
    assert report.failure_codes == {"target_full"}
    status = second_copy_status(project.conn, batch)
    assert status.verified == 0 and not status.complete
    assert no_verified_copy_notice(project.conn).count == status.total


def test_shortened_copy_on_the_target_is_not_counted(project, batch, tmp_path):
    import os
    second = tmp_path / "second"
    backup_media(project, second, batch)
    victim = files(second)[0]
    os.chmod(victim, 0o600)
    victim.write_bytes(b"cut")
    report = backup_media(project, second, batch)
    assert report.failure_codes == {"different_file"}
    assert victim.read_bytes() == b"cut"             # never overwritten
    assert not second_copy_status(project.conn, batch).complete


def test_target_removed_mid_copy_is_not_recreated(project, batch, tmp_path, monkeypatch):
    second = tmp_path / "second"
    real, n = copy_mod.copy_to_temp, {"c": 0}

    def pull(src, tmp):
        real(src, tmp)
        n["c"] += 1

    monkeypatch.setattr(copy_mod, "copy_to_temp", pull)
    from vanam import backup as backup_mod
    real_one = backup_mod._copy_one

    def after_first(*a, **k):
        out = real_one(*a, **k)
        if n["c"] == 1 and second.exists():
            second.rename(tmp_path / "pulled")
        return out

    monkeypatch.setattr(backup_mod, "_copy_one", after_first)
    report = backup_media(project, second, batch)
    assert report.verified == 1 and report.failure_codes == {"target_gone"}
    assert not second.exists()


def test_database_snapshot_does_not_follow_a_link(project, batch, tmp_path):
    second, outside = tmp_path / "second", tmp_path / "outside"
    second.mkdir()
    outside.mkdir()
    make_dir_link(second / "db", outside)
    try:
        with pytest.raises(BackupError) as ei:
            backup_project(project, second)
    finally:
        remove_dir_link(second / "db")
    assert ei.value.code == "target_link" and files(outside) == []
