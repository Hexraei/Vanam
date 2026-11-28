"""Gate G7 (M9): range report export - wording, provenance, mock refusal, privacy."""

from __future__ import annotations

import json

import pytest
from test_grouping import add_capture, add_detection, ts

from vanam.config import load_config
from vanam.events.fusion import fuse_events
from vanam.events.grouping import group_events
from vanam.export.report import FOOTER, MULTI, ExportError, export_report
from vanam.review import record_review
from vanam.timeutil import now_utc
from vanam.users import add_user


def _nonmock_run(project, is_mock=0):
    with project.conn:
        det = json.dumps({"role": "detector", "name": "MegaDetector",
                          "version": "MDV6-apa-rtdetr-e", "label_set_id": None,
                          "weights_sha256": ["abc"], "license": "Apache-2.0",
                          "use_restriction": None,
                          "source_url": "https://zenodo.org/records/15398270"})
        cur = project.conn.execute(
            "INSERT INTO model_run(started_at, finished_at, adapter, detector_json, "
            "params_json, is_mock) VALUES (?, ?, 'stock', ?, '{}', ?)",
            (now_utc(), now_utc(), det, is_mock))
        return cur.lastrowid


@pytest.fixture
def exportenv(project):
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
    return project


def test_report_counts_labels_gap_wording_and_provenance(exportenv, tmp_path):
    run_id = _nonmock_run(exportenv)
    cap1 = add_capture(exportenv, utc=ts(0))
    add_detection(exportenv, cap1, "animal", 0.9, labels=[("deer", 0.9)],
                  model_run_id=run_id)
    cap2 = add_capture(exportenv, utc=ts(3600))
    add_detection(exportenv, cap2, "person", 0.8, model_run_id=run_id)
    cap3 = add_capture(exportenv, utc=None)  # time unknown
    add_detection(exportenv, cap3, "animal", 0.7, labels=[("gaur", 0.7)],
                  model_run_id=run_id)
    gr = group_events(exportenv).run_id
    fuse_events(exportenv, gr)
    # one human-confirmed event
    record_review(exportenv, 1, "accept", user_id=1, labels=["sambar deer"])

    res = export_report(exportenv, tmp_path / "exports")
    csv_text = res.csv_path.read_text(encoding="utf-8")
    html_text = res.html_path.read_text(encoding="utf-8")
    assert FOOTER in csv_text and FOOTER in html_text
    assert MULTI in csv_text and MULTI in html_text
    assert "sambar deer" in csv_text            # human-confirmed label
    assert "person" in csv_text                  # person/vehicle events counted
    assert "time-unknown" in csv_text
    assert "MegaDetector" in csv_text and "MDV6-apa-rtdetr-e" in csv_text
    assert "gap_seconds=300" in csv_text
    # no image content or paths in the report
    assert ".jpg" not in csv_text and "originals/" not in csv_text


def test_report_refuses_mock_runs(exportenv, tmp_path):
    run_id = _nonmock_run(exportenv, is_mock=1)
    exportenv.conn.execute("UPDATE model_run SET adapter='mock' WHERE id=?", (run_id,))
    cap1 = add_capture(exportenv, utc=ts(0))
    add_detection(exportenv, cap1, "animal", 0.9, labels=[("deer", 0.9)],
                  model_run_id=run_id)
    gr = group_events(exportenv).run_id
    fuse_events(exportenv, gr)
    with pytest.raises(ExportError, match="MOCK"):
        export_report(exportenv, tmp_path / "exports")


def test_report_refuses_when_nothing_analyzed(exportenv, tmp_path):
    add_capture(exportenv, utc=ts(0))
    group_events(exportenv)
    with pytest.raises(ExportError):
        export_report(exportenv, tmp_path / "exports")
