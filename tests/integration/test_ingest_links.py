"""Nothing outside the chosen folder is ever imported through a link (DECISIONS D-078)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import sha256
from fixtures.make_fixtures import jpeg_bytes

from vanam.ingest import copy as copy_mod
from vanam.ingest import run as run_mod
from vanam.ingest.run import ingest
from vanam.ingest.scan import scan

LINK = ("skipped_type", "link not followed")


def make_dir_link(link: Path, target: Path) -> None:
    """A junction on Windows (no privilege needed), a symlink elsewhere."""
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                       capture_output=True, check=True)
    else:
        link.symlink_to(target, target_is_directory=True)


def remove_dir_link(link: Path) -> None:
    if sys.platform == "win32":
        os.rmdir(link)
    else:
        link.unlink()


def put_jpeg(path: Path, seed: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(jpeg_bytes(seed))
    return path


def states(project, batch_id):
    return {r[0]: (r[1], r[2]) for r in project.conn.execute(
        "SELECT source_relpath, state, error FROM ingest_file WHERE batch_id=?", (batch_id,))}


def stored_hashes(project):
    return {r[0] for r in project.conn.execute("SELECT sha256 FROM media")}


def test_linked_folder_is_listed_but_nothing_behind_it_is_read(project, tmp_path):
    root = tmp_path / "E"
    put_jpeg(root / "DCIM/a.JPG", 1)
    private = put_jpeg(tmp_path / "private/deep/secret.JPG", 77)
    make_dir_link(root / "DCIM/linked", tmp_path / "private")
    assert {(e.relpath, e.is_link) for e in scan(root)} == {
        ("DCIM/a.JPG", False), ("DCIM/linked/", True)}

    result = ingest(project, root)
    assert result.status == "complete"
    assert states(project, result.batch_id) == {
        "DCIM/a.JPG": ("copied_verified", None), "DCIM/linked/": LINK}
    assert ("DCIM/linked/", *LINK) in result.problems
    assert sha256(private) not in stored_hashes(project)


def test_link_to_a_folder_above_does_not_loop(project, tmp_path):
    root = tmp_path / "E"
    put_jpeg(root / "DCIM/a.JPG", 1)
    make_dir_link(root / "DCIM/loop", root)
    assert ingest(project, root).counts == {"copied_verified": 1, "skipped_type": 1}


def test_linked_file_is_not_followed(project, tmp_path):
    root = tmp_path / "E"
    put_jpeg(root / "a.JPG", 1)
    private = put_jpeg(tmp_path / "private/b.JPG", 77)
    try:
        (root / "b.JPG").symlink_to(private)
    except OSError:
        pytest.skip("creating a symlink needs a privilege here")
    result = ingest(project, root)
    assert states(project, result.batch_id)["b.JPG"] == LINK
    assert sha256(private) not in stored_hashes(project)


def test_the_chosen_folder_may_itself_be_a_link(project, tmp_path):
    put_jpeg(tmp_path / "real/a.JPG", 1)
    make_dir_link(tmp_path / "E", tmp_path / "real")
    assert ingest(project, tmp_path / "E").counts == {"copied_verified": 1}


def test_folder_swapped_for_a_link_during_the_import_is_not_read(project, tmp_path, monkeypatch):
    root = tmp_path / "E"
    put_jpeg(root / "DCIM/1/a.JPG", 1)
    put_jpeg(root / "DCIM/2/b.JPG", 2)
    private = put_jpeg(tmp_path / "private/b.JPG", 77)
    real, swapped = copy_mod.copy_to_temp, []

    def swap(src, tmp):
        real(src, tmp)
        if not swapped:
            swapped.append(1)
            (root / "DCIM/2").rename(tmp_path / "old")
            make_dir_link(root / "DCIM/2", private.parent)

    monkeypatch.setattr(copy_mod, "copy_to_temp", swap)
    hashed, real_hash = [], run_mod.sha256_file
    monkeypatch.setattr(run_mod, "sha256_file", lambda p: hashed.append(p) or real_hash(p))
    result = ingest(project, root)
    remove_dir_link(root / "DCIM/2")
    assert swapped and root / "DCIM/2/b.JPG" not in hashed
    assert sha256(private) not in stored_hashes(project)
    assert states(project, result.batch_id)["DCIM/2/b.JPG"] == LINK


@pytest.mark.parametrize("known", [False, True])
def test_folder_swapped_between_the_check_and_the_read_is_not_stored(
        project, tmp_path, monkeypatch, known):
    root = tmp_path / "E"
    victim = put_jpeg(root / "DCIM/2/b.JPG", 2)
    private = put_jpeg(tmp_path / "private/b.JPG", 77)
    victim.write_bytes(b"A" * 500)                   # same size and time: only the place differs
    private.write_bytes(b"B" * 500)
    os.utime(private, ns=(victim.stat().st_atime_ns, victim.stat().st_mtime_ns))
    if known:                                        # the project already holds the private file
        ingest(project, private.parent)
    before = project.conn.execute("SELECT count(*) FROM capture").fetchone()[0]
    real, swapped = run_mod.sha256_file, []

    def swap(path):
        if path == victim and not swapped:
            swapped.append(1)
            (root / "DCIM/2").rename(tmp_path / "old")
            make_dir_link(root / "DCIM/2", private.parent)
        return real(path)

    monkeypatch.setattr(run_mod, "sha256_file", swap)
    result = ingest(project, root)
    remove_dir_link(root / "DCIM/2")
    assert swapped and states(project, result.batch_id)["DCIM/2/b.JPG"] == LINK
    assert project.conn.execute("SELECT count(*) FROM capture").fetchone()[0] == before
    assert not [p for p in project.originals.rglob("*") if p.name.endswith(".tmp")]


def test_folder_swapped_just_before_the_copy_is_named_as_a_link(project, tmp_path, monkeypatch):
    root = tmp_path / "E"
    victim = put_jpeg(root / "DCIM/2/b.JPG", 2)
    private = put_jpeg(tmp_path / "private/b.JPG", 77)
    victim.write_bytes(b"A" * 500)                   # same size and time: only the place differs
    private.write_bytes(b"B" * 500)
    os.utime(private, ns=(victim.stat().st_atime_ns, victim.stat().st_mtime_ns))
    real = copy_mod.copy_to_temp

    def swap(src, tmp):
        (root / "DCIM/2").rename(tmp_path / "old")
        make_dir_link(root / "DCIM/2", private.parent)
        real(src, tmp)

    monkeypatch.setattr(copy_mod, "copy_to_temp", swap)
    result = ingest(project, root)
    remove_dir_link(root / "DCIM/2")
    assert states(project, result.batch_id)["DCIM/2/b.JPG"] == LINK
    assert not [p for p in project.originals.rglob("*") if p.is_file()]
