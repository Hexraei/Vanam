"""Import API: officer/admin gating, submit/list/detail/retry, and card detection."""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from fixtures.web import make_client

from vanam.config import ConfigError, load_config
from vanam.users import add_user


def allow(project, *roots):
    project.config = replace(project.config, import_roots=tuple(roots))


@pytest.fixture
def impenv(project, card):
    """A project with a ranger and a range officer, and a fixture card in an import root."""
    allow(project, card.root.parent)
    add_user(project, "rani", "ranger", "rani-password-1")
    add_user(project, "oviya", "range_officer", "oviya-password-1")
    client = make_client(project)  # lifespan never runs: no worker, jobs stay queued
    return project, card, client


def login(client, name="oviya"):
    resp = client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})
    assert resp.status_code == 200, resp.text
    return {"X-Vanam-Token": resp.json()["token"]}


def test_imports_require_login(impenv):
    _, card, client = impenv
    assert client.get("/api/imports").status_code == 401
    assert client.get("/api/imports/cards").status_code == 401
    assert client.post("/api/imports", json={"source": str(card.root)}).status_code == 401


def test_imports_reject_protection(impenv):
    project, card, client = impenv
    add_user(project, "perumal", "protection", "perumal-password-1")
    csrf = login(client, "perumal")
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


def test_detect_cards_lists_only_import_roots(impenv, tmp_path):
    project, _, client = impenv
    login(client)
    mounted = tmp_path / "usb0"
    (mounted / "CARD1" / "DCIM").mkdir(parents=True)
    (mounted / "plain").mkdir()
    (mounted / "CARD2" / "DCIM").mkdir(parents=True)
    (tmp_path / "private" / "DCIM").mkdir(parents=True)
    client.app.state.web.project.config = replace(
        project.config, import_roots=(mounted, tmp_path / "not-plugged-in"))
    body = client.get("/api/imports/cards").json()
    assert body == {"import_enabled": True,
                    "cards": [{"path": str(mounted / "CARD1"), "label": "CARD1"},
                              {"path": str(mounted / "CARD2"), "label": "CARD2"}]}


def test_worker_runs_a_submitted_import(project, card):
    """With the app served for real (lifespan runs), the background worker picks a queued
    import up and finishes it: copy, frames, analyse and group all done, events formed."""
    import time

    from vanam.cameras import add_camera

    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 300").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    allow(project, card.root)
    add_user(project, "oviya", "range_officer", "oviya-password-1")
    add_camera(project, "CAM-9", "North ridge")
    with make_client(project) as client:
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


def test_upload_rejects_protection(impenv):
    project, _, client = impenv
    add_user(project, "perumal", "protection", "perumal-password-1")
    csrf = login(client, "perumal")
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

    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 300").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    add_user(project, "oviya", "range_officer", "oviya-password-1")
    add_camera(project, "CAM-9", "North ridge")
    files = [("files", (p.name, p.read_bytes(), "image/jpeg")) for p in card.images[:4]]
    with make_client(project) as client:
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


# --- where an import may come from (D-066) ---------------------------------------------------

@pytest.fixture
def rooted(impenv, tmp_path):
    """Only tmp_path/cards may be imported from; tmp_path/private and cards-old may not."""
    project, _, client = impenv
    for name in ("cards/trip1/DCIM", "private/DCIM", "cards-old/DCIM"):
        (tmp_path / name).mkdir(parents=True)
    client.app.state.web.project.config = replace(project.config,
                                                  import_roots=(tmp_path / "cards",))
    return project, client, tmp_path


def submit(client, source, headers):
    return client.post("/api/imports", json={"source": str(source)}, headers=headers)


@pytest.mark.parametrize("name", ["oviya", "rani"])
def test_import_only_from_a_configured_root(rooted, name):
    project, client, base = rooted
    h = login(client, name)
    outside = [base, base / "private", base / "cards-old", base / "cards" / ".." / "private",
               base / "does-not-exist", "relative", ".", "", "~", "bad\0name",
               project.root, Path(sys.executable).parent]
    bodies = set()
    for source in outside:
        resp = submit(client, source, h)
        assert resp.status_code == 403, source
        bodies.add(resp.text)
    assert len(bodies) == 1 and "import_roots" in bodies.pop()  # existing or not: same answer
    assert project.conn.execute("SELECT count(*) FROM job").fetchone()[0] == 0
    assert submit(client, base / "cards" / "none", h).status_code == 400
    assert submit(client, base / "cards" / "trip1", h).status_code == 201
    assert submit(client, base / "cards", h).status_code == 201


def test_a_network_path_is_refused_without_touching_it(rooted, monkeypatch):
    """Opening \\\\host\\share would send this computer's Windows sign-in to that host."""
    _, client, _ = rooted
    h = login(client)
    for name in ("resolve", "is_dir"):
        real = getattr(Path, name)

        def spy(self, *args, _real=real, **kw):
            if "evil.example" in str(self):
                pytest.fail("the network path was opened")
            return _real(self, *args, **kw)
        monkeypatch.setattr(Path, name, spy)
    assert submit(client, "//evil.example/share", h).status_code == 403


def test_a_link_out_of_the_root_is_refused(rooted):
    _, client, base = rooted
    link = base / "cards" / "link"
    if sys.platform == "win32":  # a junction needs no special rights
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(base / "private")],
                       check=True, capture_output=True)
    else:
        os.symlink(base / "private", link)
    assert (link / "DCIM").is_dir()
    assert submit(client, link, login(client)).status_code == 403


def test_no_roots_means_folder_import_is_off(impenv):
    project, card, client = impenv
    client.app.state.web.project.config = replace(project.config, import_roots=())
    h = login(client)
    resp = submit(client, card.root, h)
    assert resp.status_code == 403 and "turned off" in resp.json()["detail"]
    assert client.get("/api/imports/cards").json() == {"import_enabled": False, "cards": []}


def test_retry_rechecks_the_folder(rooted):
    project, client, base = rooted
    h = login(client)
    job = submit(client, base / "cards" / "trip1", h).json()["job"]
    upload = client.post("/api/imports/upload", files=[_jpg("A.JPG")], headers=h).json()["job"]
    with project.conn:
        project.conn.execute("UPDATE job SET state='failed'")
    client.app.state.web.project.config = replace(project.config, import_roots=())
    assert client.post(f"/api/imports/{job['id']}/retry", headers=h).status_code == 403
    assert client.post(f"/api/imports/{upload['id']}/retry", headers=h).status_code == 200


@pytest.mark.parametrize("bad", ['"D:/cards"', '["cards"]', "[1]", '[""]', '["../x"]'])
def test_bad_import_roots_are_refused(project, bad):
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + f"import_roots = {bad}\n",
                    encoding="utf-8")
    with pytest.raises(ConfigError, match="import_roots"):
        load_config(project.root)


def test_import_roots_default_to_none_and_the_example_line_works(project):
    assert project.config.import_roots == ()
    toml = project.root / "vanam.toml"
    text = toml.read_text(encoding="utf-8")
    assert '# import_roots = ["E:\\\\", "D:\\\\CameraCards"]' in text
    if sys.platform == "win32":
        toml.write_text(text.replace("# import_roots", "import_roots"), encoding="utf-8")
        assert load_config(project.root).import_roots == (Path("E:\\"), Path("D:\\CameraCards"))


# --- what a ranger learns from an import (D-066) ---------------------------------------------

def test_ranger_import_views_leave_out_protection_events(project, card):
    from vanam.jobs import run_next, submit_import

    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 30").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    allow(project, card.root)
    for name, role in (("rani", "ranger"), ("oviya", "range_officer")):
        add_user(project, name, role, f"{name}-password-1")
    job_id, _ = submit_import(project, source=str(card.root), camera=None, label=None,
                              user_id=None)
    assert run_next(project, actor="test") == job_id
    client = make_client(project)

    def views(name):
        login(client, name)
        detail = client.get(f"/api/imports/{job_id}").json()
        listed = client.get("/api/imports").json()["jobs"]
        assert [{k: v for k, v in j.items() if k != "second_copy"} for j in listed] == [detail]
        return detail

    full, seen = views("oviya"), views("rani")
    hidden = full["summary"]["protection_events"]
    assert hidden > 0, "fixture must produce a protection event"
    assert "protection_events" not in str(seen)
    # Nor may the other counts give it away: they match what this ranger's own queue shows.
    queue = len(client.get("/api/queue").json())
    assert seen["summary"]["new_events"] == seen["summary"]["events_in_review"] == queue
    assert seen["steps"][3]["events"] == queue
    assert full["summary"]["new_events"] == queue + hidden
    assert seen["summary"]["copied"] == full["summary"]["copied"]

    # Every route that returns a job, not only the two reads.
    with project.conn:
        project.conn.execute("UPDATE job SET state='failed'")
    retried = client.post(f"/api/imports/{job_id}/retry", headers=login(client, "rani"))
    assert retried.status_code == 200 and "protection_events" not in retried.text


def test_list_gives_a_second_copy_summary_per_batch(impenv, tmp_path):
    from vanam.backup import backup_media
    from vanam.ingest.run import ingest

    project, card, client = impenv
    csrf = login(client)
    job_id = client.post("/api/imports", json={"source": str(card.root)},
                         headers=csrf).json()["job"]["id"]
    first = client.get("/api/imports").json()["jobs"][0]
    assert first["second_copy"] == {"state": "none", "verified": 0, "total": 0}  # no batch yet

    batch = ingest(project, card.root).batch_id
    project.conn.execute("UPDATE job SET batch_id=? WHERE id=?", (batch, job_id))
    job = client.get("/api/imports").json()["jobs"][0]
    total = job["second_copy"]["total"]
    assert total > 0
    assert job["second_copy"] == {"state": "none", "verified": 0, "total": total}

    backup_media(project, tmp_path / "second", batch)
    job = client.get("/api/imports").json()["jobs"][0]
    assert job["second_copy"] == {"state": "complete", "verified": total, "total": total}

    project.conn.execute(  # a later failed try makes the first file's copy not count
        "INSERT INTO backup_copy(media_id, target_root, target_relpath, state, error, at) "
        "SELECT media_id, target_root, target_relpath, 'failed', 'gone', at FROM backup_copy "
        "WHERE id=(SELECT min(id) FROM backup_copy)")
    job = client.get("/api/imports").json()["jobs"][0]
    assert job["second_copy"]["state"] == "partial"
    assert job["second_copy"]["verified"] == total - 1
    # the field is only on the list; the one-import view is unchanged
    assert "second_copy" not in client.get(f"/api/imports/{job_id}").json()


# ---- final round: fixed errors, no paths for rangers, safe upload names, length limits ----

@pytest.mark.parametrize("name", [
    "NUL.jpg", "con.JPG", "COM\u00b9.jpg", "LPT\u00b2.txt.jpg", "com\u00b3.jpg",
    "LPT\u00b9.jpg", "COM1.jpg", "lpt3.jpg", "aux.txt.jpg", "x.jpg:ads.jpg",
    "a<b.jpg", "a|b.jpg", "a?b.jpg", "a*b.jpg"])
def test_upload_refuses_windows_unsafe_names_with_a_400(impenv, name):
    project, _, client = impenv
    csrf = login(client)
    resp = client.post("/api/imports/upload", files=[_jpg(name)], headers=csrf)
    assert resp.status_code == 400, resp.text
    uploads = project.root.parent / f"{project.root.name}-uploads"
    assert not uploads.exists() or list(uploads.iterdir()) == []


def test_upload_failure_leaves_no_staging_folder(impenv, monkeypatch):
    project, _, client = impenv
    csrf = login(client)
    from vanam.web.api import imports as imports_api

    def boom(*a, **k):
        raise RuntimeError("queue down")
    monkeypatch.setattr(imports_api, "submit_import", boom)
    resp = client.post("/api/imports/upload", files=[_jpg("OK.JPG")], headers=csrf)
    assert resp.status_code == 500
    uploads = project.root.parent / f"{project.root.name}-uploads"
    assert not uploads.exists() or list(uploads.iterdir()) == []


def _failed_job(project, card):
    from vanam.jobs import submit_import
    jid, _ = submit_import(project, source=str(card.root), camera=None, label=None, user_id=1)
    with project.conn:
        project.conn.execute(
            "UPDATE job SET state='failed', error=? WHERE id=?",
            (r"Import stopped unexpectedly (PermissionError: [WinError 5] D:\secret\x)", jid))
    return jid


def test_failed_import_shows_a_fixed_message_and_a_ranger_gets_no_path(impenv):
    project, card, client = impenv
    jid = _failed_job(project, card)
    for who, sees_path in (("rani", False), ("oviya", True)):
        login(client, who)
        for body in (client.get(f"/api/imports/{jid}").json(),
                     client.get("/api/imports").json()["jobs"][0]):
            assert "PermissionError" not in str(body) and "secret" not in str(body)
            assert body["error"] and "press Retry" in body["error"]
            assert (body["source"] == str(card.root.resolve())) is sees_path
            if not sees_path:
                assert body["source"] == card.root.name
        client.post("/api/logout", headers=login(client, who))


def test_problem_files_keep_a_short_code_never_free_text(impenv):
    project, card, client = impenv
    jid = _failed_job(project, card)
    batch = project.conn.execute(
        "INSERT INTO import_batch(started_at, source_label, status) VALUES "
        "('2026-01-01T00:00:00Z', 'x', 'partial')").lastrowid
    with project.conn:
        project.conn.execute("UPDATE job SET batch_id=? WHERE id=?", (batch, jid))
        for state, err in (("copy_failed", "disk_full"),
                           ("source_unreadable", r"OSError: D:\cards\a.jpg")):
            project.conn.execute(
                "INSERT INTO ingest_file(batch_id, source_relpath, state, error) "
                "VALUES (?, ?, ?, ?)", (batch, f"{state}.jpg", state, err))
    login(client, "rani")
    errs = {p["state"]: p["error"] for p in client.get(f"/api/imports/{jid}").json()["problems"]}
    assert errs == {"copy_failed": "disk_full", "source_unreadable": ""}


def test_overlong_labels_answer_422(impenv):
    _, card, client = impenv
    h = login(client)
    long = "x" * 201
    assert client.post("/api/imports", json={"source": str(card.root), "camera": long},
                       headers=h).status_code == 422
    assert client.post("/api/imports", json={"source": str(card.root), "label": long},
                       headers=h).status_code == 422
    assert client.post("/api/imports/upload", files=[_jpg("A.JPG")], data={"label": long},
                       headers=h).status_code == 422
