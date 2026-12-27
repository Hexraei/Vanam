"""Reports routes: roles, preview, generate, list and download over main's own export code."""

from __future__ import annotations

import csv
import io
import json
import shutil
import subprocess
import sys

import pytest
from fixtures.web import make_client
from test_export import _nonmock_run
from test_grouping import add_capture, add_detection, ts

from vanam.batches import acknowledge_batch
from vanam.config import load_config
from vanam.events.fusion import fuse_events
from vanam.events.grouping import group_events
from vanam.export.report import FOOTER
from vanam.review import record_review
from vanam.timeutil import now_utc
from vanam.users import add_user

USERS = {"rani": "ranger", "oviya": "range_officer", "perumal": "protection", "asha": "admin"}
ALLOWED = ("oviya", "asha")
REFUSED = ("rani", "perumal")


@pytest.fixture
def reportenv(project):
    """Real (not mock) results: a deer event a person confirmed and a person event in the finished
    import 1, and a gaur event in import 2, which is partial and not acknowledged."""
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 300").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    conn = project.conn
    conn.execute("INSERT INTO camera(code, name, lat, lon) VALUES ('C1', 'Cam One', 12.9, 80.2)")
    for label, status in (("card 1", "complete"), ("card 2", "partial")):
        conn.execute("INSERT INTO import_batch(started_at, source_label, status) VALUES (?, ?, ?)",
                     (now_utc(), label, status))
    for name, role in USERS.items():
        add_user(project, name, role, f"{name}-password-1")
    run = _nonmock_run(project)
    for hour, batch, category, labels in ((0, 1, "animal", [("deer", 0.9)]),
                                          (1, 1, "person", []),
                                          (2, 2, "animal", [("gaur", 0.9)])):
        cap = add_capture(project, utc=ts(3600 * hour), batch_id=batch)
        add_detection(project, cap, category, 0.9, labels=labels, model_run_id=run)
    fuse_events(project, group_events(project).run_id)
    record_review(project, 1, "accept", user_id=1, labels=["deer"])
    return project


@pytest.fixture
def client(reportenv):
    return make_client(reportenv, with_import_worker=False)


def login(client, name):
    r = client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})
    assert r.status_code == 200
    client.headers["X-Vanam-Token"] = r.json()["token"]


def generate(client, kind="range"):
    r = client.post("/api/reports", json={"kind": kind})
    assert r.status_code == 201, r.text
    return r.json()


def reports_dir(project):
    return project.root / "exports" / "reports"


def tree(project):
    root = reports_dir(project)
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")) if root.exists() else []


# --- who may use it -------------------------------------------------------------------------------

def _calls(client, report_id):
    return {
        "list": client.get("/api/reports"),
        "preview": client.get("/api/reports/preview"),
        "detail": client.get(f"/api/reports/{report_id}"),
        "file": client.get(f"/api/reports/{report_id}/files/range_report.csv"),
        "generate": client.post("/api/reports", json={"kind": "range"}),
    }


def test_role_matrix(client, reportenv):
    login(client, "oviya")
    rid = generate(client)["id"]
    for name in ALLOWED:
        login(client, name)
        assert {k: r.status_code for k, r in _calls(client, rid).items()} == {
            "list": 200, "preview": 200, "detail": 200, "file": 200, "generate": 201}
    before = tree(reportenv)
    for name in REFUSED:
        login(client, name)
        for what, r in _calls(client, rid).items():
            assert r.status_code == 403, what
            assert r.json() == {"detail": "your role cannot use reports"}, what
    assert tree(reportenv) == before


def test_signed_out_is_refused(client, reportenv):
    assert {r.status_code for r in _calls(client, "x").values()} == {401}
    assert tree(reportenv) == []


def test_generate_and_download_need_the_session_token(client, reportenv):
    login(client, "oviya")
    rid = generate(client)["id"]
    before = tree(reportenv)
    client.headers["X-Vanam-Token"] = "wrong"
    calls = _calls(client, rid)
    assert calls["generate"].status_code == calls["file"].status_code == 403
    assert calls["file"].json() == {"detail": "forbidden"}
    assert tree(reportenv) == before


# --- preview --------------------------------------------------------------------------------------

def test_preview_counts_detection_events_and_leaves_no_file(client, reportenv):
    login(client, "oviya")
    out = client.get("/api/reports/preview").json()
    assert out["kind"] == "range"
    assert {(r["camera"], r["section"], r["label"], r["source"], r["count"])
            for r in out["rows"]} == {
        ("C1", "detection events by label", "deer", "human", 1),
        ("C1", "person/vehicle events", "person", "-", 1),
        ("C1", "events with no label", "-", "machine", 1)}
    assert (out["archived"], out["restored"], out["gap_seconds"]) == (0, 0, 300)
    assert out["models"] == [{"run": 1, "models": "detector MegaDetector MDV6-apa-rtdetr-e",
                              "mock": False}]
    assert tree(reportenv) == []


def test_unacknowledged_partial_import_is_named_not_counted(client, reportenv):
    login(client, "oviya")
    out = client.get("/api/reports/preview").json()
    assert "gaur" not in {r["label"] for r in out["rows"]}
    note = [c for c in out["checklist"] if "import 2 (card 2)" in c]
    assert len(note) == 1 and "not acknowledged" in note[0] and "1 event" in note[0]
    acknowledge_batch(reportenv, 2, 2, "t")
    out = client.get("/api/reports/preview").json()
    assert "gaur" in {r["label"] for r in out["rows"]}
    assert any("import 2 (card 2) was acknowledged as partial" in c for c in out["checklist"])


@pytest.mark.parametrize("call", [
    lambda c: c.get("/api/reports/preview"),
    lambda c: c.post("/api/reports", json={"kind": "range"}),
    lambda c: c.post("/api/reports", json={"kind": "camtrap"})])
def test_mock_analysis_is_refused_and_leaves_nothing(client, reportenv, call):
    reportenv.conn.execute("UPDATE model_run SET is_mock=1")
    login(client, "asha")
    r = call(client)
    assert r.status_code == 409
    assert r.json()["detail"].startswith("refusing to export: analysis used")
    assert tree(reportenv) == []
    assert client.get("/api/reports").json() == {"reports": []}


def test_nothing_to_report_yet(project):
    add_user(project, "oviya", "range_officer", "oviya-password-1")
    client = make_client(project, with_import_worker=False)
    login(client, "oviya")
    assert client.get("/api/reports").json() == {"reports": []}
    r = client.get("/api/reports/preview")
    assert (r.status_code, r.json()["detail"]) == (
        409, "no grouping run; run 'vanam group' first")


# --- generate, list, open -------------------------------------------------------------------------

def test_generate_lists_and_opens_the_same_report(client, reportenv):
    login(client, "oviya")
    preview = client.get("/api/reports/preview").json()
    made = generate(client)
    assert made["by"] == "oviya" and made["kind"] == "range"
    assert [f["name"] for f in made["files"]] == ["range_report.html", "range_report.csv"]
    assert {k: made[k] for k in preview} == preview
    assert client.get(f"/api/reports/{made['id']}").json() == made
    listed = client.get("/api/reports").json()["reports"]
    assert [r["id"] for r in listed] == [made["id"]]
    assert listed[0]["checklist_count"] == len(made["checklist"]) == 1
    assert (reports_dir(reportenv) / made["id"] / "range_report.csv").is_file()
    row = reportenv.conn.execute(
        "SELECT actor, after_json FROM audit_log WHERE action='report_generated'").fetchall()
    assert len(row) == 1 and row[0]["actor"] == "web:oviya"
    assert json.loads(row[0]["after_json"]) == {"id": made["id"], "kind": "range"}


def test_a_saved_report_does_not_change_when_the_data_does(client, reportenv):
    login(client, "oviya")
    made = generate(client)
    record_review(reportenv, 1, "mark_empty", user_id=1)
    assert client.get(f"/api/reports/{made['id']}").json() == made
    assert client.get("/api/reports/preview").json()["rows"] != made["rows"]


def test_newest_first(client):
    login(client, "oviya")
    ids = [generate(client)["id"] for _ in range(3)]
    assert len(set(ids)) == 3
    created = [r["created_at"] for r in client.get("/api/reports").json()["reports"]]
    assert created == sorted(created, reverse=True) and len(created) == 3


def test_camtrap_package(client):
    login(client, "oviya")
    made = generate(client, "camtrap")
    assert [f["name"] for f in made["files"]] == [
        "datapackage.json", "deployments.csv", "media.csv", "observations.csv"]
    assert made["tables"]["deployments"] == 1
    assert made["tables"]["media"] == 2       # import 2 is left out
    assert made["validation_errors"] == [] and made["valid"] is True
    assert any("import 2" in c for c in made["checklist"])


def test_camtrap_that_does_not_validate_says_so(client, reportenv):
    reportenv.conn.execute("UPDATE camera SET lat=NULL, lon=NULL")
    login(client, "oviya")
    made = generate(client, "camtrap")
    assert made["valid"] is False and made["validation_errors"]
    assert client.get("/api/reports").json()["reports"][0]["valid"] is False


# --- download -------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind,name,ctype", [
    ("range", "range_report.csv", "text/csv; charset=utf-8"),
    ("range", "range_report.html", "text/html; charset=utf-8"),
    ("camtrap", "datapackage.json", "application/json"),
    ("camtrap", "media.csv", "text/csv; charset=utf-8")])
def test_download(client, reportenv, kind, name, ctype):
    login(client, "oviya")
    rid = generate(client, kind)["id"]
    r = client.get(f"/api/reports/{rid}/files/{name}")
    assert r.status_code == 200
    assert r.headers["content-type"] == ctype
    assert r.headers["content-disposition"] == f'attachment; filename="{rid}_{name}"'
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in r.headers["cache-control"]
    assert r.content == (reports_dir(reportenv) / rid / name).read_bytes()
    if name == "range_report.csv":
        assert FOOTER in [row[0] for row in csv.reader(io.StringIO(r.text)) if row]


# --- nothing outside the reports folder -----------------------------------------------------------

@pytest.mark.parametrize("path", [
    "..%2F..%2Fvanam.toml", "..%5C..", "%2e%2e", "C:%5CWindows", "range",
    "range-20260101T000000-000000", "range-20260101T000000-00000g",
    "range-20260101T000000-000000%0A"])
def test_ids_that_are_not_ours_do_not_exist(client, path):
    login(client, "oviya")
    generate(client)
    for url in (f"/api/reports/{path}", f"/api/reports/{path}/files/range_report.csv"):
        assert client.get(url).status_code == 404, url


@pytest.mark.parametrize("name", [
    "about.json", "vanam.sqlite", "..%2Fabout.json", "..%2F..%2F..%2Fvanam.toml", "..%5Cx",
    "range_report.csv%00", "range_report.csv:stream", "RANGE_REPORT.CSV.", "media.csv"])
def test_only_the_reports_own_files_are_served(client, name):
    login(client, "oviya")
    rid = generate(client)["id"]
    assert client.get(f"/api/reports/{rid}/files/{name}").status_code == 404


def test_the_caller_cannot_choose_a_path(client, reportenv, tmp_path):
    login(client, "oviya")
    away = tmp_path / "away"
    r = client.post("/api/reports", json={"kind": "range", "out_dir": str(away), "id": "x"})
    assert r.status_code == 422 and not away.exists() and tree(reportenv) == []
    assert client.post("/api/reports", json={"kind": "../x"}).status_code == 422


def _link(link, target):
    if sys.platform == "win32":  # a junction needs no special rights
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                       capture_output=True, check=True)
    else:
        link.symlink_to(target, target_is_directory=True)


def test_a_linked_reports_folder_is_refused(client, reportenv, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    _link(reports_dir(reportenv), outside)
    login(client, "oviya")
    for r in (client.get("/api/reports/preview"), client.get("/api/reports"),
              client.post("/api/reports", json={"kind": "range"})):
        assert (r.status_code, r.json()["detail"]) == (409, "the reports folder is a link")
    assert list(outside.iterdir()) == []


def test_a_linked_report_is_not_served(client, reportenv, tmp_path):
    login(client, "oviya")
    rid = generate(client)["id"]
    outside = tmp_path / "outside"
    (reports_dir(reportenv) / rid).rename(outside)
    _link(reports_dir(reportenv) / rid, outside)
    assert client.get(f"/api/reports/{rid}").status_code == 404
    assert client.get(f"/api/reports/{rid}/files/range_report.csv").status_code == 404
    assert client.get("/api/reports").json() == {"reports": []}


def test_damaged_and_unfinished_folders_are_skipped(client, reportenv):
    login(client, "oviya")
    rid = generate(client)["id"]
    root = reports_dir(reportenv)
    for n, about in enumerate((None, "{", "[]", '{"kind": "range"}')):
        folder = root / f"range-20260101T000000-00000{n}"
        shutil.copytree(root / rid, folder)
        (folder / "about.json").unlink()
        if about is not None:
            (folder / "about.json").write_text(about, encoding="utf-8")
        assert client.get(f"/api/reports/{folder.name}").status_code == 404
    assert [r["id"] for r in client.get("/api/reports").json()["reports"]] == [rid]


def test_a_folder_vanam_did_not_name_is_not_a_report(client, reportenv):
    login(client, "oviya")
    rid = generate(client)["id"]
    root = reports_dir(reportenv)
    for name in ("range-copy", "range", f"{rid}-copy"):
        shutil.copytree(root / rid, root / name)
        assert client.get(f"/api/reports/{name}").status_code == 404
    assert [r["id"] for r in client.get("/api/reports").json()["reports"]] == [rid]


def test_a_failure_half_way_leaves_nothing(client, reportenv, monkeypatch):
    from vanam.web.api import reports

    def broken(project, out_dir):
        (out_dir / "range_report.csv").write_text("half", encoding="utf-8")
        raise OSError("disk full")
    monkeypatch.setattr(reports, "export_report", broken)
    login(client, "oviya")
    assert client.post("/api/reports", json={"kind": "range"}).status_code == 500
    assert tree(reportenv) == []
    assert reportenv.conn.execute(
        "SELECT count(*) FROM audit_log WHERE action='report_generated'").fetchone()[0] == 0


def test_stock_taxonomy_labels_show_their_common_name():
    from vanam.web.api.reports import _shown_label

    tiger = "e1c6c5b2-b808-4d50-bf01-90aa46f964c2;mammalia;carnivora;felidae;panthera;tigris;tiger"
    assert _shown_label(tiger) == "tiger"
    assert _shown_label("f1856211-cfb7-4a5b-9158-c0f72fd09ee6;;;;;;blank") == "blank"
    assert _shown_label("deer") == "deer"
