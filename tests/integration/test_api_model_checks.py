"""Model checks API: who may look, who may change the model in use, and what is never claimed.

The candidates, labels and predictions here are synthetic; no number in this file is a result.
"""
from __future__ import annotations

import json
import re

import pytest
from fixtures.web import make_client
from test_api_meta import api_login
from test_calibration import sample  # noqa: F401
from test_datasets import labelled  # noqa: F401
from test_model_control import candidate, compare
from test_splits import sproject  # noqa: F401

from vanam.model_control import activate as real_activate
from vanam.model_control import compare_models
from vanam.models import package
from vanam.models.registry import ModelUnavailable
from vanam.users import add_user

URL = "/api/model-checks"
ROLES = ("ranger", "range_officer", "protection", "admin")
PASSWORD = "model-checks-password-1"


@pytest.fixture
def env(labelled, monkeypatch):  # noqa: F811
    """Two compared classifiers; loading a package is stubbed (no weights in the test suite)."""
    p, eid, *_ = labelled
    for role in ROLES:
        add_user(p, f"u-{role}", role, PASSWORD)
    a, b = candidate(p, "old"), candidate(p, "new")
    with p.conn:
        for cid in (a, b):
            p.conn.execute("INSERT INTO app_setting(key,value) VALUES (?,?)",
                           (f"candidate_path:{cid}", str(p.root / "secret-folder" / str(cid))))
    evaluation = compare(p, a, b)
    p.conn.commit()
    loaded = []
    monkeypatch.setattr(package, "load_package", lambda path, role: loaded.append((path, role)))
    return p, make_client(p, with_import_worker=False), a, b, evaluation, loaded


def login(client, role):
    response = api_login(client, f"u-{role}", PASSWORD)
    assert response.status_code == 200
    return {"X-Vanam-Token": response.json()["token"]}


def activations(p):
    return [r[0] for r in p.conn.execute("SELECT candidate_id FROM model_activation ORDER BY id")]


def by_id(body, cid):
    return next(c for c in body["candidates"] if c["id"] == cid)


def code(response):
    return response.json()["error"]["code"]


# --- who may do what ---------------------------------------------------------------------

@pytest.mark.parametrize("role,status", [("ranger", 403), ("protection", 403),
                                         ("range_officer", 200), ("admin", 200)])
def test_only_officers_and_admins_may_look(env, role, status):
    _, client, *_ = env
    login(client, role)
    assert client.get(URL).status_code == status


@pytest.mark.parametrize("role", ["ranger", "protection", "range_officer"])
def test_only_an_admin_may_activate_or_roll_back(env, role):
    p, client, a, b, evaluation, loaded = env
    headers = login(client, role)
    r = client.post(f"{URL}/candidates/{b}/activate", json={"evaluation_id": evaluation},
                    headers=headers)
    assert r.status_code == 403
    r = client.post(f"{URL}/rollback", json={"role": "classifier", "active_candidate_id": b},
                    headers=headers)
    assert r.status_code == 403
    assert activations(p) == [] and loaded == []


def test_signed_out_and_missing_token_are_refused(env):
    p, client, a, b, evaluation, _ = env
    body = {"evaluation_id": evaluation}
    assert client.get(URL).status_code == 401
    assert client.post(f"{URL}/candidates/{b}/activate", json=body).status_code == 401
    login(client, "admin")
    assert client.post(f"{URL}/candidates/{b}/activate", json=body).status_code == 403
    assert client.post(f"{URL}/rollback", json={"role": "classifier", "active_candidate_id": b}
                       ).status_code == 403
    assert activations(p) == []


# --- reading -----------------------------------------------------------------------------

def test_reading_changes_nothing(env):
    p, client, *_ = env
    login(client, "admin")
    before = list(p.conn.iterdump())
    assert client.get(URL).status_code == 200
    assert list(p.conn.iterdump()) == before


def test_comparison_carries_its_set_size_date_and_interval(env):
    _, client, a, b, evaluation, _ = env
    login(client, "range_officer")
    ev = by_id(client.get(URL).json(), b)["evaluation"]
    assert ev["id"] == evaluation and ev["test_set"] == "frozen" and ev["at"]
    assert ev["baseline"]["id"] == a
    assert ev["candidate_result"]["matched"] == 1 and ev["candidate_result"]["events"] == 1
    low, high = ev["candidate_result"]["ci95"]
    assert 0 < low < high <= 1
    assert ev["targets"] == {"min_match": 0.5, "max_drop": 0}
    assert ev["trusted"] is True and ev["passed"] is True and ev["withdrawn"] is False
    assert ev["per_label"] == [{"label": "elephant", "found": 1, "missed": 0, "extra": 0}]


def test_no_paths_predictions_or_event_ids_leave_the_server(env):
    p, client, *_ = env
    login(client, "admin")
    response = client.get(URL)
    assert response.status_code == 200
    text = response.text
    assert "secret-folder" not in text and str(p.root.name) not in text
    for word in ("frozen_items", "predictions", "action_id", "accuracy"):
        assert word not in text


def test_unset_settings_are_null_not_defaults(project):
    add_user(project, "u-admin", "admin", PASSWORD)
    client = make_client(project, with_import_worker=False)
    login(client, "admin")
    body = client.get(URL).json()
    assert body["settings"]["event_gap_seconds"] is None
    assert body["settings"]["split_buffer_hours"] is None
    assert body["settings"]["split_test_frozen"] is None
    assert body["settings"]["placeholders_accepted"] is False
    assert body["settings"]["archive_empty_max_conf"] == 0.1  # written in the template's file
    assert body["test_events"] == 0 and body["candidates"] == [] and body["benchmarks"] == []
    assert body["calibration"] == {"state": "none"}
    assert [m["kind"] for m in body["in_use"]] == ["mock", "mock"]
    assert all(m["last_run"] is None for m in body["in_use"])


def test_stock_without_weights_says_not_found(project, monkeypatch):
    from dataclasses import replace
    monkeypatch.delenv("VANAM_STOCK_DETECTOR_WEIGHTS", raising=False)
    monkeypatch.delenv("VANAM_STOCK_CLASSIFIER_DIR", raising=False)
    add_user(project, "u-admin", "admin", PASSWORD)
    project.config = replace(project.config, detector="stock", classifier="stock",
                             stock_detector_weights="weights/x.pth",
                             stock_classifier_dir="weights/none")
    client = make_client(project, with_import_worker=False)
    login(client, "admin")
    (project.root / "weights").mkdir()
    (project.root / "weights" / "x.pth").write_bytes(b"x")
    detector, classifier = client.get(URL).json()["in_use"]
    assert (detector["kind"], detector["weights_configured"]) == ("stock", True)
    assert (classifier["kind"], classifier["weights_configured"]) == ("stock", False)


def test_last_run_is_labelled_mock(webenv):
    p, client = webenv
    add_user(p, "u-admin", "admin", PASSWORD)
    with p.conn:
        p.conn.execute(
            "INSERT INTO model_run(started_at,finished_at,adapter,detector_json,classifier_json,"
            "params_json,is_mock) VALUES ('2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00',"
            "'mock',?,?,'{}',1)", (json.dumps({"name": "mock-det", "version": "1"}),
                                   json.dumps({"name": "mock-cls", "version": "1"})))
        p.conn.execute(  # a candidate's test predictions are not an analysis
            "INSERT INTO model_run(started_at,finished_at,adapter,detector_json,classifier_json,"
            "params_json,is_mock) VALUES ('2026-01-02','2026-01-02','package','{}',?,?,0)",
            (json.dumps({"name": "cand", "version": "1"}),
             json.dumps({"purpose": "candidate frozen predictions"})))
    login(client, "admin")
    detector, classifier = client.get(URL).json()["in_use"]
    assert detector["last_run"] == {"name": "mock-det", "version": "1", "is_mock": True,
                                    "at": "2026-01-01T05:30:00+05:30"}
    assert classifier["last_run"]["name"] == "mock-cls"


def test_calibration_is_shown_with_its_sample_or_as_unreadable(sample):  # noqa: F811
    from vanam.calibration import calibrate
    p, fid, run, uid = sample
    officer = add_user(p, "u-range_officer", "range_officer", PASSWORD)
    calibrate(p, [{"frame_id": fid, "has_animal": False}], run_id=run, miss_upper_limit=0.9,
              approved_by=officer, out=p.root / "calibration" / "cal.json")
    client = make_client(p, with_import_worker=False)
    login(client, "range_officer")
    cal = client.get(URL).json()["calibration"]
    assert cal["state"] == "ok" and cal["sample_size"] == 1 and cal["sample_misses"] == 0
    assert cal["approved_by"] == "u-range_officer" and len(cal["ci95"]) == 2
    (p.root / "calibration" / "cal.json").write_text('{"calibration_id": "x"}', encoding="utf-8")
    assert client.get(URL).json()["calibration"] == {"state": "unreadable"}


def test_benchmarks_newest_first_mock_flagged_and_bad_files_counted(env):
    p, client, *_ = env
    folder = p.root / "benchmarks"
    folder.mkdir()
    good = {"at": "2026-03-01T00:00:00+00:00", "is_mock": True, "images": 4, "crops": 2,
            "load_seconds": 1.0, "detect_seconds": 2.0, "classify_seconds": 3.0,
            "detect_errors": 0, "classify_errors": 0, "platform": "Test-OS",
            "detector": {"name": "d", "version": "1"}, "classifier": {"name": "c", "version": "1"}}
    (folder / "1.json").write_text(json.dumps(good), encoding="utf-8")
    (folder / "2.json").write_text(
        json.dumps({**good, "at": "2026-04-01T00:00:00+00:00", "is_mock": False}), "utf-8")
    (folder / "3.json").write_text("[1]", encoding="utf-8")
    (folder / "4.json").write_text("{", encoding="utf-8")
    login(client, "admin")
    body = client.get(URL).json()
    assert [b["is_mock"] for b in body["benchmarks"]] == [False, True]
    assert body["benchmarks"][0]["images"] == 4 and body["benchmarks_unreadable"] == 2


# --- what blocks an activation -----------------------------------------------------------

def test_blockers(env):
    p, client, a, b, evaluation, _ = env
    login(client, "admin")

    def blockers(cid=b):
        return by_id(client.get(URL).json(), cid)["blockers"]

    assert blockers() == [] and blockers(a) == ["no_comparison"]
    with p.conn:
        p.conn.execute("UPDATE candidate_model SET licence_chain_ok=0 WHERE id=?", (b,))
        p.conn.execute("DELETE FROM app_setting WHERE key=?", (f"candidate_path:{b}",))
        p.conn.execute("INSERT INTO evaluation_invalidation(evaluation_id,reason,at) "
                       "VALUES (?,'split','now')", (evaluation,))
    assert blockers() == ["licence", "package", "comparison_withdrawn"]


def test_a_newer_failed_comparison_blocks_an_older_pass(env):
    p, client, a, b, evaluation, _ = env
    eid = p.conn.execute("SELECT id FROM event").fetchone()[0]
    newer = compare_models(p, a=a, b=b, predictions_a={eid: ["elephant"]},
                           predictions_b={eid: ["deer"]}, min_accuracy=0.5, max_regression=0,
                           user_id=None)
    headers = login(client, "admin")
    row = by_id(client.get(URL).json(), b)
    assert row["evaluation"]["id"] == newer
    assert row["blockers"] == ["comparison_failed", "comparison_untrusted"]
    for ev in (evaluation, newer):
        r = client.post(f"{URL}/candidates/{b}/activate", json={"evaluation_id": ev},
                        headers=headers)
        assert r.status_code == 409
    assert activations(p) == []


# --- changing the model in use -----------------------------------------------------------

def test_admin_activates_then_rolls_back(env):
    p, client, a, b, evaluation, loaded = env
    headers = login(client, "admin")
    r = client.post(f"{URL}/candidates/{b}/activate", json={"evaluation_id": evaluation},
                    headers=headers)
    assert r.status_code == 200 and r.json() == {"role": "classifier", "active_candidate_id": b}
    assert loaded == [(p.root / "secret-folder" / str(b), "classifier")]
    body = client.get(URL).json()
    used = body["in_use"][1]
    assert used["kind"] == "registered" and used["candidate"]["id"] == b
    assert used["activated_by"] == "u-admin" and used["previous"] is None
    assert by_id(body, b)["active"] is True and by_id(body, b)["blockers"] == ["active"]
    # Nothing to go back to yet.
    r = client.post(f"{URL}/rollback", json={"role": "classifier", "active_candidate_id": b},
                    headers=headers)
    assert r.status_code == 409 and code(r) == "nothing_to_restore"
    back = compare(p, b, a)
    p.conn.commit()
    assert client.post(f"{URL}/candidates/{a}/activate", json={"evaluation_id": back},
                       headers=headers).status_code == 200
    # A page that still shows the old model cannot roll back the new one.
    r = client.post(f"{URL}/rollback", json={"role": "classifier", "active_candidate_id": b},
                    headers=headers)
    assert r.status_code == 409 and code(r) == "changed"
    r = client.post(f"{URL}/rollback", json={"role": "classifier", "active_candidate_id": a},
                    headers=headers)
    assert r.status_code == 200 and r.json()["active_candidate_id"] == b
    assert activations(p) == [b, a, b]
    assert client.get(URL).json()["in_use"][1]["previous"]["id"] == a


def test_activation_names_the_comparison_that_was_on_screen(env):
    p, client, a, b, evaluation, loaded = env
    headers = login(client, "admin")
    path = f"{URL}/candidates/{b}/activate"
    r = client.post(path, json={"evaluation_id": evaluation + 1}, headers=headers)
    assert r.status_code == 409 and code(r) == "changed"
    assert client.post(path, json={}, headers=headers).status_code == 422
    assert client.post(f"{URL}/candidates/999/activate", json={"evaluation_id": 1},
                       headers=headers).status_code == 404
    assert activations(p) == [] and loaded == []


def test_stale_labels_and_unusable_packages_are_refused(env, monkeypatch):
    p, client, a, b, evaluation, _ = env
    headers = login(client, "admin")
    path, body = f"{URL}/candidates/{b}/activate", {"evaluation_id": evaluation}

    def unusable(*_):
        raise ModelUnavailable("weight hash mismatch in C:/secret-folder")

    with monkeypatch.context() as m:
        m.setattr(package, "load_package", unusable)
        r = client.post(path, json=body, headers=headers)
    assert r.status_code == 409 and code(r) == "package_unusable" and "secret" not in r.text
    p.conn.execute("UPDATE split_assignment SET split='train'")
    p.conn.commit()
    r = client.post(path, json=body, headers=headers)
    assert r.status_code == 409 and code(r) == "comparison_stale"
    assert activations(p) == []


def test_baseline_must_be_the_model_in_use(env):
    p, client, a, b, evaluation, _ = env
    c = candidate(p, "third")
    admin = p.conn.execute("SELECT id FROM app_user WHERE name='u-admin'").fetchone()[0]
    compare(p, a, c)
    p.conn.commit()
    real_activate(p, c, user_id=admin)
    headers = login(client, "admin")
    assert by_id(client.get(URL).json(), b)["blockers"] == ["baseline_changed"]
    r = client.post(f"{URL}/candidates/{b}/activate", json={"evaluation_id": evaluation},
                    headers=headers)
    assert r.status_code == 409 and code(r) == "baseline_changed"


def test_the_module_adds_exactly_these_routes(env):
    _, client, *_ = env
    paths = client.app.openapi()["paths"]
    found = {(m.upper(), path) for path, ops in paths.items() for m in ops
             if re.match(rf"{URL}(/|$)", path)}
    assert found == {("GET", URL), ("POST", URL + "/candidates/{candidate_id}/activate"),
                     ("POST", URL + "/rollback")}
