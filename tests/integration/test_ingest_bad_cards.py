"""An import never claims more than it did: swapped cards, unreadable folders, files that break a
reader, and stored originals that have gone missing (DECISIONS D-070 to D-072)."""

from __future__ import annotations

import errno
import os
import shutil
import stat
import struct
import zlib
from datetime import datetime
from pathlib import Path

import pytest
from conftest import sha256
from fixtures.make_fixtures import jpeg_bytes

from vanam.cameras import add_camera
from vanam.ingest import copy as copy_mod
from vanam.ingest import run as run_mod
from vanam.ingest.run import IngestError, ingest
from vanam.timestamps import resolve_capture_time


def put_jpeg(path: Path, seed: int, **kw) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(jpeg_bytes(seed, **kw))
    return path


def three(root: Path, base: int) -> list[Path]:
    return [put_jpeg(root / f"DCIM/IMG_000{i}.JPG", base + i) for i in (1, 2, 3)]


def states(project, batch_id):
    return {r[0]: (r[1], r[2]) for r in project.conn.execute(
        "SELECT source_relpath, state, error FROM ingest_file WHERE batch_id=?", (batch_id,))}


def stored_hashes(project):
    return {r[0] for r in project.conn.execute("SELECT sha256 FROM media")}


def batches(project):
    return project.conn.execute("SELECT * FROM import_batch ORDER BY id").fetchall()


def stop_after(project, root, n, camera=None) -> int:
    """Import `root` but press Ctrl-C at copy n+1. Returns the interrupted batch id."""
    real, calls = copy_mod.copy_to_temp, {"n": 0}

    def fake(src, tmp):
        calls["n"] += 1
        if calls["n"] > n:
            raise KeyboardInterrupt
        real(src, tmp)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(copy_mod, "copy_to_temp", fake)
        with pytest.raises(KeyboardInterrupt):
            ingest(project, root, camera=camera)
    last = batches(project)[-1]
    assert last["status"] == "interrupted"
    return last["id"]


def deny_listing(monkeypatch, folder: Path) -> None:
    """Listing `folder` fails with a permission error, as a damaged directory does."""
    real = os.scandir
    want = os.path.normcase(os.path.abspath(folder))

    def fake(path="."):
        if os.path.normcase(os.path.abspath(path)) == want:
            raise PermissionError(13, "denied", str(path))
        return real(path)

    monkeypatch.setattr(os, "scandir", fake)


def bomb_png() -> bytes:
    """A tiny PNG whose header claims 60000x60000 (Pillow raises DecompressionBombError)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))
    header = struct.pack(">IIBBBBB", 60000, 60000, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", b"")
            + chunk(b"IEND", b""))


# --- a different card at the same path ----------------------------------------------------------

def test_swapped_card_gets_its_own_batch_and_every_file_is_stored(project, tmp_path):
    add_camera(project, "CAM-A")
    root = tmp_path / "E"
    three(root, 10)
    first = stop_after(project, root, 2, camera="CAM-A")
    shutil.rmtree(root)
    files_b = three(root, 50)                        # same names, another card

    second = ingest(project, root)
    assert second.batch_id != first and not second.resumed
    assert second.status == "complete" and second.counts == {"copied_verified": 3}
    assert {sha256(p) for p in files_b} <= stored_hashes(project)
    old, new = batches(project)
    assert new["camera_id"] is None                  # card A's camera is not inherited
    assert old["status"] == "interrupted" and old["acknowledged_at"] is None


@pytest.mark.parametrize("change", ["size", "mtime", "gone"])
def test_any_finished_file_that_differs_starts_a_new_batch(project, tmp_path, change):
    root = tmp_path / "E"
    files = three(root, 10)
    first = stop_after(project, root, 2)
    st = files[1].stat()
    if change == "size":
        files[1].write_bytes(files[1].read_bytes() + b"x")
        os.utime(files[1], ns=(st.st_atime_ns, st.st_mtime_ns))
    elif change == "mtime":
        os.utime(files[1], ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
    else:
        files[1].unlink()
    second = ingest(project, root)
    assert second.batch_id != first and second.status == "complete"


def test_first_card_is_still_resumed_after_a_second_card_used_the_slot(project, tmp_path):
    add_camera(project, "CAM-A")
    root = tmp_path / "E"
    three(root, 10)
    first = stop_after(project, root, 1, camera="CAM-A")
    root.rename(tmp_path / "card_a")
    three(root, 50)
    assert stop_after(project, root, 1) != first
    root.rename(tmp_path / "card_b")
    (tmp_path / "card_a").rename(root)               # card A goes back in
    again = ingest(project, root)
    assert again.resumed and again.batch_id == first and again.status == "complete"
    assert batches(project)[0]["camera_id"] is not None


def test_card_swapped_before_anything_was_copied_does_not_inherit_the_camera(project, tmp_path):
    add_camera(project, "CAM-A")
    root = tmp_path / "E"
    three(root, 10)
    first = stop_after(project, root, 0, camera="CAM-A")
    shutil.rmtree(root)
    three(root, 50)
    second = ingest(project, root)
    assert second.batch_id != first and batches(project)[1]["camera_id"] is None


def test_a_file_that_is_alike_on_every_card_does_not_prove_it_is_the_same_card(
        project, tmp_path):
    add_camera(project, "CAM-A")
    root = tmp_path / "E"
    three(root, 10)
    vendor = root / "AUTORUN.INF"                    # skipped, and finished before any photo
    vendor.write_bytes(b"vendor")
    os.utime(vendor, ns=(10**18, 10**18))
    first = stop_after(project, root, 0, camera="CAM-A")
    assert states(project, first)["AUTORUN.INF"][0] == "skipped_type"
    shutil.rmtree(root / "DCIM")
    three(root, 50)
    second = ingest(project, root)
    assert second.batch_id != first and batches(project)[1]["camera_id"] is None


def test_batch_that_recorded_no_file_never_lends_its_camera(project, tmp_path, monkeypatch):
    add_camera(project, "CAM-A")
    root = tmp_path / "E"
    three(root, 10)
    with monkeypatch.context() as mp:
        deny_listing(mp, root)
        first = ingest(project, root, camera="CAM-A")
    assert first.status == "partial"
    second = ingest(project, root)
    assert second.batch_id != first.batch_id
    assert batches(project)[1]["camera_id"] is None


def test_resume_looks_again_at_a_copied_file_whose_original_is_gone(project, tmp_path):
    root = tmp_path / "E"
    three(root, 10)
    first = stop_after(project, root, 1)
    rel = project.conn.execute("SELECT stored_relpath FROM media").fetchone()[0]
    os.chmod(project.root / rel, stat.S_IWRITE | stat.S_IREAD)
    (project.root / rel).unlink()
    again = ingest(project, root)
    assert again.batch_id == first and again.status == "partial"
    assert states(project, first)["DCIM/IMG_0001.JPG"] == ("copy_failed", "original_missing")


def test_expected_batch_refuses_another_card(project, tmp_path):
    root = tmp_path / "E"
    three(root, 10)
    first = stop_after(project, root, 1)
    shutil.rmtree(root)
    three(root, 50)
    with pytest.raises(IngestError, match="not the one this import started with"):
        ingest(project, root, expect_batch=first)
    assert len(batches(project)) == 1


# --- unreadable folders -------------------------------------------------------------------------

@pytest.mark.parametrize("bad", ["DCIM/101", ""])
def test_unreadable_folder_makes_the_batch_partial_and_is_named(
        project, tmp_path, monkeypatch, bad):
    root = tmp_path / "E"
    put_jpeg(root / "DCIM/100/ok.JPG", 1)
    put_jpeg(root / "DCIM/101/hidden.JPG", 2)
    with monkeypatch.context() as mp:
        deny_listing(mp, root / bad)
        result = ingest(project, root)
    name = f"{bad}/" if bad else "./"
    assert result.status == "partial"
    assert states(project, result.batch_id)[name] == (
        "source_unreadable", "folder_unreadable (PermissionError)")
    assert name in [p[0] for p in result.problems]

    again = ingest(project, root)                    # the folder can be read again
    assert again.batch_id == result.batch_id and again.status == "complete"
    assert again.counts["copied_verified"] == 2


# --- one bad file never stops the import --------------------------------------------------------

def test_name_that_is_not_valid_text_is_imported_under_an_escaped_name(project, tmp_path):
    root = tmp_path / "E"
    put_jpeg(root / "a.JPG", 1)
    put_jpeg(root / "z.JPG", 2)
    name = "b\ud800.JPG" if os.name == "nt" else "b\udcff.JPG"
    try:
        (root / name).write_bytes((root / "a.JPG").read_bytes() + b"x")
    except (OSError, UnicodeEncodeError):
        pytest.skip("this file system refuses the name")
    first = stop_after(project, root, 2)
    result = ingest(project, root)
    assert result.batch_id == first                  # the escaped name is recognised again
    assert result.status == "complete" and result.counts == {"copied_verified": 3}
    assert name.encode("utf-8", "backslashreplace").decode() in states(project, first)


def test_huge_header_and_year_one_fall_back_and_the_rest_continue(project, tmp_path):
    root = tmp_path / "E"
    put_jpeg(root / "a.JPG", 1, when=datetime(2026, 3, 1))
    (root / "m.png").write_bytes(bomb_png())
    put_jpeg(root / "y.JPG", 3, odd_exif="0001:01:01 00:00:00")
    put_jpeg(root / "z.JPG", 4, when=datetime(2026, 3, 2))
    result = ingest(project, root)
    assert result.status == "complete" and result.counts == {"copied_verified": 4}
    quality = {r[0]: r[1] for r in project.conn.execute(
        "SELECT original_filename, timestamp_quality FROM capture")}
    assert quality == {"a.JPG": "exif", "m.png": "fs_fallback", "y.JPG": "fs_fallback",
                       "z.JPG": "exif"}


@pytest.mark.parametrize("mtime", [2**63 - 1, -(2**63), 10**30])
def test_impossible_file_time_never_raises(tmp_path, mtime):
    path = put_jpeg(tmp_path / "a.JPG", 1)
    when = resolve_capture_time(path, "image", mtime, tz="Asia/Kolkata")
    assert when.quality in ("fs_fallback", "unknown")


def test_capture_time_never_raises_whatever_the_reader_does(tmp_path, monkeypatch):
    def boom(path):
        raise RecursionError(f"secret {path}")
    monkeypatch.setattr("vanam.timestamps.read_exif_datetime_original", boom)
    when = resolve_capture_time(tmp_path / "a.JPG", "image", 10**18, tz="Asia/Kolkata")
    assert when.quality == "fs_fallback" and "secret" not in (when.note or "")


def test_unreadable_image_note_holds_no_path(tmp_path):
    path = tmp_path / "a.JPG"
    path.write_bytes(b"not an image")
    when = resolve_capture_time(path, "image", 10**18, tz="Asia/Kolkata")
    assert tmp_path.name not in (when.note or "")


def test_unexpected_error_in_one_file_is_recorded_and_the_rest_continue(
        project, card, monkeypatch):
    target = card.images[2]
    real = copy_mod.copy_to_temp

    def boom(src, tmp):
        real(src, tmp)
        if src == target:
            raise RuntimeError(f"secret {project.root}")
    monkeypatch.setattr(copy_mod, "copy_to_temp", boom)
    result = ingest(project, card.root)
    assert result.status == "partial" and result.counts["copy_failed"] == 1
    assert states(project, result.batch_id)["DCIM/100MEDIA/IMG_0003.JPG"] == (
        "copy_failed", "unexpected (RuntimeError)")
    assert not [p for p in project.originals.rglob("*") if p.name.endswith(".tmp")]


def test_error_while_recording_one_file_does_not_stop_the_rest(project, tmp_path, monkeypatch):
    root = tmp_path / "E"
    three(root, 10)
    real, n = run_mod._record_new_media, {"c": 0}

    def boom(*a, **k):
        n["c"] += 1
        if n["c"] == 2:
            raise ValueError("odd value")
        return real(*a, **k)
    monkeypatch.setattr(run_mod, "_record_new_media", boom)
    result = ingest(project, root)
    assert result.counts == {"copied_verified": 2, "copy_failed": 1}


def test_disk_full_and_unreadable_files_get_codes_without_paths(project, card, monkeypatch):
    real_copy, real_hash = copy_mod.copy_to_temp, run_mod.sha256_file

    def full(src, tmp):
        if src == card.images[1]:
            raise OSError(errno.ENOSPC, "No space left on device", str(tmp))
        real_copy(src, tmp)

    def bad_sector(path):
        if path == card.images[2]:
            raise PermissionError(13, "denied", str(path))
        return real_hash(path)
    monkeypatch.setattr(copy_mod, "copy_to_temp", full)
    monkeypatch.setattr(run_mod, "sha256_file", bad_sector)
    result = ingest(project, card.root)
    got = states(project, result.batch_id)
    assert got["DCIM/100MEDIA/IMG_0002.JPG"] == ("copy_failed", "disk_full")
    assert got["DCIM/100MEDIA/IMG_0003.JPG"] == (
        "source_unreadable", "source_unreadable (PermissionError)")


# --- re-import checks the stored original -------------------------------------------------------

@pytest.mark.parametrize("damage,code", [("delete", "original_missing"),
                                         ("truncate", "original_changed")])
def test_reimport_with_a_broken_original_is_a_problem(project, tmp_path, damage, code):
    root = tmp_path / "E"
    three(root, 10)
    assert ingest(project, root).status == "complete"
    rel = project.conn.execute("SELECT stored_relpath FROM media ORDER BY id").fetchone()[0]
    path = project.root / rel
    data = path.read_bytes()
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    if damage == "delete":
        path.unlink()
    else:
        path.write_bytes(b"short")
    result = ingest(project, root)
    assert result.status == "partial"
    assert result.counts == {"duplicate": 2, "copy_failed": 1}
    assert states(project, result.batch_id)["DCIM/IMG_0001.JPG"] == ("copy_failed", code)

    path.write_bytes(data)                           # restored by hand: the batch can finish
    again = ingest(project, root)
    assert again.batch_id == result.batch_id and again.counts == {"duplicate": 3}
