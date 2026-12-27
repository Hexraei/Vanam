"""Stop, second copy, re-check and acknowledge on the job system (D-120, D-121)."""
from __future__ import annotations

import json
import os
import shutil
import stat
import threading
from pathlib import Path

import pytest
from fixtures.make_fixtures import build_card
from fixtures.web import make_client
from test_api_sessions import sign_in
from test_ingest_links import make_dir_link, remove_dir_link

from vanam import backup_targets, jobs
from vanam import batches as batches_mod
from vanam.cameras import add_camera
from vanam.config import load_config
from vanam.ingest import copy as ingest_copy
from vanam.ingest.lock import ProjectLock
from vanam.ingest.run import LOCK_FILE, ingest
from vanam.project import init_project, open_project
from vanam.users import add_user

ACTORS = ("rani", "oviya", "asha")          # ranger, range officer, admin
BATCH = "/api/import/batches"


@pytest.fixture
def env(tmp_path):
    """A project with one user per role, a card root, and a second-copy root on 'another disk'.
    The worker does not run by itself; run() does its work."""
    root = init_project(tmp_path / "project", name="Actions", mock=True)
    second = tmp_path / "disk2"
    second.mkdir()
    toml = root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 30").replace(
        "placeholder_thresholds_accepted = false", "placeholder_thresholds_accepted = true")
        + f"\nsession_idle_minutes = 30\nsession_max_hours = 12\nimport_roots = ['{tmp_path}']\n"
          f"backup_roots = ['{second}']\n", encoding="utf-8")
    project = open_project(root)
    project.config = load_config(root)
    add_camera(project, "CAM-01", "Camera one")
    for name, role in (("rani", "ranger"), ("oviya", "range_officer"), ("asha", "admin"),
                       ("perumal", "protection")):
        add_user(project, name, role, f"{name}-password-1", actor="test")
    client = make_client(project, with_import_worker=False)
    yield project, client, build_card(tmp_path / "card", seed=1, n_images=6), second
    project.close()


def run(project):
    while jobs.run_next(project, actor="worker") is not None:
        pass


def one(project, sql, *args):
    return project.conn.execute(sql, args).fetchone()[0]


def start(client, card, h):
    resp = client.post("/api/imports", json={"source": str(card.root), "camera": "CAM-01"},
                       headers=h)
    assert resp.status_code == 201, resp.text
    return resp.json()["job"]["id"]


def imported(project, client, card, h):
    job = start(client, card, h)
    run(project)
    return one(project, "SELECT batch_id FROM job WHERE id=?", job)


def status(client, batch):
    resp = client.get(f"{BATCH}/{batch}")
    assert resp.status_code == 200, resp.text
    return resp.json()


def target_id(client, label="disk2"):
    return {t["label"]: t["id"] for t in client.get("/api/import/backup-targets").json()}[label]


def refused(resp, code, status_code=409):
    assert (resp.status_code, resp.json().get("code")) == (status_code, code), resp.text
    assert isinstance(resp.json()["detail"], str)


def audits(project, action):
    return [(r["actor"], r["entity_id"], json.loads(r["after_json"] or "null"))
            for r in project.conn.execute("SELECT * FROM audit_log WHERE action=?", (action,))]


def user_id(project, name):
    return one(project, "SELECT id FROM app_user WHERE name=?", name)


# --- who may do what -------------------------------------------------------------------------

def writes(batch, target="x" * 20):
    return [("/api/import/stop", None), (f"{BATCH}/{batch}/recheck", None),
            (f"{BATCH}/{batch}/backup", {"backup_id": target}),
            (f"{BATCH}/{batch}/acknowledge", {"reason": "card is broken"})]


def test_actions_need_a_session_and_the_token(env):
    project, client, card, _ = env
    batch = imported(project, client, card, sign_in(client))

    def rows():
        return [one(project, f"SELECT count(*) FROM {t}") for t in ("audit_log", "job")]
    before = rows()
    for path, body in writes(batch):
        assert client.post(path, json=body).status_code == 403, path
    client.cookies.clear()
    for path, body in writes(batch):
        assert client.post(path, json=body).status_code == 401, path
    assert client.get(f"{BATCH}/{batch}").status_code == 401
    assert client.get("/api/import/backup-targets").status_code == 401
    assert rows() == before


def test_protection_may_only_look(env):
    project, client, card, _ = env
    batch = imported(project, client, card, sign_in(client))
    h = sign_in(client, "perumal")
    for path, body in writes(batch):
        assert client.post(path, json=body, headers=h).status_code == 403, path
    assert client.get("/api/import/backup-targets").status_code == 403
    assert status(client, batch)["status"] == "complete"


def test_an_unknown_batch_is_404(env):
    _, client, _, _ = env
    h = sign_in(client, "oviya")
    for batch in (999, 0, -1, 2**70):
        refused(client.get(f"{BATCH}/{batch}"), "not_found", 404)
        for path, body in writes(batch)[1:]:
            refused(client.post(path, json=body, headers=h), "not_found", 404)


def test_watching_an_import_does_not_keep_a_session_alive(env):
    from datetime import UTC, datetime, timedelta
    project, client, card, _ = env
    batch = imported(project, client, card, sign_in(client))
    now = [datetime.now(UTC)]
    client.app.state.web.sessions.clock = lambda: now[0]
    sign_in(client)
    now[0] += timedelta(minutes=29)
    assert client.get(f"{BATCH}/{batch}").status_code == 200
    assert client.get("/api/notices").status_code == 200
    now[0] += timedelta(minutes=1)
    assert client.get("/api/queue").status_code == 401


# --- stop -------------------------------------------------------------------------------------

@pytest.fixture
def stop_during_copy(env, monkeypatch):
    """Press Stop, as `name`, while the n-th photo is being copied."""
    project, client, _, _ = env
    real = ingest_copy.copy_to_temp

    def arm(h, nth=2):
        seen = {"copies": 0, "answers": [], "status": []}

        def copying(src, tmp):
            seen["copies"] += 1
            if seen["copies"] == nth:
                batch = one(project, "SELECT max(id) FROM import_batch")
                seen["status"].append(status(client, batch))
                for _ in range(2):
                    seen["answers"].append(client.post("/api/import/stop", headers=h))
                seen["status"].append(status(client, batch))
            return real(src, tmp)
        monkeypatch.setattr(ingest_copy, "copy_to_temp", copying)
        return seen
    return arm


@pytest.mark.parametrize("name", ACTORS)
def test_stop_ends_a_copy_after_the_file_in_hand_and_retry_carries_on(
        env, stop_during_copy, monkeypatch, name):
    project, client, card, _ = env
    h = sign_in(client, name)
    seen = stop_during_copy(h)
    job = start(client, card, h)
    run(project)
    monkeypatch.undo()
    batch = one(project, "SELECT batch_id FROM job WHERE id=?", job)
    assert [a.status_code for a in seen["answers"]] == [202, 202]
    assert seen["answers"][0].json() == {"kind": "import", "batch_id": batch, "job_id": job}
    before, after = seen["status"]
    assert (before["status"], before["kind"], before["phase"]) == ("running", "import", "copying")
    assert before["can_stop"] and not before["stopping"] and before["current_file"]
    assert after["stopping"] and not after["needs_acknowledgement"]
    assert seen["copies"] == 2                              # nothing was started after it
    s = status(client, batch)
    assert (s["status"], s["last_error_code"], s["done"]) == ("interrupted", "stopped", 2)
    assert s["needs_acknowledgement"] and not s["can_stop"] and s["kind"] is None
    assert audits(project, "import_stop_requested") == [
        (f"user:{user_id(project, name)}", job, {"batch_id": batch})]       # once, by whom

    view = client.get(f"/api/imports/{job}").json()
    assert view["state"] == "cancelled" and view["can_retry"]
    assert client.post(f"/api/imports/{job}/retry", headers=h).status_code == 200
    run(project)
    assert client.get(f"/api/imports/{job}").json()["state"] == "done"
    s = status(client, batch)
    assert s["status"] == "complete" and s["last_error_code"] is None
    assert one(project, "SELECT count(*) FROM import_batch") == 1


def test_stop_while_scanning_leaves_no_half_import(env, monkeypatch):
    project, client, card, _ = env
    h = sign_in(client)
    job = start(client, card, h)
    from vanam.ingest import run as run_mod
    real, answers = run_mod.scan, []

    def scanning(source):
        for i, entry in enumerate(real(source)):
            if i == 1:
                answers.append(client.post("/api/import/stop", headers=h))
            yield entry
    monkeypatch.setattr(run_mod, "scan", scanning)
    run(project)
    assert answers[0].json() == {"kind": "import", "batch_id": None, "job_id": job}
    assert one(project, "SELECT state FROM job WHERE id=?", job) == "cancelled"
    assert one(project, "SELECT count(*) FROM import_batch") == 0


def test_stop_cancels_an_import_that_is_still_waiting(env):
    project, client, card, _ = env
    h = sign_in(client)
    job = start(client, card, h)
    assert client.post("/api/import/stop", headers=h).status_code == 202
    run(project)
    assert one(project, "SELECT state FROM job WHERE id=?", job) == "cancelled"
    assert one(project, "SELECT count(*) FROM import_batch") == 0
    refused(client.post("/api/import/stop", headers=h), "nothing_running")
    start(client, card, h)                                  # the card can be imported again
    run(project)
    assert one(project, "SELECT count(*) FROM import_batch WHERE status='complete'") == 1


def test_stop_is_refused_when_nothing_runs_or_the_copy_is_over(env, monkeypatch):
    project, client, card, _ = env
    h = sign_in(client)
    refused(client.post("/api/import/stop", headers=h), "nothing_running")
    real, answers = jobs.analyze, []

    def analysing(*a, **kw):
        answers.append(client.post("/api/import/stop", headers=h))
        batch = one(project, "SELECT max(id) FROM import_batch")
        answers.append(status(client, batch))
        return real(*a, **kw)
    monkeypatch.setattr(jobs, "analyze", analysing)
    batch = imported(project, client, card, h)
    refused(answers[0], "not_stoppable")
    assert (answers[1]["status"], answers[1]["can_stop"]) == ("complete", False)
    assert status(client, batch)["status"] == "complete"
    refused(client.post("/api/import/stop", headers=h), "nothing_running")
    assert audits(project, "import_stop_requested") == []


def test_a_second_copy_or_check_cannot_be_stopped(env, monkeypatch):
    project, client, card, _ = env
    h = sign_in(client)
    batch = imported(project, client, card, h)
    real, answers = jobs.verify, []

    def checking(*a, **kw):
        answers.append(client.post("/api/import/stop", headers=h))
        answers.append(status(client, batch))
        return real(*a, **kw)
    monkeypatch.setattr(jobs, "verify", checking)
    client.post(f"{BATCH}/{batch}/recheck", headers=h)
    run(project)
    refused(answers[0], "not_stoppable")
    assert (answers[1]["status"], answers[1]["kind"], answers[1]["phase"]) == (
        "running", "recheck", "checking")


def test_a_stop_asked_for_before_a_crash_is_kept_after_the_restart(env, monkeypatch):
    project, client, card, _ = env
    h = sign_in(client)

    class Killed(BaseException):
        pass

    def die(src, tmp):
        client.post("/api/import/stop", headers=h)
        raise Killed
    monkeypatch.setattr(ingest_copy, "copy_to_temp", die)
    job = start(client, card, h)
    with pytest.raises(Killed):
        jobs.run_next(project, actor="worker")
    monkeypatch.undo()
    jobs.recover_jobs(project, actor="worker")
    shutil.move(card.root, card.root.with_name("taken-out"))    # and the card is gone
    run(project)
    assert one(project, "SELECT state FROM job WHERE id=?", job) == "cancelled"
    assert one(project, "SELECT status FROM import_batch") == "interrupted"


def test_a_stop_that_comes_with_the_last_file_is_still_honoured(env, stop_during_copy):
    project, client, card, _ = env
    h = sign_in(client)
    unique = len({p.read_bytes() for p in card.media_files})
    stop_during_copy(h, nth=unique)
    job = start(client, card, h)
    run(project)
    view = client.get(f"/api/imports/{job}").json()
    assert view["state"] == "cancelled" and view["can_retry"]
    assert view["steps"][2]["state"] == "pending"           # analysis did not start


# --- second copy --------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ACTORS)
def test_second_copy_is_made_verified_and_reported(env, name):
    project, client, card, second = env
    h = sign_in(client, name)
    batch = imported(project, client, card, h)
    s = status(client, batch)["second_copy"]
    assert (s["verified"], s["skipped_reason"], s["target_label"]) == (0, "not_requested", None)
    resp = client.post(f"{BATCH}/{batch}/backup", json={"backup_id": target_id(client)}, headers=h)
    job = one(project, "SELECT max(id) FROM job")
    assert (resp.status_code, resp.json()) == (
        202, {"kind": "backup", "batch_id": batch, "job_id": job})
    s = status(client, batch)
    assert (s["status"], s["kind"], s["phase"], s["can_stop"]) == (
        "running", "backup", "second_copy", False)
    assert s["second_copy"]["skipped_reason"] is None       # not decided yet
    run(project)
    s = status(client, batch)
    assert s["status"] == "complete" and s["kind"] is None
    assert s["second_copy"]["verified"] == s["second_copy"]["total"] > 0
    assert (s["second_copy"]["target_label"], s["second_copy"]["skipped_reason"]) == ("disk2", None)
    for (rel,) in project.conn.execute("SELECT stored_relpath FROM media"):
        assert (second / rel).read_bytes() == (project.root / rel).read_bytes()
    assert audits(project, "backup_run")[0][0] == f"user:{user_id(project, name)}"
    assert client.get(f"/api/imports/{job}").status_code == 404     # not an import
    assert len(client.get("/api/imports").json()["jobs"]) == 1


def test_only_configured_folders_and_their_children_are_offered(env, tmp_path):
    project, client, card, second = env
    h = sign_in(client)
    (second / "2026").mkdir()
    (second / "2026" / "deep").mkdir()
    (second / "file.txt").write_text("x")
    make_dir_link(second / "link", tmp_path)
    try:
        offered = client.get("/api/import/backup-targets").json()
        assert {t["label"] for t in offered} == {"disk2", "2026"}
        assert set(offered[0]) == {"id", "label", "display_path", "kind"}
        batch = imported(project, client, card, h)
        make = backup_targets.target_for
        for outside in (second / "2026" / "deep", second / "link", tmp_path, project.root,
                        tmp_path / "nowhere"):
            refused(client.post(f"{BATCH}/{batch}/backup", json={"backup_id": make(outside).id},
                                headers=h), "unknown_source", 422)
    finally:
        remove_dir_link(second / "link")
    for bad in ({"backup_id": ""}, {"backup_id": "x" * 201}, {}, {"path": str(second)},
                {"backup_id": offered[0]["id"], "path": "C:/"}):
        assert client.post(f"{BATCH}/{batch}/backup", json=bad, headers=h).status_code == 422
    assert one(project, "SELECT count(*) FROM job WHERE kind='backup'") == 0


def configure(client, project, *roots):
    from dataclasses import replace
    project.config = replace(project.config, backup_roots=tuple(roots))
    client.app.state.web.project.config = project.config


def test_a_target_may_not_overlap_the_project_or_the_card(env, tmp_path):
    project, client, card, _ = env
    h = sign_in(client)
    batch = imported(project, client, card, h)
    (project.root / "backups" / "b").mkdir()
    configure(client, project, tmp_path, project.root / "backups", card.root)
    labels = {t["label"] for t in client.get("/api/import/backup-targets").json()}
    assert not labels & {"project", "backups", "b", tmp_path.name}
    for inside in (project.root / "backups", tmp_path):
        refused(client.post(f"{BATCH}/{batch}/backup", headers=h,
                            json={"backup_id": backup_targets.target_for(inside).id}),
                "overlaps_project", 422)
    refused(client.post(f"{BATCH}/{batch}/backup", json={"backup_id": target_id(client, "card")},
                        headers=h), "overlaps_source", 422)


def test_a_configured_folder_that_is_a_link_is_not_offered(env, tmp_path):
    project, client, _, _ = env
    sign_in(client)
    (tmp_path / "elsewhere").mkdir()
    make_dir_link(tmp_path / "link", tmp_path / "elsewhere")
    try:
        configure(client, project, tmp_path / "link")
        assert client.get("/api/import/backup-targets").json() == []
    finally:
        remove_dir_link(tmp_path / "link")


def test_no_configured_folder_means_no_second_copy(env):
    project, client, card, second = env
    h = sign_in(client)
    batch = imported(project, client, card, h)
    configure(client, project)
    assert client.get("/api/import/backup-targets").json() == []
    refused(client.post(f"{BATCH}/{batch}/backup",
                        json={"backup_id": backup_targets.target_for(second).id}, headers=h),
            "unknown_source", 422)


@pytest.mark.parametrize(("what", "reason"), [("gone", "target_gone"), ("link", "target_gone"),
                                              ("inner_link", "target_link")])
def test_the_target_is_checked_again_when_the_copy_starts(env, tmp_path, what, reason):
    """The folder can be swapped between the request and the worker's turn."""
    project, client, card, second = env
    h = sign_in(client)
    batch = imported(project, client, card, h)
    client.post(f"{BATCH}/{batch}/backup", json={"backup_id": target_id(client)}, headers=h)
    outside, link = tmp_path / "outside", second
    outside.mkdir()
    if what == "inner_link":
        link = second / "originals"
    else:
        second.rename(tmp_path / "pulled")
    if what != "gone":
        make_dir_link(link, outside)
    try:
        run(project)
        s = status(client, batch)
    finally:
        if what != "gone":
            remove_dir_link(link)
    assert list(outside.rglob("*")) == []
    assert s["second_copy"]["verified"] == 0 and s["second_copy"]["skipped_reason"] == reason
    assert s["status"] == "complete" and not s["needs_acknowledgement"]     # the import is fine


def test_one_action_at_a_time_for_an_import(env):
    project, client, card, _ = env
    h = sign_in(client)
    batch = imported(project, client, card, h)
    target = target_id(client)
    assert client.post(f"{BATCH}/{batch}/recheck", headers=h).status_code == 202
    refused(client.post(f"{BATCH}/{batch}/recheck", headers=h), "import_running")
    refused(client.post(f"{BATCH}/{batch}/backup", json={"backup_id": target}, headers=h),
            "import_running")
    run(project)
    assert client.post(f"{BATCH}/{batch}/backup", json={"backup_id": target},
                       headers=h).status_code == 202


def test_no_action_while_the_import_is_still_copying(env, monkeypatch):
    project, client, card, _ = env
    h = sign_in(client)
    answers = []
    real = ingest_copy.copy_to_temp

    def copying(src, tmp):
        if not answers:
            batch = one(project, "SELECT max(id) FROM import_batch")
            answers.append(client.post(f"{BATCH}/{batch}/recheck", headers=h))
            answers.append(client.post(f"{BATCH}/{batch}/backup",
                                       json={"backup_id": target_id(client)}, headers=h))
        return real(src, tmp)
    monkeypatch.setattr(ingest_copy, "copy_to_temp", copying)
    imported(project, client, card, h)
    for answer in answers:
        refused(answer, "import_running")


def test_an_action_waits_for_the_project_lock_and_survives_a_restart(env, monkeypatch):
    project, client, card, _ = env
    h = sign_in(client)
    batch = imported(project, client, card, h)
    monkeypatch.setattr("vanam.ingest.lock.DEFAULT_WAIT_SECONDS", 0)
    client.post(f"{BATCH}/{batch}/backup", json={"backup_id": target_id(client)}, headers=h)
    with ProjectLock(project.root / LOCK_FILE):
        assert jobs.run_next(project, actor="worker") is None
        assert status(client, batch)["kind"] == "backup"
    project.conn.execute("UPDATE job SET state='running' WHERE kind='backup'")   # server killed
    jobs.recover_jobs(project, actor="worker")
    run(project)
    s = status(client, batch)["second_copy"]
    assert s["verified"] == s["total"] > 0


def test_an_unexpected_failure_is_a_code_and_never_its_text(env, monkeypatch, caplog):
    project, client, card, _ = env
    h = sign_in(client)
    batch = imported(project, client, card, h)

    def boom(*a, **kw):
        raise RuntimeError(r"secret C:\Users\someone")
    monkeypatch.setattr(jobs, "backup_media", boom)
    monkeypatch.setattr(jobs, "verify", boom)
    client.post(f"{BATCH}/{batch}/backup", json={"backup_id": target_id(client)}, headers=h)
    run(project)
    resp = client.get(f"{BATCH}/{batch}")
    assert resp.json()["second_copy"]["skipped_reason"] == "copy_failed"
    client.post(f"{BATCH}/{batch}/recheck", headers=h)
    run(project)
    resp = client.get(f"{BATCH}/{batch}")
    assert resp.json()["recheck"] is None and resp.json()["last_error_code"] == "unexpected"
    assert "secret" not in resp.text
    assert "secret" not in str([tuple(r) for r in project.conn.execute("SELECT * FROM job")])
    assert "secret" in caplog.text


# --- re-check -----------------------------------------------------------------------------------

def test_recheck_is_stored_and_found_problems_raise_a_notice(env):
    project, client, card, _ = env
    h = sign_in(client)
    batch = imported(project, client, card, h)
    assert status(client, batch)["recheck"] is None
    resp = client.post(f"{BATCH}/{batch}/recheck", headers=h)
    assert resp.status_code == 202 and resp.json()["kind"] == "recheck"
    run(project)
    s = status(client, batch)
    assert (s["recheck"]["problems"], s["recheck"]["checked"]) == (0, s["second_copy"]["total"])
    rel = one(project, "SELECT stored_relpath FROM media LIMIT 1")
    os.chmod(project.root / rel, stat.S_IWRITE | stat.S_IREAD)
    (project.root / rel).write_bytes(b"bit rot")
    client.post(f"{BATCH}/{batch}/recheck", headers=h)
    run(project)
    resp = client.get(f"{BATCH}/{batch}")
    assert resp.json()["recheck"]["problems"] == 1 and rel not in resp.text
    assert "verify_problems" in {n["kind"] for n in client.get("/api/notices").json()}
    assert one(project, "SELECT count(*) FROM verify_run WHERE batch_id=?", batch) == 2
    assert (project.root / rel).read_bytes() == b"bit rot"      # reported, never repaired


# --- acknowledge ----------------------------------------------------------------------------------

@pytest.fixture
def partial(env, monkeypatch):
    """An import that could not store one of its photos."""
    project, client, card, _ = env
    real, n = ingest_copy.copy_to_temp, [0]

    def failing(src, tmp):
        n[0] += 1
        if n[0] == 1:
            raise OSError(5, r"broken C:\secret")
        return real(src, tmp)
    monkeypatch.setattr(ingest_copy, "copy_to_temp", failing)
    batch = imported(project, client, card, sign_in(client))
    monkeypatch.undo()
    return batch


@pytest.mark.parametrize("name", ["oviya", "asha"])
def test_an_officer_acknowledges_with_a_reason(env, partial, name):
    project, client, _, _ = env
    h = sign_in(client, name)
    s = status(client, partial)
    assert (s["status"], s["needs_acknowledgement"], s["problems_total"]) == ("partial", True, 1)
    assert s["problems"][0]["code"] == s["problems"][0]["state"] == "copy_failed"
    assert "secret" not in str(s)
    path = f"{BATCH}/{partial}/acknowledge"
    resp = client.post(path, json={"reason": "  the card is broken "}, headers=h)
    assert resp.status_code == 200, resp.text
    assert resp.json() == status(client, partial)
    assert resp.json()["status"] == "partial" and not resp.json()["needs_acknowledgement"]
    (actor, entity, after), = audits(project, "batch_acknowledged")
    assert (actor, entity) == (f"user:{user_id(project, name)}", partial)
    assert after["note"] == "the card is broken"
    refused(client.post(path, json={"reason": "again"}, headers=h), "not_acknowledgeable")
    assert len(audits(project, "batch_acknowledged")) == 1


@pytest.mark.parametrize("name", ["rani", "perumal"])
def test_other_roles_may_not_acknowledge(env, partial, name):
    project, client, _, _ = env
    resp = client.post(f"{BATCH}/{partial}/acknowledge", json={"reason": "ok"},
                       headers=sign_in(client, name))
    assert resp.status_code == 403
    assert status(client, partial)["needs_acknowledgement"]


@pytest.mark.parametrize("body", [{}, {"reason": ""}, {"reason": " \t\n"}, {"reason": None},
                                  {"reason": "x" * 501}, {"reason": "ok", "user": "asha"}])
def test_a_reason_is_required(env, partial, body):
    _, client, _, _ = env
    h = sign_in(client, "oviya")
    resp = client.post(f"{BATCH}/{partial}/acknowledge", json=body, headers=h)
    assert resp.status_code == 422
    assert status(client, partial)["needs_acknowledgement"]


def test_a_complete_import_has_nothing_to_acknowledge(env):
    project, client, card, _ = env
    h = sign_in(client, "oviya")
    batch = imported(project, client, card, h)
    refused(client.post(f"{BATCH}/{batch}/acknowledge", json={"reason": "ok"}, headers=h),
            "not_acknowledgeable")


def test_the_state_is_read_inside_the_transaction_that_acknowledges(env, partial, monkeypatch):
    """Another program resumes the import between the request and the save."""
    project, client, _, _ = env
    h = sign_in(client, "oviya")
    real = batches_mod.transaction

    def resumed_first(conn):
        conn.execute("UPDATE import_batch SET status='running' WHERE id=?", (partial,))
        return real(conn)
    monkeypatch.setattr(batches_mod, "transaction", resumed_first)
    refused(client.post(f"{BATCH}/{partial}/acknowledge", json={"reason": "ok"}, headers=h),
            "not_acknowledgeable")
    assert one(project, "SELECT acknowledged_at FROM import_batch WHERE id=?", partial) is None
    assert audits(project, "batch_acknowledged") == []


# --- the status of imports made in other ways ---------------------------------------------------

def test_status_of_a_command_line_import(env, make_card):
    project, client, _, _ = env
    sign_in(client)
    batch = ingest(project, make_card("cli", seed=3, n_images=2).root, camera="CAM-01").batch_id
    s = status(client, batch)
    assert (s["status"], s["camera"], s["last_error_code"]) == ("complete", "CAM-01", None)
    assert s["done"] == s["total"] and sum(s["time_quality"]["counts"].values()) > 0
    project.conn.execute("UPDATE import_batch SET status='running' WHERE id=?", (batch,))
    s = status(client, batch)                               # its program is not ours to see
    assert (s["status"], s["last_error_code"]) == ("interrupted", "server_stopped")
    assert not s["needs_acknowledgement"]                   # it could not be saved now


def test_a_restarted_server_marks_an_import_nobody_is_running(env):
    project, client, card, _ = env
    batch = ingest(project, card.root).batch_id
    project.conn.execute("UPDATE import_batch SET status='running' WHERE id=?", (batch,))
    jobs.recover_jobs(project, actor="worker")
    sign_in(client)
    assert status(client, batch)["needs_acknowledgement"]


def test_the_background_worker_runs_the_new_jobs(env):
    project, _, card, second = env
    batch = ingest(project, card.root).batch_id
    done = threading.Event()
    with make_client(project) as client:
        h = sign_in(client)
        assert client.post(f"{BATCH}/{batch}/backup", json={"backup_id": target_id(client)},
                           headers=h).status_code == 202
        for _ in range(150):
            if status(client, batch)["kind"] is None:
                break
            done.wait(0.2)
        assert status(client, batch)["second_copy"]["verified"] > 0
    assert Path(second / "originals").is_dir()


# --- who may stop --------------------------------------------------------------------------

@pytest.mark.parametrize("starter,stopper,allowed", [
    ("oviya", "rani", False),      # a ranger cannot stop an officer's import
    ("rani", "rani", True),        # her own import
    ("rani", "oviya", True),       # an officer may stop anyone's
    ("rani", "asha", True)])
def test_only_the_starter_or_an_officer_may_stop(env, starter, stopper, allowed):
    project, client, card, _ = env
    job = start(client, card, sign_in(client, starter))
    resp = client.post("/api/import/stop", headers=sign_in(client, stopper))
    if allowed:
        assert resp.status_code == 202, resp.text
    else:
        refused(resp, "not_yours", 403)
        assert one(project, "SELECT state FROM job WHERE id=?", job) == "queued"
