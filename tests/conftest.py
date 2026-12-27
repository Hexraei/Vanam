from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fixtures.make_fixtures import Card, build_card

from vanam.project import Project, init_project, open_project


@pytest.fixture(autouse=True)
def _no_installed_weights(tmp_path_factory, monkeypatch):
    """CI has no weights, and a developer's installed ones must not change what a test sees."""
    monkeypatch.setenv("VANAM_WEIGHTS_DIR", str(tmp_path_factory.mktemp("no-weights") / "w"))


class SimulatedCrash(BaseException):  # noqa: N818 - mimics a killed process
    """Raised from a fault seam. BaseException so no per-file `except Exception` catches it."""


@pytest.fixture
def project(tmp_path) -> Project:
    root = init_project(tmp_path / "project", name="Test Division", mock=True)
    proj = open_project(root)
    yield proj
    proj.close()


@pytest.fixture
def card(tmp_path) -> Card:
    return build_card(tmp_path / "card_a", seed=1)


@pytest.fixture
def make_card(tmp_path):
    def _make(name: str, seed: int, n_images: int = 30) -> Card:
        return build_card(tmp_path / name, seed=seed, n_images=n_images)
    return _make


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(root: Path) -> dict[str, tuple[str, int, int]]:
    """Hash, size and mtime of every file under root (to prove the source is untouched)."""
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if p.is_file():
            st = p.stat()
            out[p.relative_to(root).as_posix()] = (sha256(p), st.st_size, st.st_mtime_ns)
    return out


@pytest.fixture
def webenv(project):
    """A project with one normal (deer) event and one protection (person) event, plus a
    ranger 'rani' and a protection user 'perumal'; returns (project, TestClient)."""
    from fixtures.web import make_client
    from test_grouping import add_capture, add_detection, ts  # tests/integration helper

    from vanam.config import load_config
    from vanam.events.fusion import fuse_events
    from vanam.events.grouping import group_events
    from vanam.timeutil import now_utc
    from vanam.users import add_user

    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 300").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    with project.conn:
        project.conn.execute(
            "INSERT INTO import_batch(started_at, finished_at, source_label, status) "
            "VALUES (?, ?, 'test', 'complete')", (now_utc(), now_utc()))
        project.conn.execute("INSERT INTO camera(code, name) VALUES ('C1', 'Cam One')")
    add_user(project, "rani", "ranger", "rani-password-1")
    add_user(project, "perumal", "protection", "perumal-password-1")
    # A normal event with a suggestion, and a protection event.
    cap1 = add_capture(project, utc=ts(0))
    add_detection(project, cap1, "animal", 0.9, labels=[("deer", 0.9)])
    cap2 = add_capture(project, utc=ts(3600))
    add_detection(project, cap2, "person", 0.8)
    run_id = group_events(project).run_id
    fuse_events(project, run_id)
    # The suggestions above are mock output. Rangers only get photos a real model has checked
    # (D-065), so every frame also has a finished pass by a real run that found nothing more.
    with project.conn:
        real = project.conn.execute(
            "INSERT INTO model_run(started_at, finished_at, adapter, detector_json, params_json, "
            "is_mock) VALUES (?, ?, 'stock', '{}', '{}', 0)", (now_utc(), now_utc())).lastrowid
        project.conn.execute(
            "INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, at) "
            "SELECT id, ?, 'detect', 'done', ? FROM frame", (real, now_utc()))
    client = make_client(project)
    return project, client
