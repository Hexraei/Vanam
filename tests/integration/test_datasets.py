"""G7A: consent, granularity, append-only snapshots and undo invalidations."""
import json

import pytest
from test_grouping import add_capture, ts
from test_splits import sproject  # noqa: F401, F811

from vanam.datasets import DatasetError, export_dataset
from vanam.events.grouping import group_events
from vanam.review import record_review, undo_last
from vanam.splits import assign_splits
from vanam.users import add_user


@pytest.fixture
def labelled(sproject):  # noqa: F811
    p = sproject
    add_capture(p, utc=ts(0))
    group_events(p)
    assign_splits(p)
    u = add_user(p, name="ranger", password="test-password-123", role="ranger")
    eid = p.conn.execute("SELECT id FROM event").fetchone()[0]
    aid = record_review(p, eid, "correct", user_id=u, labels=["elephant"])
    return p, eid, aid, u


def test_consent_unknown_blocks_export(labelled, tmp_path):
    p, *_ = labelled
    with pytest.raises(DatasetError, match="consent"):
        export_dataset(p, tmp_path / "out")
    assert p.conn.execute("SELECT count(*) FROM dataset_version").fetchone()[0] == 0


def allow(p):
    p.conn.execute("UPDATE import_batch SET training_use='allowed'")
    p.conn.commit()


def test_event_labels_never_become_crop_labels(labelled, tmp_path):
    p, eid, aid, u = labelled
    allow(p)
    result = export_dataset(p, tmp_path / "out")
    items = p.conn.execute("SELECT * FROM dataset_item").fetchall()
    assert items and all(r["detection_id"] is None for r in items)
    assert all(r["quality_tier"] == "weak" for r in items)
    manifest = json.loads((result / "manifest.json").read_text())
    assert all(r["detection_id"] is None for r in manifest["items"])
    assert (result / "crop_labels.jsonl").read_text() == ""


def test_undo_invalidates_without_editing_snapshot(labelled, tmp_path):
    p, eid, aid, u = labelled
    allow(p)
    out = export_dataset(p, tmp_path / "first")
    before = (out / "manifest.json").read_bytes()
    undo_last(p, eid, user_id=u)
    assert p.conn.execute("SELECT count(*) FROM dataset_item_invalidation").fetchone()[0] == 1
    assert (out / "manifest.json").read_bytes() == before
    with pytest.raises(DatasetError, match="eligible"):
        export_dataset(p, tmp_path / "second")


def test_restricted_excluded_even_with_consent(labelled, tmp_path):
    p, *_ = labelled
    allow(p)
    p.conn.execute("UPDATE capture SET restricted=1")
    p.conn.commit()
    with pytest.raises(DatasetError, match="eligible"):
        export_dataset(p, tmp_path / "out")


def test_reject_only_never_a_crop_target(labelled, tmp_path):
    p, eid, aid, u = labelled
    allow(p)
    record_review(p, eid, "reject", user_id=u)
    out = export_dataset(p, tmp_path / "out")
    assert (out / "crop_labels.jsonl").read_text() == ""
    rows = p.conn.execute("SELECT quality_tier FROM dataset_item").fetchall()
    assert [r[0] for r in rows] == ["unlabelled_reject"]


def test_frozen_never_in_training_files(labelled, tmp_path):
    p, *_ = labelled
    allow(p)
    p.conn.execute("UPDATE split_assignment SET split='test_frozen'")
    p.conn.commit()
    out = export_dataset(p, tmp_path / "out")
    assert (out / "event_labels.jsonl").read_text() == ""
    assert (out / "crop_labels.jsonl").read_text() == ""
    assert (out / "calibration_labels.jsonl").read_text() == ""
    assert p.conn.execute("SELECT split FROM dataset_item").fetchone()[0] == "test_frozen"


def test_explicit_box_label_goes_to_crop_training_only_in_train_val(labelled, tmp_path):
    p, eid, aid, u = labelled
    allow(p)
    p.conn.execute("UPDATE split_assignment SET split='train'")
    mid = p.conn.execute("SELECT media_id FROM capture LIMIT 1").fetchone()[0]
    fid = p.conn.execute("INSERT INTO frame(media_id, frame_index) VALUES (?, 0)", (mid,)).lastrowid
    mr = p.conn.execute(
        "INSERT INTO model_run(started_at,finished_at,adapter,detector_json,params_json,is_mock) "
        "VALUES ('2026-01-01','2026-01-01','stock','{}','{}',0)").lastrowid
    did = p.conn.execute(
        "INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
        "VALUES (?, ?, 'animal', 0.8, '[0,0,1,1]')", (fid, mr)).lastrowid
    # The review UI currently writes event-level labels. Explicit crop association is a
    # distinct annotation operation, represented here by an append-only observation.
    p.conn.execute(
        "INSERT INTO event_observation(review_action_id, free_text_label, detection_id) "
        "VALUES (?, 'deer', ?)", (aid, did))
    p.conn.commit()
    out = export_dataset(p, tmp_path / "out")
    crops = [json.loads(line) for line in (out / "crop_labels.jsonl").read_text().splitlines()]
    assert len(crops) == 1 and crops[0]["detection_id"] == did
    assert crops[0]["quality_tier"] == "confirmed"
    assert crops[0]["labels"] == ["deer"]


def test_burst_reuse_copied_box_is_never_a_training_crop(labelled, tmp_path):
    # D-056: a box copied from an earlier burst frame can lag a moving animal.
    p, eid, aid, u = labelled
    allow(p)
    p.conn.execute("UPDATE split_assignment SET split='train'")
    mid = p.conn.execute("SELECT media_id FROM capture LIMIT 1").fetchone()[0]
    f0 = p.conn.execute("INSERT INTO frame(media_id, frame_index) VALUES (?, 0)", (mid,)).lastrowid
    f1 = p.conn.execute("INSERT INTO frame(media_id, frame_index) VALUES (?, 1)", (mid,)).lastrowid
    mr = p.conn.execute(
        "INSERT INTO model_run(started_at,finished_at,adapter,detector_json,params_json,is_mock) "
        "VALUES ('2026-01-01','2026-01-01','stock','{}','{}',0)").lastrowid
    src = p.conn.execute(
        "INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
        "VALUES (?, ?, 'animal', 0.8, '[0,0,1,1]')", (f0, mr)).lastrowid
    copy = p.conn.execute(
        "INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
        "VALUES (?, ?, 'animal', 0.8, '[0,0,1,1]')", (f1, mr)).lastrowid
    p.conn.execute("INSERT INTO detection_copy(detection_id, source_detection_id) "
                   "VALUES (?, ?)", (copy, src))
    p.conn.execute(
        "INSERT INTO event_observation(review_action_id, free_text_label, detection_id) "
        "VALUES (?, 'deer', ?)", (aid, copy))
    p.conn.commit()
    out = export_dataset(p, tmp_path / "out")
    assert (out / "crop_labels.jsonl").read_text() == ""
    manifest = json.loads((out / "manifest.json").read_text())
    copied = [r for r in manifest["items"] if r["detection_id"] == copy]
    assert copied and copied[0]["quality_tier"] == "weak" and copied[0]["box_copied"] is True
