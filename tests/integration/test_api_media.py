"""Frame and cached-thumbnail routes with server-side restricted checks (plan Task 9)."""
from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

from vanam.timeutil import now_utc
from vanam.users import add_user


def login(client, name="rani"):
    client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})


def frame_of(project, priority):
    """Frame id of the event with this priority; writes a real 800x600 JPEG for its media."""
    row = project.conn.execute(
        "SELECT f.id, m.stored_relpath FROM event e JOIN event_capture ec ON ec.event_id=e.id "
        "JOIN capture c ON c.id=ec.capture_id JOIN media m ON m.id=c.media_id "
        "JOIN frame f ON f.media_id=m.id WHERE e.priority_class=?", (priority,)).fetchone()
    path = project.root / row["stored_relpath"]
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (800, 600), (90, 120, 60)).save(path, "JPEG")
    return row["id"]


def test_frames_require_login(webenv):
    project, client = webenv
    fid = frame_of(project, "normal")
    assert client.get(f"/api/frames/{fid}").status_code == 401
    assert client.get(f"/api/frames/{fid}/thumb").status_code == 401


def test_full_frame_served(webenv):
    project, client = webenv
    fid = frame_of(project, "normal")
    login(client)
    resp = client.get(f"/api/frames/{fid}")
    assert resp.status_code == 200 and resp.headers["content-type"] == "image/jpeg"
    # Never kept in the browser cache: on a shared laptop the next user would bypass the
    # role check by reading the cached file.
    assert resp.headers["cache-control"] == "private, no-store"
    assert Image.open(io.BytesIO(resp.content)).size == (800, 600)


def test_thumb_max_side_320(webenv):
    project, client = webenv
    fid = frame_of(project, "normal")
    login(client)
    resp = client.get(f"/api/frames/{fid}/thumb")
    assert resp.status_code == 200 and resp.headers["content-type"] == "image/jpeg"
    assert resp.headers["cache-control"] == "private, no-store"
    assert Image.open(io.BytesIO(resp.content)).size == (320, 240)


def test_thumb_created_once(webenv):
    project, client = webenv
    fid = frame_of(project, "normal")
    login(client)
    client.get(f"/api/frames/{fid}/thumb")
    thumb = project.root / "frames" / "thumbs" / f"{fid}.jpg"
    first = thumb.stat().st_mtime_ns
    client.get(f"/api/frames/{fid}/thumb")
    assert thumb.stat().st_mtime_ns == first


def test_thumbs_never_written_in_originals(webenv):
    project, client = webenv
    fid = frame_of(project, "normal")
    login(client)
    before = sorted(p.name for p in (project.root / "originals").rglob("*"))
    client.get(f"/api/frames/{fid}/thumb")
    assert sorted(p.name for p in (project.root / "originals").rglob("*")) == before


def refused_like_a_missing_frame(client, fid):
    """404 with the same body as an id that does not exist, so ids cannot be probed."""
    for tail in ("", "/thumb"):
        refused, missing = client.get(f"/api/frames/{fid}{tail}"), client.get(
            f"/api/frames/99999{tail}")
        assert refused.status_code == missing.status_code == 404
        assert refused.content == missing.content
        assert refused.headers == missing.headers


def test_ranger_404_on_restricted_frame_and_thumb(webenv):
    project, client = webenv
    fid = frame_of(project, "protection")
    login(client)
    refused_like_a_missing_frame(client, fid)
    assert not (project.root / "frames" / "thumbs" / f"{fid}.jpg").exists()


@pytest.fixture
def staff(webenv):
    project, client = webenv
    add_user(project, "oviya", "range_officer", "oviya-password-1")
    add_user(project, "anbu", "admin", "anbu-password-1")
    return project, client


def new_frame(project):
    """A photo as the import leaves it: a frame row, no analysis, in no event, not flagged."""
    with project.conn:
        path = project.root / "originals" / "new.jpg"
        Image.new("RGB", (640, 480)).save(path, "JPEG")
        media = project.conn.execute(
            "INSERT INTO media(sha256, kind, size_bytes, stored_relpath, created_at) "
            "VALUES ('new', 'image', 10, 'originals/new.jpg', ?)", (now_utc(),)).lastrowid
        project.conn.execute(
            "INSERT INTO capture(media_id, batch_id, original_filename, timestamp_quality, "
            "was_duplicate_content, state, created_at) "
            "VALUES (?, 1, 'NEW.JPG', 'unknown', 0, 'imported', ?)", (media, now_utc()))
        return project.conn.execute("INSERT INTO frame(media_id) VALUES (?)", (media,)).lastrowid


def analysed(project, fid, *, stage="detect", state="done", mock=0):
    with project.conn:
        run = project.conn.execute(
            "INSERT INTO model_run(started_at, adapter, detector_json, params_json, is_mock) "
            "VALUES (?, 'stock', '{}', '{}', ?)", (now_utc(), mock)).lastrowid
        project.conn.execute(
            "INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, at) "
            "VALUES (?, ?, ?, ?, ?)", (fid, run, stage, state, now_utc()))


def test_ranger_cannot_open_a_photo_by_guessing_ids_before_analysis(staff):
    """Ids are sequential, and until detection has run nobody knows who is in the photo."""
    project, client = staff
    fid = new_frame(project)
    login(client)
    refused_like_a_missing_frame(client, fid)
    assert not (project.root / "frames" / "thumbs" / f"{fid}.jpg").exists()


@pytest.mark.parametrize("incomplete", [
    {"mock": 1}, {"state": "error"}, {"stage": "classify"}])
def test_only_a_finished_real_detection_clears_a_photo(staff, incomplete):
    project, client = staff
    fid = new_frame(project)
    analysed(project, fid, **incomplete)
    login(client)
    refused_like_a_missing_frame(client, fid)
    analysed(project, fid)
    assert client.get(f"/api/frames/{fid}").status_code == 200
    assert client.get(f"/api/frames/{fid}/thumb").status_code == 200


def test_cleared_photo_is_hidden_again_once_a_capture_is_restricted(staff):
    project, client = staff
    fid = new_frame(project)
    analysed(project, fid)
    login(client)
    assert client.get(f"/api/frames/{fid}/thumb").status_code == 200  # thumbnail now cached
    with project.conn:
        project.conn.execute("UPDATE capture SET restricted=1 WHERE original_filename='NEW.JPG'")
    refused_like_a_missing_frame(client, fid)


@pytest.mark.parametrize("name", ["oviya", "perumal", "anbu"])
def test_officer_protection_and_admin_see_people_and_unchecked_photos(staff, name):
    project, client = staff
    fid, unchecked = frame_of(project, "protection"), new_frame(project)
    login(client, name)
    for f in (fid, unchecked):
        assert client.get(f"/api/frames/{f}").status_code == 200
        assert client.get(f"/api/frames/{f}/thumb").status_code == 200
    assert client.get("/api/status").json()["pending"] == 2  # the event is in their queue too


def test_protection_gets_restricted_thumb(webenv):
    project, client = webenv
    fid = frame_of(project, "protection")
    login(client, "perumal")
    assert client.get(f"/api/frames/{fid}/thumb").status_code == 200
    assert client.get(f"/api/frames/{fid}").status_code == 200


def test_missing_frame_404(webenv):
    _, client = webenv
    login(client)
    assert client.get("/api/frames/99999").status_code == 404
    assert client.get("/api/frames/99999/thumb").status_code == 404


def test_missing_file_404_not_500(webenv):
    project, client = webenv
    fid = frame_of(project, "normal")
    relpath = project.conn.execute(
        "SELECT m.stored_relpath FROM frame f JOIN media m ON m.id=f.media_id WHERE f.id=?",
        (fid,)).fetchone()[0]
    (project.root / relpath).unlink()
    login(client)
    assert client.get(f"/api/frames/{fid}").status_code == 404
    assert client.get(f"/api/frames/{fid}/thumb").status_code == 404


def test_failed_thumbnail_write_leaves_no_temp_file(webenv, monkeypatch):
    project, client = webenv
    fid = frame_of(project, "normal")
    login(client)

    def broken_save(self, fp, *args, **kwargs):
        Path(fp).write_bytes(b"half a jpeg")
        raise OSError("disk full")

    monkeypatch.setattr(Image.Image, "save", broken_save)
    assert client.get(f"/api/frames/{fid}/thumb").status_code == 404
    assert list((project.root / "frames" / "thumbs").iterdir()) == []
