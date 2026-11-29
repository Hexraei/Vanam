"""Frame and cached-thumbnail routes with server-side restricted checks (plan Task 9)."""
from __future__ import annotations

import io
from pathlib import Path

from PIL import Image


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


def test_ranger_403_on_restricted_frame_and_thumb(webenv):
    project, client = webenv
    fid = frame_of(project, "protection")
    login(client)
    assert client.get(f"/api/frames/{fid}").status_code == 403
    assert client.get(f"/api/frames/{fid}/thumb").status_code == 403
    assert not (project.root / "frames" / "thumbs" / f"{fid}.jpg").exists()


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
