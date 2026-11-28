"""Gate G5 (docs/CONTEXT.md): auto-archive safety, reversibility, audit sampling.

Adversarial cases (D-041): forged, stale or unparseable calibration files refuse; mock runs
never archive; an older run's complete coverage never justifies archiving under a newer run;
zero detections without a finished analysis is not empty.
"""
from __future__ import annotations

import json
import time

import pytest
from test_grouping import add_capture, add_detection, q, scalar, ts  # noqa: E402

from vanam.archive.audit_sample import (
    AuditError,
    audit_report,
    draw_sample,
    record_result,
    wilson_interval,
)
from vanam.archive.policy import (
    ArchiveError,
    apply_archive,
    load_calibration,
    plan_archive,
    restore_event,
)
from vanam.config import load_config
from vanam.events.grouping import group_events

DETECTOR = {"role": "detector", "name": "MegaDetector", "version": "MDV6-apa-rtdetr-e",
            "label_set_id": None, "weights_sha256": ["abc"], "license": "Apache-2.0",
            "use_restriction": None, "source_url": "zenodo"}


@pytest.fixture
def aproject(project):
    """A grouped project with placeholder thresholds accepted but archive NOT enabled."""
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 300").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    with project.conn:
        project.conn.execute(
            "INSERT INTO import_batch(started_at, finished_at, source_label, status) "
            "VALUES (?, ?, 'test', 'complete')", ("2026-01-01T00:00:00+00:00",
                                                 "2026-01-01T00:00:01+00:00"))
        project.conn.execute("INSERT INTO camera(code, name) VALUES ('C1', 'Cam One')")
        project.conn.execute(
            "INSERT INTO app_user(name, role, password_hash, created_at) "
            "VALUES ('reviewer', 'range_officer', 'x', '2026-01-01T00:00:00+00:00')")
    return project


def make_run(aproject, *, detector=None, mock=False, finished=True):
    """A model_run row; detector_json mirrors what analyze() writes from ComponentInfo."""
    info = detector if detector is not None else DETECTOR
    with aproject.conn:
        cur = aproject.conn.execute(
            "INSERT INTO model_run(started_at, finished_at, adapter, detector_json, "
            "params_json, is_mock) VALUES ('2026-01-01T00:00:00+00:00', ?, ?, ?, '{}', ?)",
            ("2026-01-01T00:01:00+00:00" if finished else None,
             "mock" if mock else "stock", json.dumps(info, sort_keys=True), 1 if mock else 0))
        return cur.lastrowid


def add_analyzed_empty(aproject, capture_id, run_id):
    """The frame rows analyze() writes for a still the model saw and found empty."""
    media_id = scalar(aproject, "SELECT media_id FROM capture WHERE id=?", capture_id)
    with aproject.conn:
        cur = aproject.conn.execute(
            "INSERT INTO frame(media_id, frame_index, t_offset_s, extract_rule, "
            "frame_relpath) SELECT ?, NULL, NULL, 'still', NULL WHERE NOT EXISTS "
            "(SELECT 1 FROM frame WHERE media_id=? AND frame_index IS NULL)",
            (media_id, media_id))
        frame_id = cur.lastrowid
        aproject.conn.execute(
            "INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, at) "
            "VALUES (?, ?, 'detect', 'done', '2026-01-01T00:00:30+00:00')",
            (frame_id, run_id))
    return frame_id


def enable_archive(aproject):
    toml = aproject.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "enabled = false", "enabled = true"), encoding="utf-8")
    aproject.config = load_config(aproject.root)


def write_calibration(aproject, *, threshold=0.1, model_name="MegaDetector",
                      model_version="MDV6-apa-rtdetr-e", name="calibration.json",
                      mtime_offset=0.0, **overrides):
    data = {"calibration_id": "2026-01", "empty_max_conf": threshold,
            "model_name": model_name, "model_version": model_version,
            "approved_by": "range-officer-example", "approved_at": "2026-01-15T10:00:00+05:30",
            "split": "calibration", "sample": {"size": 200, "misses": 3}}
    data.update(overrides)
    cal_dir = aproject.root / "calibration" / "2026-01"
    cal_dir.mkdir(parents=True, exist_ok=True)
    path = cal_dir / name
    path.write_text(json.dumps(data), encoding="utf-8")
    if mtime_offset:
        mtime = time.time() + mtime_offset
        import os
        os.utime(path, (mtime, mtime))
    return path


def reviewer_id(aproject):
    return scalar(aproject, "SELECT id FROM app_user WHERE name='reviewer'")


def setup_archivable(aproject, n=1, *, run=None, with_detections=False):
    """n empty, fully analyzed, grouped events under one stock run."""
    run = run or make_run(aproject)
    for i in range(n):
        cap = add_capture(aproject, utc=ts(i * 600))
        if with_detections and i == n - 1:
            add_detection(aproject, cap, "animal", 0.04, model_run_id=run)
            # detection row alone does not mark the frame analyzed for the run
            frame = scalar(aproject,
                           "SELECT f.id FROM frame f JOIN capture c ON c.media_id=f.media_id "
                           "WHERE c.id=?", cap)
            with aproject.conn:
                aproject.conn.execute(
                    "INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, at) "
                    "VALUES (?, ?, 'detect', 'done', '2026-01-01T00:00:30+00:00')",
                    (frame, run))
        else:
            add_analyzed_empty(aproject, cap, run)
    group_events(aproject)
    return run


# --- calibration file validation -----------------------------------------------------------

def test_apply_refuses_without_calibration_even_if_enabled(aproject):
    enable_archive(aproject)
    run = make_run(aproject)
    add_analyzed_empty(aproject, add_capture(aproject, utc=ts(0)), run)
    group_events(aproject)
    with pytest.raises(ArchiveError, match="no calibration file"):
        apply_archive(aproject, actor="user:officer")
    assert scalar(aproject, "SELECT count(*) FROM event WHERE review_state='archived_auto'") == 0


def test_forged_calibration_missing_provenance_refuses(aproject):
    enable_archive(aproject)
    path = write_calibration(aproject)
    path.write_text(json.dumps({"calibration_id": "x", "empty_max_conf": 0.1}),
                    encoding="utf-8")  # no approver, no model, no split, no sample
    setup_archivable(aproject)
    with pytest.raises(ArchiveError, match="failed validation"):
        apply_archive(aproject, actor="user:officer")
    assert scalar(aproject, "SELECT count(*) FROM event WHERE review_state='archived_auto'") == 0


def test_unparseable_newest_file_refuses_instead_of_falling_back(aproject):
    enable_archive(aproject)
    write_calibration(aproject)  # valid, older
    broken = aproject.root / "calibration" / "2026-01" / "zz_newest.json"
    broken.write_text("{not json", encoding="utf-8")
    setup_archivable(aproject)
    with pytest.raises(ArchiveError, match="not parseable"):
        apply_archive(aproject, actor="user:officer")


@pytest.mark.parametrize("override,match", [
    ({"split": "test_frozen"}, "split must be"),
    ({"empty_max_conf": "high"}, "empty_max_conf"),
    ({"empty_max_conf": 1.5}, "empty_max_conf"),
    ({"approved_at": "not-a-date"}, "approved_at"),
    ({"sample": {"size": 0, "misses": 0}}, "sample.size"),
    ({"sample": {"size": 10, "misses": 11}}, "exceeds"),
    ({"model_version": ""}, "model_version"),
])
def test_invalid_calibration_fields_refuse(aproject, override, match):
    write_calibration(aproject, **override)
    with pytest.raises(ArchiveError, match=match):
        load_calibration(aproject)


def test_stale_calibration_for_other_model_archives_nothing(aproject):
    enable_archive(aproject)
    write_calibration(aproject, model_version="MDV6-apa-rtdetr-c")  # older sibling variant
    setup_archivable(aproject)
    plan = plan_archive(aproject)
    assert plan.events == [] and plan.skipped_model_mismatch == 1
    apply_archive(aproject, actor="user:officer")
    assert scalar(aproject, "SELECT count(*) FROM event WHERE review_state='archived_auto'") == 0


# --- run coherence --------------------------------------------------------------------------

def test_mock_run_never_archives_even_with_file_and_enabled(aproject):
    enable_archive(aproject)
    write_calibration(aproject, model_name="mock-detector", model_version="1")
    mock_detector = dict(DETECTOR, name="mock-detector", version="1")
    run = make_run(aproject, detector=mock_detector, mock=True)
    add_analyzed_empty(aproject, add_capture(aproject, utc=ts(0)), run)
    group_events(aproject)
    with pytest.raises(ArchiveError, match="MOCK"):
        apply_archive(aproject, actor="user:officer")
    assert scalar(aproject, "SELECT count(*) FROM event WHERE review_state='archived_auto'") == 0


def test_no_finished_run_refuses(aproject):
    enable_archive(aproject)
    write_calibration(aproject)
    add_capture(aproject, utc=ts(0))
    group_events(aproject)
    with pytest.raises(ArchiveError, match="no finished model run"):
        apply_archive(aproject, actor="user:officer")


def test_older_coverage_does_not_justify_archive_under_newer_run(aproject):
    enable_archive(aproject)
    write_calibration(aproject)
    old_run = make_run(aproject)
    cap = add_capture(aproject, utc=ts(0))
    add_analyzed_empty(aproject, cap, old_run)
    group_events(aproject)
    # Event was analyzed and fused under old_run; then a newer run finishes (re-analysis).
    with aproject.conn:
        aproject.conn.execute(
            "UPDATE event SET analysis_coverage='complete' WHERE id=1")
    make_run(aproject)  # newer finished run, has NOT analyzed this event's frames
    plan = plan_archive(aproject)
    assert plan.events == [] and plan.skipped_stale_run == 1


def test_zero_detections_without_analysis_is_not_empty(aproject):
    enable_archive(aproject)
    write_calibration(aproject)
    make_run(aproject)
    cap = add_capture(aproject, utc=ts(0))
    # Frame row exists but the run never analyzed it: no frame_analysis row.
    media_id = scalar(aproject, "SELECT media_id FROM capture WHERE id=?", cap)
    with aproject.conn:
        aproject.conn.execute(
            "INSERT INTO frame(media_id, frame_index) VALUES (?, NULL)", (media_id,))
    group_events(aproject)
    plan = plan_archive(aproject)
    assert plan.events == []


# --- happy path, restore, queue, sampling ----------------------------------------------------

def test_apply_refuses_when_not_enabled_even_with_calibration(aproject):
    write_calibration(aproject)
    setup_archivable(aproject)
    assert aproject.config.archive_enabled is False  # safety default
    with pytest.raises(ArchiveError, match="disabled"):
        apply_archive(aproject, actor="user:officer")
    assert scalar(aproject, "SELECT count(*) FROM event WHERE review_state='archived_auto'") == 0


def test_archive_empty_complete_pending_event(aproject):
    enable_archive(aproject)
    write_calibration(aproject, threshold=0.05)
    run = make_run(aproject)
    add_analyzed_empty(aproject, add_capture(aproject, utc=ts(0)), run)
    add_analyzed_empty(aproject, add_capture(aproject, utc=ts(600)), run)
    add_analyzed_empty(aproject, add_capture(aproject, utc=ts(1200)), run)
    add_detection(aproject, 3, "animal", 0.5, model_run_id=run)  # above threshold
    group_events(aproject)

    plan = plan_archive(aproject)
    assert len(plan.events) == 2
    assert scalar(aproject, "SELECT count(*) FROM event WHERE review_state='archived_auto'") == 0

    applied = apply_archive(aproject, actor="user:officer")
    assert applied.events == plan.events
    states = q(aproject, "SELECT review_state FROM event ORDER BY id")
    assert [s[0] for s in states] == ["archived_auto", "archived_auto", "pending"]
    assert scalar(aproject, "SELECT count(*) FROM archive_decision") == 2
    row = q(aproject, "SELECT calibration_id, threshold FROM archive_decision LIMIT 1")[0]
    assert row[0] == "2026-01" and row[1] == pytest.approx(0.05)
    entries = q(aproject, "SELECT actor, after_json FROM audit_log WHERE action='auto_archive'")
    assert len(entries) == 2 and all(e[0] == "user:officer" for e in entries)
    assert "range-officer-example" in entries[0][1]  # approver recorded with the decision


def test_partial_coverage_and_reviewed_events_never_archive(aproject):
    enable_archive(aproject)
    write_calibration(aproject)
    run = make_run(aproject)
    add_analyzed_empty(aproject, add_capture(aproject, utc=ts(0)), run)
    add_analyzed_empty(aproject, add_capture(aproject, utc=ts(600)), run)
    group_events(aproject)
    with aproject.conn:
        aproject.conn.execute("UPDATE event SET analysis_coverage='partial' WHERE id=1")
        aproject.conn.execute(
            "INSERT INTO review_action(event_id, action, user_id, at) "
            "VALUES (2, 'skip', ?, '2026-01-01T01:00:00+00:00')", (reviewer_id(aproject),))
        aproject.conn.execute("UPDATE event SET review_state='skipped' WHERE id=2")
    plan = plan_archive(aproject)
    assert plan.events == []
    assert plan.skipped_partial_coverage == 1
    assert plan.skipped_reviewed == 1


def test_restore_is_one_logged_action(aproject):
    enable_archive(aproject)
    write_calibration(aproject)
    setup_archivable(aproject)
    apply_archive(aproject, actor="user:officer")
    assert scalar(aproject, "SELECT review_state FROM event WHERE id=1") == "archived_auto"

    restore_event(aproject, 1, user_id=reviewer_id(aproject), actor="user:officer")
    assert scalar(aproject, "SELECT review_state FROM event WHERE id=1") == "pending"
    assert scalar(aproject,
                  "SELECT count(*) FROM review_action "
                  "WHERE event_id=1 AND action='restore_from_archive'") == 1
    assert scalar(aproject,
                  "SELECT count(*) FROM archive_decision WHERE restored_at IS NOT NULL") == 1
    assert scalar(aproject,
                  "SELECT count(*) FROM audit_log WHERE action='restore_from_archive'") == 1
    assert scalar(aproject, "SELECT count(*) FROM archive_decision") == 1  # nothing deleted
    with pytest.raises(ArchiveError, match="not archived"):
        restore_event(aproject, 1, user_id=reviewer_id(aproject), actor="user:officer")


def test_archived_events_hidden_from_queue(aproject):
    enable_archive(aproject)
    write_calibration(aproject)
    run = make_run(aproject)
    add_analyzed_empty(aproject, add_capture(aproject, utc=ts(0)), run)
    cap2 = add_capture(aproject, utc=ts(600))
    add_analyzed_empty(aproject, cap2, run)
    add_detection(aproject, cap2, "animal", 0.9, model_run_id=run)
    group_events(aproject)
    apply_archive(aproject, actor="user:officer")
    queued = q(aproject,
               "SELECT e.id FROM event e JOIN grouping_run g ON g.id=e.grouping_run_id "
               "WHERE g.status='active' AND e.review_state='pending'")
    archived = q(aproject, "SELECT id FROM event WHERE review_state='archived_auto'")
    assert len(archived) == 1
    assert all(row[0] not in [r[0] for r in archived] for row in queued)
    assert len(queued) == 1


def test_audit_sampling_math_and_results(aproject):
    enable_archive(aproject)
    write_calibration(aproject)
    setup_archivable(aproject, n=10)
    apply_archive(aproject, actor="user:officer")
    assert scalar(aproject, "SELECT count(*) FROM archive_decision") == 10

    first = draw_sample(aproject, size=4, seed=7)
    assert len(first.decision_ids) == 4
    assert len(set(first.decision_ids)) == 4
    again = draw_sample(aproject, size=4, seed=7)  # same seed, but sampled rows are excluded
    assert not set(again.decision_ids) & set(first.decision_ids)
    assert scalar(aproject,
                  "SELECT count(*) FROM archive_decision WHERE audit_sampled=1") == 8
    assert scalar(aproject,
                  "SELECT count(*) FROM audit_log WHERE action='audit_sample_drawn'") == 2

    did = first.decision_ids[0]
    record_result(aproject, did, "animal_found", user_id=reviewer_id(aproject))
    with pytest.raises(AuditError, match="one of"):
        record_result(aproject, did, "not_a_result", user_id=reviewer_id(aproject))
    with pytest.raises(AuditError, match="not in the sample"):
        record_result(aproject, 99999, "empty_confirmed", user_id=reviewer_id(aproject))

    rep = audit_report(aproject.conn)
    assert rep["sampled"] == 1 and rep["misses"] == 1
    assert rep["miss_rate_estimate"] == 1.0
    lo, hi = rep["miss_rate_ci95"]
    assert 0.0 <= lo <= 1.0 <= hi  # one miss of one: wide interval, uncertainty stated


def test_wilson_interval_bounds():
    lo, hi = wilson_interval(0, 30)  # no misses in 30: upper bound stays well above zero
    assert lo == 0.0 and 0.10 < hi < 0.13
    lo, hi = wilson_interval(15, 30)
    assert lo < 0.5 < hi
    assert wilson_interval(0, 0) == (0.0, 1.0)
