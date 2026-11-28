"""Gate G2: clock-drift offsets: preview, explicit confirm, raw preserved, never automatic."""

from __future__ import annotations

from datetime import datetime

import pytest

from vanam.cameras import add_camera
from vanam.ingest.run import ingest
from vanam.offsets import (
    OffsetError,
    confirm_offset,
    offset_from_clock_reading,
    plan_offset,
    plan_replacement,
    suggest_offsets,
)
from vanam.users import add_user


@pytest.fixture
def setup(project, card):
    add_camera(project, "CAM-01")
    add_camera(project, "CAM-02")
    result = ingest(project, card.root, camera="CAM-01")
    user = add_user(project, "ravi", "range_officer", "correct horse battery")
    return project, result.batch_id, user


def captures(project):
    return {r["id"]: dict(r) for r in project.conn.execute("SELECT * FROM capture")}


def timed_ids(project, camera="CAM-01"):
    return {r[0] for r in project.conn.execute(
        "SELECT c.id FROM capture c JOIN camera cam ON cam.id=c.camera_id "
        "WHERE cam.code=? AND c.captured_utc IS NOT NULL", (camera,))}


def plus(iso, seconds):
    from datetime import timedelta
    return (datetime.fromisoformat(iso) + timedelta(seconds=seconds)).isoformat(
        timespec="seconds")


def test_offset_from_clock_reading():
    shows = datetime(2026, 3, 1, 17, 0, 0)
    actual = datetime(2026, 3, 1, 18, 0, 30)
    assert offset_from_clock_reading(shows, actual) == 3630


def test_plan_previews_without_changing_anything(setup):
    project, _, _ = setup
    before = captures(project)
    plan = plan_offset(project, "CAM-01", 3600)
    assert set(plan.capture_ids) == timed_ids(project)
    assert 0 < len(plan.samples) <= 6
    s = plan.samples[0]
    assert s.after_utc == plus(s.before_utc, 3600)
    assert captures(project) == before
    assert project.conn.execute("SELECT count(*) FROM clock_offset").fetchone()[0] == 0


def test_confirm_sets_corrected_time_and_keeps_raw(setup):
    project, _, user = setup
    before = captures(project)
    plan = plan_offset(project, "CAM-01", 3600)
    oid = confirm_offset(project, plan, reason="clock 1h slow, checked against phone",
                         user_id=user, actor="user:ravi")
    after = captures(project)
    for cid in plan.capture_ids:
        assert after[cid]["captured_raw"] == before[cid]["captured_raw"]
        assert after[cid]["captured_utc"] == before[cid]["captured_utc"]
        assert after[cid]["captured_corrected_utc"] == plus(before[cid]["captured_utc"], 3600)
        assert after[cid]["clock_offset_id"] == oid
    row = project.conn.execute("SELECT * FROM clock_offset WHERE id=?", (oid,)).fetchone()
    assert row["confirmed_by"] == user and row["offset_seconds"] == 3600
    assert row["reason"].startswith("clock 1h slow")
    assert project.conn.execute("SELECT count(*) FROM audit_log WHERE "
                                "action='clock_offset_confirmed'").fetchone()[0] == 1


def test_captures_without_a_time_are_never_offset(setup):
    project, _, user = setup
    victim = min(timed_ids(project))
    project.conn.execute("UPDATE capture SET captured_utc=NULL, timestamp_quality='unknown', "
                         "captured_source='none', captured_raw=NULL WHERE id=?", (victim,))
    plan = plan_offset(project, "CAM-01", 60)
    assert victim not in plan.capture_ids and plan.skipped_unknown == 1
    confirm_offset(project, plan, reason="r", user_id=user, actor="t")
    assert captures(project)[victim]["captured_corrected_utc"] is None


def test_other_cameras_are_untouched(setup, make_card):
    project, _, user = setup
    ingest(project, make_card("card_b", seed=7, n_images=4).root, camera="CAM-02")
    cam2_before = {i: captures(project)[i] for i in timed_ids(project, "CAM-02")}
    confirm_offset(project, plan_offset(project, "CAM-01", 60), reason="r", user_id=user,
                   actor="t")
    assert {i: captures(project)[i] for i in timed_ids(project, "CAM-02")} == cam2_before


def test_date_range_limits_the_offset(setup):
    project, _, _ = setup
    plan = plan_offset(project, "CAM-01", 60, applies_from="2026-03-01T12:30:00+00:00",
                       applies_to="2026-03-01T12:32:00+00:00")
    times = {captures(project)[i]["captured_utc"] for i in plan.capture_ids}
    assert times and all("2026-03-01T12:30:00+00:00" <= t <= "2026-03-01T12:32:00+00:00"
                         for t in times)
    assert len(plan.capture_ids) < len(timed_ids(project))


def test_batch_limits_the_offset(setup, make_card):
    project, batch_id, _ = setup
    other = ingest(project, make_card("card_c", seed=8, n_images=4).root, camera="CAM-01")
    plan = plan_offset(project, "CAM-01", 60, batch_id=other.batch_id)
    batches = {captures(project)[i]["batch_id"] for i in plan.capture_ids}
    assert batches == {other.batch_id}


def test_overlapping_offset_is_refused_and_replacement_supersedes(setup):
    project, _, user = setup
    first = confirm_offset(project, plan_offset(project, "CAM-01", 3600), reason="first",
                           user_id=user, actor="t")
    clash = plan_offset(project, "CAM-01", 7200)
    assert clash.conflicts == {first: len(clash.capture_ids)}
    with pytest.raises(OffsetError, match="replace"):
        confirm_offset(project, clash, reason="second", user_id=user, actor="t")

    plan = plan_replacement(project, first, 3000)
    second = confirm_offset(project, plan, reason="re-checked: 50 minutes", user_id=user,
                            actor="t")
    rows = {r["id"]: r for r in project.conn.execute("SELECT * FROM clock_offset")}
    assert rows[first]["superseded_by"] == second
    assert rows[first]["offset_seconds"] == 3600            # old row unchanged
    for c in captures(project).values():
        if c["captured_utc"]:
            assert c["clock_offset_id"] == second
            assert c["captured_corrected_utc"] == plus(c["captured_utc"], 3000)
    with pytest.raises(OffsetError, match="superseded"):
        plan_replacement(project, first, 10)


def test_confirm_refuses_a_stale_preview(setup, tmp_path):
    project, _, user = setup
    plan = plan_offset(project, "CAM-01", 60)
    extra = tmp_path / "late_card"
    (extra / "DCIM").mkdir(parents=True)
    from fixtures.make_fixtures import jpeg_bytes
    (extra / "DCIM" / "L.JPG").write_bytes(jpeg_bytes(999, when=datetime(2026, 3, 2, 6, 0)))
    ingest(project, extra, camera="CAM-01")
    with pytest.raises(OffsetError, match="preview again"):
        confirm_offset(project, plan, reason="r", user_id=user, actor="t")


def test_reason_and_a_real_user_are_required(setup):
    project, _, user = setup
    plan = plan_offset(project, "CAM-01", 60)
    with pytest.raises(OffsetError, match="reason"):
        confirm_offset(project, plan, reason="  ", user_id=user, actor="t")
    with pytest.raises(OffsetError, match="user"):
        confirm_offset(project, plan, reason="r", user_id=9999, actor="t")


def test_captures_imported_after_confirmation_are_not_corrected(setup, tmp_path):
    project, _, user = setup
    confirm_offset(project, plan_offset(project, "CAM-01", 60), reason="r", user_id=user,
                   actor="t")
    extra = tmp_path / "late_card"
    (extra / "DCIM").mkdir(parents=True)
    from fixtures.make_fixtures import jpeg_bytes
    (extra / "DCIM" / "L.JPG").write_bytes(jpeg_bytes(999, when=datetime(2026, 3, 1, 18, 5)))
    late = ingest(project, extra, camera="CAM-01")
    row = project.conn.execute("SELECT captured_corrected_utc FROM capture WHERE batch_id=?",
                               (late.batch_id,)).fetchone()
    assert row[0] is None


def test_suggest_flags_implausible_dates_and_changes_nothing(setup):
    project, _, _ = setup
    ids = sorted(timed_ids(project))[:3]
    project.conn.execute(f"UPDATE capture SET captured_utc='2000-01-01T00:00:00+00:00' "
                         f"WHERE id IN ({','.join(map(str, ids))})")
    before = captures(project)
    [s] = suggest_offsets(project)
    assert s.camera == "CAM-01" and s.implausible == 3
    assert "2000-01-01" in s.reason
    assert captures(project) == before
