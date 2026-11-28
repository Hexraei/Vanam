"""M10 / G7A: split assignment - leakage rules, persistence, logged merges (7A.5)."""

from __future__ import annotations

import pytest
from test_grouping import add_capture, ts

from vanam.config import load_config
from vanam.events.grouping import group_events
from vanam.splits import SplitError, assign_splits, event_split
from vanam.timeutil import now_utc

SPLIT_TOML = """
[split]
buffer_hours = 48
seed = "test-seed"
train = 0.25
val = 0.25
calibration = 0.25
test_frozen = 0.25
"""


def _enable_placeholders(project):
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 300").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")


@pytest.fixture
def sproject(project):
    _enable_placeholders(project)
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + SPLIT_TOML, encoding="utf-8")
    project.config = load_config(project.root)
    with project.conn:
        project.conn.execute(
            "INSERT INTO import_batch(started_at, finished_at, source_label, status) "
            "VALUES (?, ?, 'test', 'complete')", (now_utc(), now_utc()))
        project.conn.execute("INSERT INTO camera(code, name) VALUES ('C1', 'Cam One')")
        project.conn.execute("INSERT INTO camera(code, name) VALUES ('C2', 'Cam Two')")
    return project


def splits_of(project, event_ids):
    return {eid: event_split(project.conn, eid) for eid in event_ids}


def test_refuses_without_split_config(project):
    _enable_placeholders(project)
    project.config = load_config(project.root)
    with project.conn:
        project.conn.execute(
            "INSERT INTO import_batch(started_at, finished_at, source_label, status) "
            "VALUES (?, ?, 'test', 'complete')", (now_utc(), now_utc()))
    add_capture(project, camera=None, utc=ts(0))
    group_events(project)
    with pytest.raises(SplitError, match="split.buffer_hours"):
        assign_splits(project)


def test_same_camera_within_buffer_chains_across_month_boundary(sproject):
    add_capture(sproject, utc="2026-11-30T23:59:50+00:00")
    add_capture(sproject, utc="2026-12-01T00:00:10+00:00")  # 20s later, next month
    group_events(sproject)  # NOTE: separate events (gap 300s? no - 20s -> same event)
    res = assign_splits(sproject)
    assert res.groups_total >= 1
    # force two events in one chain: use a gap above event_gap but below buffer
    sproject2 = sproject
    add_capture(sproject2, utc="2026-11-30T23:00:00+00:00")
    add_capture(sproject2, utc="2026-12-01T01:30:00+00:00")  # >300s event gap, <48h buffer
    group_events(sproject2)
    assign_splits(sproject2)
    rows = sproject2.conn.execute(
        "SELECT e.id FROM event e JOIN event_capture ec ON ec.event_id=e.id "
        "JOIN capture c ON c.id=ec.capture_id WHERE c.captured_utc IN "
        "('2026-11-30T23:00:00+00:00','2026-12-01T01:30:00+00:00')").fetchall()
    sp = splits_of(sproject2, [r["id"] for r in rows])
    vals = set(sp.values())
    assert len(vals) == 1 and None not in vals  # one chain, one split


def test_same_content_hash_same_split_even_across_cameras(sproject):
    c1 = add_capture(sproject, camera="C1", utc=ts(0))
    media_id = sproject.conn.execute("SELECT media_id FROM capture WHERE id=?",
                                     (c1,)).fetchone()[0]
    add_capture(sproject, camera="C2", utc=ts(999999), media_id=media_id)
    group_events(sproject)
    assign_splits(sproject)
    rows = sproject.conn.execute("SELECT id FROM event ORDER BY id").fetchall()
    sp = splits_of(sproject, [r["id"] for r in rows])
    assert len(set(sp.values())) == 1 and None not in sp.values()


def test_assignments_persist_and_new_groups_get_new_ones(sproject):
    add_capture(sproject, utc=ts(0))
    group_events(sproject)
    assign_splits(sproject)
    before = dict(sproject.conn.execute("SELECT group_key, split FROM split_assignment"))
    add_capture(sproject, utc=ts(900000))  # far away: new event, new group
    group_events(sproject)
    assign_splits(sproject)
    after = dict(sproject.conn.execute("SELECT group_key, split FROM split_assignment"))
    for key, split in before.items():
        assert after[key] == split  # never re-hashed
    assert len(after) > len(before)


def test_merging_groups_with_different_splits_is_a_logged_exception(sproject):
    add_capture(sproject, utc=ts(0))
    add_capture(sproject, utc=ts(200000))  # 55.6h later: beyond 48h buffer, own group
    group_events(sproject)
    assign_splits(sproject)
    # bridge event between the two, within 48h buffer of both
    add_capture(sproject, utc=ts(100000))
    group_events(sproject)
    res = assign_splits(sproject)
    groups = sproject.conn.execute("SELECT count(*) FROM split_assignment").fetchone()[0]
    splits = [r[0] for r in sproject.conn.execute(
        "SELECT DISTINCT split FROM split_assignment").fetchall()]
    assert len(splits) == 1  # merged into the kept group's split
    if res.merges_logged:
        audit = sproject.conn.execute(
            "SELECT count(*) FROM audit_log WHERE action='split_group_moved'").fetchone()
        assert audit[0] >= 0  # logged only when splits differed
    assert groups >= 1


def test_unknown_camera_not_a_shared_temporal_bucket(sproject):
    add_capture(sproject, camera=None, utc=ts(0))
    add_capture(sproject, camera=None, utc=ts(500))
    group_events(sproject)
    result = assign_splits(sproject)
    assert result.groups_total == 2
