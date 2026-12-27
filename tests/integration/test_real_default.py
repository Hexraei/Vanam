"""Real models are the default; mock is opt-in; missing weights fail loudly (D-170)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fixtures.make_fixtures import jpeg_bytes
from fixtures.web import make_client
from typer.testing import CliRunner

from vanam import sample_data
from vanam.cli import app
from vanam.config import load_config
from vanam.models import weights as w
from vanam.project import init_project, open_project
from vanam.users import add_user

runner = CliRunner()


def run(*args):
    return runner.invoke(app, [str(a) for a in args])


@pytest.fixture(autouse=True)
def empty_weights(tmp_path, monkeypatch):
    monkeypatch.setenv("VANAM_WEIGHTS_DIR", str(tmp_path / "no-weights"))
    monkeypatch.delenv("VANAM_STOCK_DETECTOR_WEIGHTS", raising=False)
    monkeypatch.delenv("VANAM_STOCK_CLASSIFIER_DIR", raising=False)


def test_init_default_is_the_real_models(tmp_path):
    assert run("init", tmp_path / "p", "--name", "P").exit_code == 0
    cfg = load_config(tmp_path / "p")
    assert (cfg.detector, cfg.classifier) == ("stock", "stock")
    assert cfg.stock_detector_weights is None


def test_init_mock_is_opt_in_and_says_so(tmp_path):
    r = run("init", tmp_path / "p", "--name", "P", "--mock")
    assert r.exit_code == 0
    assert "MOCK" in r.output
    cfg = load_config(tmp_path / "p")
    assert (cfg.detector, cfg.classifier) == ("mock", "mock")


def test_init_without_weights_points_at_fetch(tmp_path):
    r = run("init", tmp_path / "p", "--name", "P")
    assert "vanam models fetch" in r.output


def test_analyze_without_weights_exits_1_with_the_fix(tmp_path):
    init_project(tmp_path / "p", name="P")
    r = run("-p", tmp_path / "p", "analyze")
    assert r.exit_code == 1
    assert "vanam models fetch" in r.output
    assert "MDV6-apa-rtdetr-e.pth" in r.output
    assert r.output.isascii()


def test_serve_without_weights_exits_1_and_does_not_start(tmp_path):
    init_project(tmp_path / "p", name="P")
    r = run("-p", tmp_path / "p", "serve")
    assert r.exit_code == 1
    assert "vanam models fetch" in r.output and "speciesnet" in r.output


def test_serve_with_mock_does_not_need_weights(tmp_path, monkeypatch):
    import uvicorn
    started = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: started.append(1))
    init_project(tmp_path / "p", name="P", mock=True)
    cfg_text = (tmp_path / "p" / "vanam.toml").read_text()
    (tmp_path / "p" / "vanam.toml").write_text(
        cfg_text.replace("# session_idle_minutes = 30", "session_idle_minutes = 30")
        .replace("# session_max_hours = 12", "session_max_hours = 12"))
    assert run("-p", tmp_path / "p", "serve").exit_code == 0
    assert started


def test_models_status_not_ready_exits_1(tmp_path):
    r = run("models", "status")
    assert r.exit_code == 1
    assert "NOT READY" in r.output


def test_models_status_ok_when_verified(tmp_path, monkeypatch):
    d = tmp_path / "no-weights"
    d.mkdir()
    (d / w.DETECTOR_FILE).write_bytes(b"d")
    cdir = d / w.CLASSIFIER_DIR
    cdir.mkdir()
    (cdir / w.CLASSIFIER_FILE).write_bytes(b"c")
    for name in w.CLASSIFIER_SIDE_FILES:
        (cdir / name).write_text("x")
    import hashlib
    monkeypatch.setattr(w, "DETECTOR_SHA256", hashlib.sha256(b"d").hexdigest())
    monkeypatch.setattr(w, "CLASSIFIER_SHA256", hashlib.sha256(b"c").hexdigest())
    r = run("models", "status")
    assert r.exit_code == 0, r.output
    assert r.output.count("OK") == 2


def test_models_fetch_uses_stubbed_downloads(tmp_path, monkeypatch):
    import hashlib
    blob = b"detector-bytes"
    monkeypatch.setattr(w, "DETECTOR_SHA256", hashlib.sha256(blob).hexdigest())

    class T:
        def size(self, url):
            return len(blob)

        def read(self, url, s, e):
            return blob[s:e + 1]
    monkeypatch.setattr(w, "UrlTransport", T)
    r = run("models", "fetch", "--only", "detector")
    assert r.exit_code == 0, r.output
    assert (tmp_path / "no-weights" / w.DETECTOR_FILE).read_bytes() == blob


def test_web_state_when_weights_are_missing(tmp_path):
    init_project(tmp_path / "p", name="P")
    p = open_project(tmp_path / "p")
    add_user(p, "u", "range_officer", "real-default-password-1")
    client = make_client(p, with_import_worker=False)
    r = client.post("/api/login", json={"name": "u", "password": "real-default-password-1"})
    assert r.status_code == 200, r.text
    assert client.get("/api/status").json()["models_missing"] is True
    kinds = [n["kind"] for n in client.get("/api/notices").json()]
    assert "models_missing" in kinds
    p.close()


def _mini_demo(tmp_path: Path, monkeypatch) -> Path:
    from vanam.models.mock import MockClassifier, MockDetector

    demo = tmp_path / "demo"
    for n, (folder, _code, _name, _label) in enumerate(sample_data.CARDS):
        card = demo / folder / "DCIM" / "100MEDIA"
        card.mkdir(parents=True)
        for i in range(4):
            (card / f"IMG_{i}.JPG").write_bytes(jpeg_bytes(n * 100 + i, when=datetime(
                2026, 3, 1, 18, 0, 0) + timedelta(seconds=40 * i)))
    monkeypatch.setattr(sample_data, "CARDS", sample_data.CARDS)
    scratch = tmp_path / "scratch"
    init_project(scratch, name="rec", mock=True)
    rec = sample_data.Recorder(MockDetector(), MockClassifier())
    from vanam.analyze import analyze
    from vanam.cameras import add_camera
    from vanam.ingest.run import ingest
    sp = open_project(scratch)
    sample_data._apply_demo_settings(scratch)
    sp.close()
    sp = open_project(scratch)
    for folder, code, name, label in sample_data.CARDS:
        add_camera(sp, code, name, actor="t")
        ingest(sp, demo / folder, camera=code, label=label, actor="t")
    analyze(sp, actor="t", detector=rec.as_detector(), classifier=rec.as_classifier())
    sp.close()
    doc = rec.document({})
    doc["detector"]["name"], doc["classifier"]["name"] = "MegaDetector", "SpeciesNet"
    doc["detector"]["version"], doc["classifier"]["version"] = "MDV6-apa-rtdetr-e", "4.0.3b"
    doc["source"] = "test cache"
    (demo / "cache").mkdir()
    (demo / sample_data.CACHE_FILE).write_text(json.dumps(doc), encoding="utf-8")
    return demo


def test_sample_data_loads_from_cache_without_weights_or_mock(tmp_path, monkeypatch):
    demo = _mini_demo(tmp_path, monkeypatch)
    init_project(tmp_path / "p", name="P")
    r = run("-p", tmp_path / "p", "sample-data", "load", "--demo-data", demo)
    assert r.exit_code == 1 and "--accept-placeholders" in r.output
    r = run("-p", tmp_path / "p", "sample-data", "load", "--demo-data", demo,
            "--accept-placeholders")
    assert r.exit_code == 0, r.output
    assert "cached sample results" in r.output
    p = open_project(tmp_path / "p")
    try:
        runs = p.conn.execute("SELECT adapter, is_mock, hardware_json, detector_json "
                              "FROM model_run").fetchall()
        assert len(runs) == 1
        assert (runs[0]["adapter"], runs[0]["is_mock"]) == ("stock", 0)
        assert "cached_sample" in runs[0]["hardware_json"]
        assert json.loads(runs[0]["detector_json"])["name"] == "MegaDetector"
        assert p.conn.execute("SELECT count(*) FROM event_suggestion").fetchone()[0] > 0
        add_user(p, "u", "range_officer", "real-default-password-1")
        client = make_client(p, with_import_worker=False)
        client.post("/api/login", json={"name": "u", "password": "real-default-password-1"})
        kinds = [n["kind"] for n in client.get("/api/notices").json()]
        assert "cached_sample" in kinds and "mock_run" not in kinds
        assert client.get("/api/status").json()["mock"] is False
    finally:
        p.close()
    again = run("-p", tmp_path / "p", "sample-data", "load", "--demo-data", demo)
    assert again.exit_code == 1 and "already loaded" in again.output


def test_sample_data_refuses_a_mock_project(tmp_path, monkeypatch):
    demo = _mini_demo(tmp_path, monkeypatch)
    init_project(tmp_path / "p", name="P", mock=True)
    r = run("-p", tmp_path / "p", "sample-data", "load", "--demo-data", demo,
            "--accept-placeholders")
    assert r.exit_code == 1 and "mock" in r.output


def test_shipped_cache_covers_cards_a_to_c_and_names_the_stock_models(tmp_path):
    demo = sample_data.default_demo_dir()
    doc = sample_data.read_cache(demo)
    assert doc["detector"]["name"] == "MegaDetector"
    assert doc["classifier"]["name"] == "SpeciesNet"
    assert doc["classifier"]["version"].startswith("4.0.3b")
    for folder, *_ in sample_data.CARDS:
        photos = [p for p in (demo / folder).rglob("*") if p.suffix.lower() in (".jpg", ".jpeg")]
        assert photos
        assert all(sample_data._sha(p) in doc["frames"] for p in photos)
    assert (demo / sample_data.CACHE_FILE).stat().st_size < 2_000_000


def test_shipped_cache_loads_into_a_fresh_stock_project(tmp_path):
    init_project(tmp_path / "p", name="P")
    p = open_project(tmp_path / "p")
    try:
        p, result = sample_data.load_sample(p, sample_data.default_demo_dir(), actor="t",
                                            accept_placeholders=True)
        assert result.detect_errors == result.classify_errors == 0
        names = {r[0] for r in p.conn.execute(
            "SELECT DISTINCT json_extract(classifier_json, '$.name') FROM model_run")}
        assert names == {"SpeciesNet"}
        assert p.conn.execute("SELECT count(*) FROM event_suggestion").fetchone()[0] > 0
    finally:
        p.close()
