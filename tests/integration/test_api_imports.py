"""Import API: officer/admin gating, submit/list/detail/retry, and card detection."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vanam.users import add_user
from vanam.web.app import create_app


@pytest.fixture
def impenv(project, card):
    """A project with a ranger and a range officer, and a fixture card on disk."""
    add_user(project, "rani", "ranger", "rani-password-1")
    add_user(project, "oviya", "range_officer", "oviya-password-1")
    client = TestClient(create_app(project))  # lifespan never runs: no worker, jobs stay queued
    return project, card, client


def login(client, name="oviya"):
    resp = client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})
    assert resp.status_code == 200, resp.text
    return {"X-CSRF-Token": resp.json()["csrf"]}


def test_imports_require_login(impenv):
    _, card, client = impenv
    assert client.get("/api/imports").status_code == 401
    assert client.get("/api/imports/cards").status_code == 401
    assert client.post("/api/imports", json={"source": str(card.root)}).status_code == 401


def test_imports_reject_rangers(impenv):
    _, card, client = impenv
    csrf = login(client, "rani")
    assert client.get("/api/imports").status_code == 403
    assert client.get("/api/imports/cards").status_code == 403
    resp = client.post("/api/imports", json={"source": str(card.root)}, headers=csrf)
    assert resp.status_code == 403


def test_submit_list_and_detail(impenv):
    _, card, client = impenv
    csrf = login(client)
    resp = client.post("/api/imports", json={"source": str(card.root), "camera": "CAM-9",
                                             "label": " North ridge "}, headers=csrf)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["created"] is True
    job = body["job"]
    assert job["state"] == "queued"
    assert job["source"] == str(card.root.resolve())
    assert job["camera"] == "CAM-9" and job["label"] == "North ridge"
    assert [s["name"] for s in job["steps"]] == ["copy", "frames", "analyse", "group"]
    assert all(s["state"] == "pending" for s in job["steps"])

    # Submitting the same card again returns the same job instead of a duplicate.
    again = client.post("/api/imports", json={"source": str(card.root)}, headers=csrf).json()
    assert again["created"] is False and again["job"]["id"] == job["id"]

    jobs = client.get("/api/imports").json()["jobs"]
    assert [j["id"] for j in jobs] == [job["id"]]
    detail = client.get(f"/api/imports/{job['id']}").json()
    assert detail["id"] == job["id"] and detail["state"] == "queued"


def test_submit_rejects_missing_source(impenv):
    _, card, client = impenv
    csrf = login(client)
    resp = client.post("/api/imports", json={"source": str(card.root / "nope")}, headers=csrf)
    assert resp.status_code == 400


def test_submit_requires_csrf(impenv):
    _, card, client = impenv
    login(client)
    resp = client.post("/api/imports", json={"source": str(card.root)})
    assert resp.status_code == 403


def test_detail_and_retry_unknown_job(impenv):
    _, _, client = impenv
    csrf = login(client)
    assert client.get("/api/imports/9999").status_code == 404
    assert client.post("/api/imports/9999/retry", headers=csrf).status_code == 404


def test_retry_nothing_to_retry(impenv):
    _, card, client = impenv
    csrf = login(client)
    job = client.post("/api/imports", json={"source": str(card.root)}, headers=csrf).json()["job"]
    assert client.post(f"/api/imports/{job['id']}/retry", headers=csrf).status_code == 400


def test_detect_cards(impenv, tmp_path, monkeypatch):
    _, _, client = impenv
    login(client)
    mounted = tmp_path / "usb0"
    (mounted / "CARD1" / "DCIM").mkdir(parents=True)
    (mounted / "plain").mkdir()
    (mounted / "CARD2" / "DCIM").mkdir(parents=True)
    monkeypatch.setattr("vanam.web.api.imports._card_roots", lambda: [mounted])
    cards = client.get("/api/imports/cards").json()["cards"]
    assert cards == [{"path": str(mounted / "CARD1"), "label": "CARD1"},
                     {"path": str(mounted / "CARD2"), "label": "CARD2"}]


def test_worker_runs_a_submitted_import(project, card):
    """With the app served for real (lifespan runs), the background worker picks a queued
    import up and finishes it: copy, frames, analyse and group all done, events formed."""
    import time

    from vanam.cameras import add_camera
    from vanam.config import load_config

    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 300").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    add_user(project, "oviya", "range_officer", "oviya-password-1")
    add_camera(project, "CAM-9", "North ridge")
    with TestClient(create_app(project)) as client:
        csrf = login(client)
        job = client.post("/api/imports", json={"source": str(card.root), "camera": "CAM-9"},
                          headers=csrf).json()["job"]
        deadline = time.monotonic() + 60
        view = client.get(f"/api/imports/{job['id']}").json()
        while view["state"] in ("queued", "running") and time.monotonic() < deadline:
            time.sleep(0.5)
            view = client.get(f"/api/imports/{job['id']}").json()
    assert view["state"] == "done", view.get("error")
    terminal = {"done", "skipped", "problem"}
    assert all(s["state"] in terminal for s in view["steps"])
    summary = view["summary"]
    assert summary["copied"] >= 1 and summary["new_events"] >= 1

    # The fixture card carries files Vanam cannot read (a corrupt JPEG, undecodable
    # videos): the job finishes, but they must stay visible as problems and the import
    # must offer a retry - never a clean green "done".
    assert summary["not_processed"] >= 1
    unreadable = [p for p in view["problems"] if p["state"] == "not_analysed"]
    assert unreadable and all(p["error"] for p in unreadable)
    assert view["can_retry"]
    retried = client.post(f"/api/imports/{job['id']}/retry", headers=csrf)
    assert retried.status_code == 200
    assert retried.json()["state"] == "queued"


def _jpg(name):
    return ("files", (name, b"\xff\xd8\xff jpeg-bytes", "image/jpeg"))


def test_upload_requires_login(impenv):
    _, _, client = impenv
    resp = client.post("/api/imports/upload", files=[_jpg("IMG_1.JPG")])
    assert resp.status_code == 401


def test_upload_rejects_rangers(impenv):
    _, _, client = impenv
    csrf = login(client, "rani")
    resp = client.post("/api/imports/upload", files=[_jpg("IMG_1.JPG")], headers=csrf)
    assert resp.status_code == 403


def test_upload_requires_csrf(impenv):
    _, _, client = impenv
    login(client)  # session cookie set, CSRF header withheld
    resp = client.post("/api/imports/upload", files=[_jpg("IMG_1.JPG")])
    assert resp.status_code == 403


def test_upload_stages_files_and_queues_job(impenv):
    project, _, client = impenv
    csrf = login(client)
    resp = client.post(
        "/api/imports/upload",
        files=[_jpg("IMG_0001.JPG"), _jpg("..\\..\\evil.JPG"), _jpg("IMG_0001.JPG")],
        data={"camera": "CAM-9", "label": "Uploaded card"}, headers=csrf)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["staged_files"] == 3
    staging = Path(body["job"]["source"])
    assert staging.parent == project.root.parent / f"{project.root.name}-uploads"
    assert not str(staging).startswith(str(project.root.resolve()) + "/")
    assert (staging / "IMG_0001.JPG").read_bytes() == b"\xff\xd8\xff jpeg-bytes"
    assert (staging / "IMG_0001 (2).JPG").read_bytes() == b"\xff\xd8\xff jpeg-bytes"
    # A path-traversal name is stripped to its basename and stays inside staging.
    assert (staging / "evil.JPG").read_bytes() == b"\xff\xd8\xff jpeg-bytes"
    assert not (project.root / "evil.JPG").exists()
    job = body["job"]
    assert job["state"] == "queued" and job["camera"] == "CAM-9"
    assert job["label"] == "Uploaded card"


def test_upload_rejects_non_media(impenv):
    project, _, client = impenv
    csrf = login(client)
    resp = client.post("/api/imports/upload",
                       files=[("files", ("notes.txt", b"hi", "text/plain"))], headers=csrf)
    assert resp.status_code == 400 and "notes.txt" in resp.json()["detail"]
    uploads = project.root.parent / f"{project.root.name}-uploads"
    assert not uploads.exists() or list(uploads.iterdir()) == []


def test_upload_enforces_size_cap(impenv, monkeypatch):
    from vanam.web.api import imports as imports_api
    monkeypatch.setattr(imports_api, "MAX_UPLOAD_FILE_BYTES", 4)
    _, _, client = impenv
    csrf = login(client)
    resp = client.post("/api/imports/upload", files=[_jpg("big.JPG")], headers=csrf)
    assert resp.status_code == 413


def test_worker_ingests_a_browser_upload(project, card):
    """Regression: uploads were staged inside the project and ingest refused them
    ("overlaps the project folder"). A real upload must now run through the worker."""
    import time

    from vanam.cameras import add_camera
    from vanam.config import load_config

    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 300").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    add_user(project, "oviya", "range_officer", "oviya-password-1")
    add_camera(project, "CAM-9", "North ridge")
    files = [("files", (p.name, p.read_bytes(), "image/jpeg")) for p in card.images[:4]]
    with TestClient(create_app(project)) as client:
        csrf = login(client)
        resp = client.post("/api/imports/upload", files=files,
                           data={"camera": "CAM-9"}, headers=csrf)
        assert resp.status_code == 201, resp.text
        job = resp.json()["job"]
        deadline = time.monotonic() + 60
        view = client.get(f"/api/imports/{job['id']}").json()
        while view["state"] in ("queued", "running") and time.monotonic() < deadline:
            time.sleep(0.5)
            view = client.get(f"/api/imports/{job['id']}").json()
    assert view["state"] == "done", view.get("error")
    assert view["summary"]["copied"] >= 4


def test_waiting_captures_are_not_listed_as_undecodable_mid_run(project, card):
    """Mid-run, captures not yet analysed are 'imported'; they must not show up as
    "could not be decoded" until the analyse step has actually finished."""
    from vanam.ingest.run import ingest
    from vanam.jobs import job_view, submit_import

    ingest(project, card.root, record_job=False)
    job_id, _ = submit_import(project, source=str(card.root), camera=None, label=None,
                              user_id=None)
    batch_id = project.conn.execute("SELECT max(id) FROM import_batch").fetchone()[0]
    project.conn.execute("UPDATE job SET batch_id=?, state='running' WHERE id=?",
                         (batch_id, job_id))
    project.conn.commit()
    view = job_view(project, job_id)
    assert not [p for p in view["problems"] if p["state"] == "not_analysed"]
