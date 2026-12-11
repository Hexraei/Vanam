"""Gate G3 (grouping and fusion parts): event grouping from captures, fuse_v1 suggestions."""
from __future__ import annotations

import itertools
import uuid

import pytest

from vanam.config import load_config
from vanam.events.fusion import fuse_events
from vanam.events.grouping import GroupError, group_events
from vanam.timeutil import now_utc

GAP = 300
_seq = itertools.count(1)


def q(project, sql, *args):
    return project.conn.execute(sql, args).fetchall()


def scalar(project, sql, *args):
    return project.conn.execute(sql, args).fetchone()[0]


@pytest.fixture
def gproject(project):
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", f"event_gap_seconds = {GAP}").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    with project.conn:
        project.conn.execute(
            "INSERT INTO import_batch(started_at, finished_at, source_label, status) "
            "VALUES (?, ?, 'test', 'complete')", (now_utc(), now_utc()))
        project.conn.execute("INSERT INTO camera(code, name) VALUES ('C1', 'Cam One')")
        project.conn.execute(
            "INSERT INTO app_user(name, role, password_hash, created_at) "
            "VALUES ('reviewer', 'range_officer', 'x', ?)", (now_utc(),))
        project.conn.execute("INSERT INTO camera(code, name) VALUES ('C2', 'Cam Two')")
    return project


def add_capture(gproject, *, camera="C1", utc=None, corrected=None, kind="image",
                duration=None, media_id=None, batch_id=1):
    conn = gproject.conn
    with conn:
        if media_id is None:
            cur = conn.execute(
                "INSERT INTO media(sha256, kind, size_bytes, stored_relpath, duration_s, "
                "created_at) VALUES (?, ?, 100, ?, ?, ?)",
                (uuid.uuid4().hex, kind, f"originals/{next(_seq)}.bin", duration, now_utc()))
            media_id = cur.lastrowid
        cam_id = None if camera is None else scalar(
            gproject, "SELECT id FROM camera WHERE code=?", camera)
        cur = conn.execute(
            "INSERT INTO capture(media_id, batch_id, camera_id, original_filename, "
            "captured_utc, captured_corrected_utc, timestamp_quality, "
            "was_duplicate_content, state, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'imported', ?)",
            (media_id, batch_id, cam_id, f"F{next(_seq)}.jpg", utc, corrected,
             'unknown' if (utc or corrected) is None else 'exif', now_utc()))
        return cur.lastrowid


def add_detection(gproject, capture_id, category, conf, labels=(), model_run_id=None):
    conn = gproject.conn
    with conn:
        media_id = scalar(gproject, "SELECT media_id FROM capture WHERE id=?", capture_id)
        existing = conn.execute("SELECT id FROM frame WHERE media_id=? AND frame_index IS NULL",
                                (media_id,)).fetchone()
        if existing:
            frame_id = existing[0]
        else:
            cur = conn.execute(
                "INSERT INTO frame(media_id, frame_index) VALUES (?, ?)",
                (media_id, next(_seq)))
            frame_id = cur.lastrowid
        if model_run_id is None:
            cur = conn.execute(
                "INSERT INTO model_run(started_at, finished_at, adapter, detector_json, "
                "params_json, is_mock) VALUES (?, ?, 'mock', '{}', '{}', 1)",
                (now_utc(), now_utc()))
            model_run_id = cur.lastrowid
        cur = conn.execute(
            "INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
            "VALUES (?, ?, ?, ?, '{}')", (frame_id, model_run_id, category, conf))
        det_id = cur.lastrowid
        for rank, (label, score) in enumerate(labels, start=1):
            conn.execute(
                "INSERT INTO classification(detection_id, rank, label, score, label_set_id) "
                "VALUES (?, ?, ?, ?, 'mock-v1')", (det_id, rank, label, score))
        return det_id


T0 = "2026-01-01T00:00:00+00:00"


def ts(seconds):
    from datetime import UTC, datetime, timedelta
    base = datetime(2026, 1, 1, tzinfo=UTC)
    return (base + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def test_gap_grouping_is_deterministic(gproject):
    for secs in (0, 60, 420, 480):  # two clusters; 6-minute gap between them > 300 s
        add_capture(gproject, utc=ts(secs))
    result = group_events(gproject)
    assert result.events_created == 2 and result.captures_grouped == 4
    events = q(gproject, "SELECT * FROM event ORDER BY start_utc")
    assert events[0]["start_utc"] == ts(0) and events[0]["end_utc"] == ts(60)
    assert events[1]["start_utc"] == ts(420) and events[1]["end_utc"] == ts(480)
    # Regrouping supersedes the old run with identical events; old events stay as history.
    again = group_events(gproject)
    assert again.events_created == 2 and again.retired_events_kept == 2
    assert scalar(gproject, "SELECT count(*) FROM grouping_run WHERE status='active'") == 1
    assert scalar(gproject, "SELECT count(*) FROM event") == 4  # nothing is ever deleted
    events2 = q(gproject, "SELECT * FROM event WHERE grouping_run_id=? ORDER BY start_utc",
                again.run_id)
    assert [e["start_utc"] for e in events2] == [e["start_utc"] for e in events]


def test_gap_boundary_is_inclusive(gproject):
    add_capture(gproject, utc=ts(0))
    add_capture(gproject, utc=ts(300))  # exactly the gap: same event
    add_capture(gproject, utc=ts(601))  # 301 s later: new event
    result = group_events(gproject)
    assert result.events_created == 2
    counts = sorted(r[0] for r in q(
        gproject, "SELECT count(*) FROM event_capture GROUP BY event_id"))
    assert counts == [1, 2]


def test_corrected_time_wins_over_raw(gproject):
    _a = add_capture(gproject, utc=ts(0), corrected=ts(6000))
    _b = add_capture(gproject, utc=ts(3000), corrected=ts(6060))
    result = group_events(gproject)
    assert result.events_created == 1  # corrected times are 1 min apart


def test_unknown_times_become_singletons(gproject):
    add_capture(gproject)  # no timestamp at all
    add_capture(gproject)
    add_capture(gproject, utc=ts(0))
    result = group_events(gproject)
    assert result.events_created == 3 and result.singletons_time_unknown == 2
    unknowns = q(gproject, "SELECT * FROM event WHERE time_unknown=1")
    assert len(unknowns) == 2
    assert all(e["start_utc"] is None and e["end_utc"] is None for e in unknowns)


def test_captures_from_one_video_stay_together(gproject):
    media = add_capture(gproject, utc=ts(0), kind="video", duration=30.0)
    media_id = scalar(gproject, "SELECT media_id FROM capture WHERE id=?", media)
    add_capture(gproject, utc=ts(36000), kind="video", duration=30.0, media_id=media_id)
    result = group_events(gproject)
    assert result.events_created == 1
    event = q(gproject, "SELECT * FROM event")[0]
    assert event["end_utc"] > ts(36000)  # video duration extends the event end


def test_cameras_group_separately(gproject):
    add_capture(gproject, camera="C1", utc=ts(0))
    add_capture(gproject, camera="C2", utc=ts(60))  # close in time, different camera
    result = group_events(gproject)
    assert result.events_created == 2


def test_reviewed_run_is_frozen_and_never_rebuilt(gproject):
    add_capture(gproject, utc=ts(0))
    group_events(gproject)
    run_id = scalar(gproject, "SELECT id FROM grouping_run WHERE status='active'")
    eid = scalar(gproject, "SELECT id FROM event WHERE grouping_run_id=? LIMIT 1", run_id)
    with gproject.conn:
        gproject.conn.execute(
            "INSERT INTO review_action(event_id, action, user_id, at) "
            "VALUES (?, 'skip', 1, ?)", (eid, now_utc()))
        gproject.conn.execute("UPDATE grouping_run SET has_reviews=1 WHERE id=?", (run_id,))
    before = q(gproject, "SELECT * FROM event WHERE grouping_run_id=?", run_id)
    result = group_events(gproject)
    assert result.run_id != run_id and result.retired_events_kept == 1
    after = q(gproject, "SELECT * FROM event WHERE grouping_run_id=?", run_id)
    assert [e["id"] for e in after] == [e["id"] for e in before]  # untouched


def test_null_camera_captures_never_merge_across_batches(gproject):
    with gproject.conn:
        gproject.conn.execute(
            "INSERT INTO import_batch(started_at, finished_at, source_label, status) "
            "VALUES (?, ?, 'test2', 'complete')", (now_utc(), now_utc()))
    add_capture(gproject, camera=None, utc=ts(0), batch_id=1)
    add_capture(gproject, camera=None, utc=ts(60), batch_id=2)  # close in time, other batch
    result = group_events(gproject)
    assert result.events_created == 2  # no shared-camera assumption across batches
    assert all(e["camera_id"] is None for e in q(gproject, "SELECT * FROM event"))


def test_null_camera_captures_never_merge_even_in_one_batch(gproject):
    # A batch does not prove one camera (mixed folders, card collections), so two independent
    # media with no camera stay separate even when close in time (D-037).
    add_capture(gproject, camera=None, utc=ts(0))
    add_capture(gproject, camera=None, utc=ts(60))
    result = group_events(gproject)
    assert result.events_created == 2


def test_unknown_time_video_stays_one_singleton_event(gproject):
    cap = add_capture(gproject, kind="video", duration=30.0)
    media_id = scalar(gproject, "SELECT media_id FROM capture WHERE id=?", cap)
    add_capture(gproject, kind="video", duration=30.0, media_id=media_id)  # same clip, no time
    result = group_events(gproject)
    assert result.events_created == 1 and result.singletons_time_unknown == 1
    assert scalar(gproject, "SELECT count(*) FROM event_capture") == 2


def test_grouping_requires_gap_config(project):
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    with pytest.raises(GroupError, match="event_gap_seconds"):
        group_events(project)


def test_grouping_refuses_placeholders_by_default(project):
    # A fresh project has placeholder_thresholds_accepted = false: no silent dev thresholds.
    with pytest.raises(GroupError, match="placeholder_thresholds_accepted"):
        group_events(project)


def test_fuse_writes_ranked_suggestions_with_evidence(gproject):
    cap = add_capture(gproject, utc=ts(0))
    det = add_detection(gproject, cap, "animal", 0.9, labels=[("tiger", 0.8)])
    run_id = group_events(gproject).run_id
    fusion = fuse_events(gproject, run_id)
    assert fusion.suggestions_written == 1
    sug = q(gproject, "SELECT * FROM event_suggestion")[0]
    assert sug["label"] == "tiger" and sug["rank"] == 1
    assert abs(sug["fused_score"] - 0.72) < 1e-6
    ev = q(gproject, "SELECT * FROM event_suggestion_evidence")[0]
    assert ev["suggestion_id"] == sug["id"] and ev["detection_id"] == det


def test_fuse_scores_accumulate_across_frames(gproject):
    cap = add_capture(gproject, utc=ts(0))
    run_holder = add_detection(gproject, cap, "animal", 0.5, labels=[("deer", 0.5)])
    run_id_model = scalar(gproject, "SELECT model_run_id FROM detection WHERE id=?", run_holder)
    add_detection(gproject, cap, "animal", 0.5, labels=[("deer", 0.5)],
                  model_run_id=run_id_model)
    run_id = group_events(gproject).run_id
    fuse_events(gproject, run_id)
    sug = q(gproject, "SELECT * FROM event_suggestion")[0]
    assert abs(sug["fused_score"] - 0.5) < 1e-6  # 0.5*0.5 twice
    assert scalar(gproject,
                  "SELECT count(*) FROM event_suggestion_evidence") == 2


def test_fuse_flags_protection_on_any_person_or_vehicle(gproject):
    cap = add_capture(gproject, utc=ts(0))
    add_detection(gproject, cap, "person", 0.5)
    run_id = group_events(gproject).run_id
    fusion = fuse_events(gproject, run_id)
    event = q(gproject, "SELECT * FROM event")[0]
    assert event["has_person"] == 1 and event["priority_class"] == "protection"
    assert fusion.protection_events == 1


def test_fuse_marks_multi_species_events_uncertain(gproject):
    cap = add_capture(gproject, utc=ts(0))
    add_detection(gproject, cap, "animal", 0.9, labels=[("tiger", 0.8), ("leopard", 0.7)])
    run_id = group_events(gproject).run_id
    fusion = fuse_events(gproject, run_id)
    event = q(gproject, "SELECT * FROM event")[0]
    assert event["priority_class"] == "uncertain"
    assert fusion.suggestions_written == 2
    ranks = q(gproject, "SELECT label, rank FROM event_suggestion ORDER BY rank")
    assert ranks[0]["label"] == "tiger"


def test_fuse_picks_each_events_own_latest_covering_run(gproject):
    cap_a = add_capture(gproject, utc=ts(0))
    cap_b = add_capture(gproject, utc=ts(3600))
    det_a = add_detection(gproject, cap_a, "animal", 0.9, labels=[("deer", 0.9)])
    run_old = scalar(gproject, "SELECT model_run_id FROM detection WHERE id=?", det_a)
    # A newer run analyses only event B's frames (partial coverage).
    det_b = add_detection(gproject, cap_b, "animal", 0.9, labels=[("tiger", 0.9)])
    run_new = scalar(gproject, "SELECT model_run_id FROM detection WHERE id=?", det_b)
    assert run_new > run_old
    run_id = group_events(gproject).run_id
    fuse_events(gproject, run_id)
    sugs = q(gproject, "SELECT label, model_run_id FROM event_suggestion")
    by_label = {r["label"]: r["model_run_id"] for r in sugs}
    assert by_label == {"deer": run_old, "tiger": run_new}  # event A not silenced


def test_group_refuses_when_placeholders_not_acknowledged(gproject):
    toml = gproject.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "placeholder_thresholds_accepted = true",
        "placeholder_thresholds_accepted = false"), encoding="utf-8")
    gproject.config = load_config(gproject.root)
    with pytest.raises(GroupError, match="placeholder_thresholds_accepted"):
        group_events(gproject)


def test_fuse_marks_detection_coverage_per_event(gproject):
    cap = add_capture(gproject, utc=ts(0))
    det = add_detection(gproject, cap, "animal", 0.9, labels=[("deer", 0.9)])
    run_id_model = scalar(gproject, "SELECT model_run_id FROM detection WHERE id=?", det)
    media_id = scalar(gproject, "SELECT media_id FROM capture WHERE id=?", cap)
    with gproject.conn:
        # Two more frames on the same media; only one has a finished detect pass.
        f2 = gproject.conn.execute(
            "INSERT INTO frame(media_id, frame_index) VALUES (?, 9001)", (media_id,)).lastrowid
        assert f2
        _f3 = gproject.conn.execute(
            "INSERT INTO frame(media_id, frame_index) VALUES (?, 9002)", (media_id,)).lastrowid
        f1 = scalar(gproject, "SELECT frame_id FROM detection WHERE id=?", det)
        for fid in (f1, f2):
            gproject.conn.execute(
                "INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, at) "
                "VALUES (?, ?, 'detect', 'done', ?)", (fid, run_id_model, now_utc()))
    run_id = group_events(gproject).run_id
    fusion = fuse_events(gproject, run_id)
    event = q(gproject, "SELECT * FROM event")[0]
    assert event["analysis_coverage"] == "partial"  # 2 of 3 frames analysed
    assert fusion.events_partial_coverage == 1
    # Partial coverage must not be silently presented as a suggestion-complete event:
    # the mark is on the event row for the UI, triage and archive stages to respect.


def test_fuse_marks_none_coverage_without_analysis(gproject):
    add_capture(gproject, utc=ts(0))
    run_id = group_events(gproject).run_id
    fusion = fuse_events(gproject, run_id)
    event = q(gproject, "SELECT * FROM event")[0]
    assert event["analysis_coverage"] == "none"
    assert fusion.events_without_detections == 1


def test_fuse_drops_labels_below_suggest_min_score(gproject):
    cap = add_capture(gproject, utc=ts(0))
    add_detection(gproject, cap, "animal", 0.2, labels=[("mongoose", 0.5)])  # 0.1 < 0.2
    run_id = group_events(gproject).run_id
    fusion = fuse_events(gproject, run_id)
    assert fusion.suggestions_written == 0
    assert scalar(gproject, "SELECT count(*) FROM event_suggestion") == 0


def _use_v2(gproject, extra=""):
    toml = gproject.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "[fusion]\n", f'[fusion]\nrule = "fuse_v2"\n{extra}', 1), encoding="utf-8")
    gproject.config = load_config(gproject.root)


def test_fuse_v2_is_off_by_default_and_v1_rows_say_so(gproject):
    cap = add_capture(gproject, utc=ts(0))
    add_detection(gproject, cap, "animal", 0.9, labels=[("tiger", 0.8)])
    run_id = group_events(gproject).run_id
    fuse_events(gproject, run_id)
    assert scalar(gproject, "SELECT fusion_rule FROM event_suggestion") == "fuse_v1"
    assert scalar(gproject, "SELECT fusion_rule FROM grouping_run") == "fuse_v1"


def test_fuse_v2_writes_probabilities_and_records_rule(gproject):
    _use_v2(gproject)
    cap = add_capture(gproject, utc=ts(0))
    det = add_detection(gproject, cap, "animal", 0.9, labels=[("deer", 0.6), ("boar", 0.3)])
    run_model = scalar(gproject, "SELECT model_run_id FROM detection WHERE id=?", det)
    add_detection(gproject, cap, "animal", 0.9, labels=[("deer", 0.6), ("boar", 0.3)],
                  model_run_id=run_model)
    add_detection(gproject, cap, "animal", 0.9, labels=[("boar", 0.7), ("deer", 0.25)],
                  model_run_id=run_model)
    run_id = group_events(gproject).run_id
    fuse_events(gproject, run_id)
    rows = q(gproject, "SELECT label, fused_score, rank, fusion_rule FROM event_suggestion "
                       "ORDER BY rank")
    assert rows[0]["label"] == "deer" and rows[0]["fusion_rule"] == "fuse_v2"
    assert sum(r["fused_score"] for r in rows) <= 1.0 + 1e-9
    assert scalar(gproject, "SELECT fusion_rule FROM grouping_run") == "fuse_v2"
    deer_id = q(gproject, "SELECT id FROM event_suggestion WHERE label='deer'")[0]["id"]
    assert scalar(gproject, "SELECT count(*) FROM event_suggestion_evidence "
                            "WHERE suggestion_id=?", deer_id) == 3


def test_fuse_v2_abstain_marks_unsure_events_uncertain(gproject):
    _use_v2(gproject, "abstain_below = 0.8\n")
    sure = add_capture(gproject, camera="C1", utc=ts(0))
    unsure = add_capture(gproject, camera="C2", utc=ts(0))
    add_detection(gproject, sure, "animal", 0.9, labels=[("tiger", 0.97), ("cat", 0.03)])
    add_detection(gproject, unsure, "animal", 0.9, labels=[("tiger", 0.7), ("cat", 0.3)])
    run_id = group_events(gproject).run_id
    fusion = fuse_events(gproject, run_id)
    assert fusion.abstained_events == 1 and fusion.uncertain_events == 1
    by_cam = {r["code"]: r["priority_class"] for r in q(
        gproject, "SELECT DISTINCT cam.code, e.priority_class FROM event e "
                  "JOIN event_capture ec ON ec.event_id = e.id "
                  "JOIN capture c ON c.id = ec.capture_id "
                  "JOIN camera cam ON cam.id = c.camera_id")}
    assert by_cam == {"C1": "normal", "C2": "uncertain"}


def test_fuse_v2_abstain_never_overrides_protection(gproject):
    _use_v2(gproject, "abstain_below = 0.99\n")
    cap = add_capture(gproject, utc=ts(0))
    det = add_detection(gproject, cap, "person", 0.9)
    run_model = scalar(gproject, "SELECT model_run_id FROM detection WHERE id=?", det)
    add_detection(gproject, cap, "animal", 0.9, labels=[("tiger", 0.6), ("cat", 0.4)],
                  model_run_id=run_model)
    run_id = group_events(gproject).run_id
    fusion = fuse_events(gproject, run_id)
    assert scalar(gproject, "SELECT priority_class FROM event") == "protection"
    assert fusion.abstained_events == 0
