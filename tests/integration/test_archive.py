"""Gate G5 (docs/CONTEXT.md): auto-archive safety, reversibility, audit sampling."""
from __future__ import annotations

import json

import pytest
from test_grouping import add_capture, add_detection, q, scalar, ts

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
    find_calibration,
    plan_archive,
    restore_event,
)
from vanam.config import load_config
from vanam.events.grouping import group_events


@pytest.fixture
def aproject(project):
    """A grouped project with placeholder thresholds accepted but archive NOT enabled."""
    global _empty_run
    _empty_run = None  # per-test database: any cached model_run id belongs to another DB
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


def enable_archive(aproject):
    toml = aproject.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "enabled = false", "enabled = true"), encoding="utf-8")
    aproject.config = load_config(aproject.root)


def write_calibration(aproject, threshold=0.1):
    cal_dir = aproject.root / "calibration" / "2026-01"
    cal_dir.mkdir(parents=True, exist_ok=True)
    (cal_dir / "calibration.json").write_text(json.dumps(
        {"calibration_id": "2026-01", "empty_max_conf": threshold}), encoding="utf-8")


def reviewer_id(aproject):
    return scalar(aproject, "SELECT id FROM app_user WHERE name='reviewer'")


_empty_run = None


def add_analyzed_empty(aproject, capture_id):
    """The frame row analyze.py writes for a still image the model saw and found empty,
    plus its frame_analysis row."""
    global _empty_run
    media_id = scalar(aproject, "SELECT media_id FROM capture WHERE id=?", capture_id)
    with aproject.conn:
        if _empty_run is None:
            cur = aproject.conn.execute(
                "INSERT INTO model_run(started_at, finished_at, adapter, detector_json, "
                "params_json, is_mock) VALUES ('2026-01-01T00:00:00+00:00', "
                "'2026-01-01T00:01:00+00:00', 'mock', '{}', '{}', 1)")
            _empty_run = cur.lastrowid
        cur = aproject.conn.execute(
            "INSERT INTO frame(media_id, frame_index, t_offset_s, extract_rule, "
            "frame_relpath) SELECT ?, NULL, NULL, 'still', NULL WHERE NOT EXISTS "
            "(SELECT 1 FROM frame WHERE media_id=? AND frame_index IS NULL)",
            (media_id, media_id))
        frame_id = cur.lastrowid
        aproject.conn.execute(
            "INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, at) "
            "VALUES (?, ?, 'detect', 'done', '2026-01-01T00:00:30+00:00')",
            (frame_id, _empty_run))
    return frame_id


def test_apply_refuses_without_calibration_even_if_enabled(aproject):
    enable_archive(aproject)
    add_capture(aproject, utc=ts(0))
    group_events(aproject)
    with pytest.raises(ArchiveError, match="no calibration file"):
        apply_archive(aproject)
    # And nothing was archived as a side effect.
    assert scalar(aproject, "SELECT count(*) FROM event WHERE review_state='archived_auto'") == 0


def test_apply_refuses_when_not_enabled_even_with_calibration(aproject):
    write_calibration(aproject)
    add_capture(aproject, utc=ts(0))
    group_events(aproject)
    assert aproject.config.archive_enabled is False  # safety default
    with pytest.raises(ArchiveError, match="disabled"):
        apply_archive(aproject)
    assert scalar(aproject, "SELECT count(*) FROM event WHERE review_state='archived_auto'") == 0


def test_archive_empty_complete_pending_event(aproject):
    enable_archive(aproject)
    write_calibration(aproject, threshold=0.05)
    empty_cap = add_capture(aproject, utc=ts(0))            # model saw it, found nothing
    add_analyzed_empty(aproject, empty_cap)
    low_cap = add_capture(aproject, utc=ts(600))            # below threshold only
    add_detection(aproject, low_cap, "animal", 0.04)
    hit_cap = add_capture(aproject, utc=ts(1200))           # above threshold
    add_detection(aproject, hit_cap, "animal", 0.5)
    group_events(aproject)

    plan = plan_archive(aproject)
    assert len(plan.events) == 2  # the two empty/below-threshold events
    assert scalar(aproject, "SELECT count(*) FROM event WHERE review_state='archived_auto'") == 0

    applied = apply_archive(aproject)
    assert applied.events == plan.events
    states = q(aproject, "SELECT review_state FROM event ORDER BY id")
    assert [s[0] for s in states] == ["archived_auto", "archived_auto", "pending"]
    assert scalar(aproject, "SELECT count(*) FROM archive_decision") == 2
    row = q(aproject, "SELECT calibration_id, threshold FROM archive_decision LIMIT 1")[0]
    assert row[0] == "2026-01" and row[1] == pytest.approx(0.05)  # calibration wins (D-039)
    assert scalar(
        aproject, "SELECT count(*) FROM audit_log WHERE action='auto_archive'") == 2


def test_partial_coverage_and_reviewed_events_never_archive(aproject):
    enable_archive(aproject)
    write_calibration(aproject)
    partial_cap = add_capture(aproject, utc=ts(0))
    add_analyzed_empty(aproject, partial_cap)
    cap2 = add_capture(aproject, utc=ts(600))
    add_analyzed_empty(aproject, cap2)
    group_events(aproject)
    # Event 1: pretend the model only saw some frames (D-037).
    with aproject.conn:
        aproject.conn.execute(
            "UPDATE event SET analysis_coverage='partial' WHERE id=1")
        aproject.conn.execute(
            "INSERT INTO review_action(event_id, action, user_id, at) "
            "VALUES (2, 'skip', ?, '2026-01-01T01:00:00+00:00')", (reviewer_id(aproject),))
        aproject.conn.execute("UPDATE event SET review_state='skipped' WHERE id=2")
    plan = plan_archive(aproject)
    assert plan.events == []
    assert plan.skipped_partial_coverage == 1
    assert plan.skipped_reviewed == 1
    # No frame rows to archive anyway, but guard the assertion against future changes.
    assert partial_cap is not None


def test_restore_is_one_logged_action(aproject):
    enable_archive(aproject)
    write_calibration(aproject)
    cap = add_capture(aproject, utc=ts(0))
    add_analyzed_empty(aproject, cap)
    group_events(aproject)
    apply_archive(aproject)
    assert scalar(aproject, "SELECT review_state FROM event WHERE id=1") == "archived_auto"

    restore_event(aproject, 1, user_id=reviewer_id(aproject))
    assert scalar(aproject, "SELECT review_state FROM event WHERE id=1") == "pending"
    assert scalar(aproject,
                  "SELECT count(*) FROM review_action "
                  "WHERE event_id=1 AND action='restore_from_archive'") == 1
    assert scalar(aproject,
                  "SELECT count(*) FROM archive_decision WHERE restored_at IS NOT NULL") == 1
    assert scalar(aproject,
                  "SELECT count(*) FROM audit_log WHERE action='restore_from_archive'") == 1
    # Nothing deleted: the archive_decision row itself stays.
    assert scalar(aproject, "SELECT count(*) FROM archive_decision") == 1
    # Restoring a non-archived event is an error, not a silent no-op.
    with pytest.raises(ArchiveError, match="not archived"):
        restore_event(aproject, 1, user_id=reviewer_id(aproject))


def test_archived_events_hidden_from_queue(aproject):
    enable_archive(aproject)
    write_calibration(aproject)
    add_analyzed_empty(aproject, add_capture(aproject, utc=ts(0)))
    add_detection(aproject, add_capture(aproject, utc=ts(600)), "animal", 0.9)
    group_events(aproject)
    apply_archive(aproject)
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
    for i in range(10):
        add_analyzed_empty(aproject, add_capture(aproject, utc=ts(i * 600)))
    group_events(aproject)
    apply_archive(aproject)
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


def test_find_calibration_ignores_broken_files(aproject):
    cal_dir = aproject.root / "calibration" / "junk"
    cal_dir.mkdir(parents=True)
    (cal_dir / "broken.json").write_text("{not json", encoding="utf-8")
    assert find_calibration(aproject) is None
    write_calibration(aproject, threshold=0.07)
    assert find_calibration(aproject) == ("2026-01", 0.07)
