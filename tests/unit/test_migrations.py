"""Migration 001: schema exists, is idempotent, and append-only triggers fire."""

import sqlite3

import pytest

from vanam.db.repo import _migrations, connect, current_version, migrate

NOW = "2026-11-28T00:00:00+00:00"

EXPECTED_TABLES = {
    "schema_version", "app_user", "camera", "import_batch", "ingest_file", "media", "capture",
    "clock_offset", "job", "frame", "model_run", "detection", "classification", "species",
    "label_map", "grouping_run", "event", "event_capture", "event_suggestion",
    "event_suggestion_evidence", "review_action", "event_observation", "event_rejection",
    "dataset_version", "dataset_item", "dataset_item_invalidation", "split_assignment",
    "split_group_member", "candidate_model", "evaluation_result", "model_activation",
    "archive_decision", "audit_log", "app_setting", "backup_copy",
    "frame_reuse", "detection_copy",
}


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / "vanam.sqlite")
    migrate(conn)
    yield conn
    conn.close()


def _seed(conn: sqlite3.Connection) -> dict[str, int]:
    """Insert one row in every append-only table, satisfying foreign keys."""
    x = conn.execute
    ids: dict[str, int] = {}
    ids["user"] = x("INSERT INTO app_user(name, role, password_hash, created_at) "
                    "VALUES ('u','admin','scrypt$x',?)", (NOW,)).lastrowid
    ids["camera"] = x("INSERT INTO camera(code) VALUES ('C1')").lastrowid
    ids["batch"] = x("INSERT INTO import_batch(started_at, status) VALUES (?, 'running')",
                     (NOW,)).lastrowid
    ids["media"] = x("INSERT INTO media(sha256, kind, size_bytes, stored_relpath, created_at) "
                     "VALUES ('ab'||hex(randomblob(31)), 'video', 10, 'originals/ab/x.mp4', ?)",
                     (NOW,)).lastrowid
    ids["capture"] = x("INSERT INTO capture(media_id, batch_id, original_filename, "
                       "timestamp_quality, was_duplicate_content, created_at) "
                       "VALUES (?, ?, 'x.mp4', 'unknown', 0, ?)",
                       (ids["media"], ids["batch"], NOW)).lastrowid
    ids["clock_offset"] = x("INSERT INTO clock_offset(camera_id, offset_seconds, reason, "
                            "confirmed_by, confirmed_at) VALUES (?, 60, 'drift', ?, ?)",
                            (ids["camera"], ids["user"], NOW)).lastrowid
    ids["clock_offset2"] = x("INSERT INTO clock_offset(camera_id, offset_seconds, reason, "
                             "confirmed_by, confirmed_at) VALUES (?, 90, 'drift2', ?, ?)",
                             (ids["camera"], ids["user"], NOW)).lastrowid
    gr = x("INSERT INTO grouping_run(created_at, gap_seconds, fusion_rule, status) "
           "VALUES (?, 300, 'fuse_v1', 'active')", (NOW,)).lastrowid
    ids["event"] = x("INSERT INTO event(grouping_run_id) VALUES (?)", (gr,)).lastrowid
    ids["review_action"] = x("INSERT INTO review_action(event_id, action, user_id, at) "
                             "VALUES (?, 'correct', ?, ?)",
                             (ids["event"], ids["user"], NOW)).lastrowid
    ids["event_observation"] = x("INSERT INTO event_observation(review_action_id, "
                                 "free_text_label) VALUES (?, 'leopard')",
                                 (ids["review_action"],)).lastrowid
    ids["event_rejection"] = x("INSERT INTO event_rejection(review_action_id, free_text_label) "
                               "VALUES (?, 'dog')", (ids["review_action"],)).lastrowid
    ids["dataset_version"] = x("INSERT INTO dataset_version(name, created_at, rules_json, "
                               "counts_json, manifest_sha256) VALUES ('ds-0001', ?, '{}', "
                               "'{}', 'h')", (NOW,)).lastrowid
    ids["dataset_item"] = x("INSERT INTO dataset_item(dataset_id, event_id, label_json, split, "
                            "quality_tier, review_action_id) VALUES (?, ?, '{}', 'train', "
                            "'confirmed', ?)",
                            (ids["dataset_version"], ids["event"],
                             ids["review_action"])).lastrowid
    ids["dataset_item_invalidation"] = x(
        "INSERT INTO dataset_item_invalidation(dataset_item_id, reason, invalidated_at) "
        "VALUES (?, 'undo', ?)", (ids["dataset_item"], NOW)).lastrowid
    x("INSERT INTO split_assignment(group_key, split, seed, created_at) "
      "VALUES ('g1', 'train', 's', ?)", (NOW,))
    ids["audit_log"] = x("INSERT INTO audit_log(at, actor, action, entity) "
                         "VALUES (?, 'test', 'x', 'y')", (NOW,)).lastrowid
    return ids


def test_migrate_creates_every_baseline_table(db):
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert EXPECTED_TABLES <= names


def test_migrate_records_version_and_is_idempotent(db):
    assert current_version(db) == len(_migrations())
    migrate(db)
    assert current_version(db) == len(_migrations())
    assert db.execute("SELECT count(*) FROM schema_version").fetchone()[0] == len(_migrations())


def test_connection_enforces_foreign_keys_and_uses_wal(db):
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO capture(media_id, batch_id, original_filename, "
                   "timestamp_quality, was_duplicate_content, created_at) "
                   "VALUES (999, 999, 'x', 'unknown', 0, ?)", (NOW,))


APPEND_ONLY = [
    ("audit_log", "id", "audit_log", "actor='other'"),
    ("review_action", "id", "review_action", "note='x'"),
    ("event_observation", "id", "event_observation", "free_text_label='tiger'"),
    ("event_rejection", "id", "event_rejection", "free_text_label='cat'"),
    ("dataset_version", "id", "dataset_version", "name='ds-0002'"),
    ("dataset_item", "id", "dataset_item", "split='val'"),
    ("dataset_item_invalidation", "id", "dataset_item_invalidation", "detail='x'"),
]


@pytest.mark.parametrize("table,col,key,assignment", APPEND_ONLY)
def test_append_only_tables_reject_update_and_delete(db, table, col, key, assignment):
    ids = _seed(db)
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.execute(f"UPDATE {table} SET {assignment} WHERE {col}=?", (ids[key],))
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.execute(f"DELETE FROM {table} WHERE {col}=?", (ids[key],))


def test_split_assignment_is_insert_only_except_logged_split_move(db):
    # 7A.5: a group may move between splits only as a logged exception, so the
    # split column alone is updatable (migration 005); identity stays immutable.
    _seed(db)
    db.execute("UPDATE split_assignment SET split='test_frozen' WHERE group_key='g1'")
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.execute("UPDATE split_assignment SET seed='other' WHERE group_key='g1'")
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.execute("UPDATE split_assignment SET created_at='x' WHERE group_key='g1'")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.execute("DELETE FROM split_assignment WHERE group_key='g1'")


def test_clock_offset_only_allows_setting_superseded_by_once(db):
    ids = _seed(db)
    with pytest.raises(sqlite3.DatabaseError, match="clock_offset"):
        db.execute("UPDATE clock_offset SET offset_seconds=0 WHERE id=?", (ids["clock_offset"],))
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.execute("DELETE FROM clock_offset WHERE id=?", (ids["clock_offset"],))
    db.execute("UPDATE clock_offset SET superseded_by=? WHERE id=?",
               (ids["clock_offset2"], ids["clock_offset"]))
    with pytest.raises(sqlite3.DatabaseError, match="clock_offset"):
        db.execute("UPDATE clock_offset SET superseded_by=NULL WHERE id=?",
                   (ids["clock_offset"],))


def test_media_identity_is_immutable_and_never_deleted(db):
    ids = _seed(db)
    for assignment in ("sha256='other'", "size_bytes=1", "stored_relpath='x'", "kind='image'"):
        with pytest.raises(sqlite3.DatabaseError, match="media"):
            db.execute(f"UPDATE media SET {assignment} WHERE id=?", (ids["media"],))
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.execute("DELETE FROM media WHERE id=?", (ids["media"],))


def test_media_probe_fields_may_be_filled_once(db):
    ids = _seed(db)
    db.execute("UPDATE media SET duration_s=10.5, fps=30 WHERE id=?", (ids["media"],))
    with pytest.raises(sqlite3.DatabaseError, match="media"):
        db.execute("UPDATE media SET duration_s=11 WHERE id=?", (ids["media"],))


@pytest.mark.parametrize("table", ["capture", "import_batch", "ingest_file"])
def test_occurrence_and_ledger_rows_are_never_deleted(db, table):
    ids = _seed(db)
    db.execute("INSERT INTO ingest_file(batch_id, source_relpath, state) VALUES (?, 'a', 'seen')",
               (ids["batch"],))
    with pytest.raises(sqlite3.DatabaseError, match="never deleted"):
        db.execute(f"DELETE FROM {table}")


def test_existing_version_1_database_upgrades_and_keeps_data(tmp_path, monkeypatch):
    from vanam.db import repo
    all_migrations = repo._migrations()
    monkeypatch.setattr(repo, "_migrations", lambda: all_migrations[:1])
    conn = connect(tmp_path / "old.sqlite")
    migrate(conn)
    conn.execute("INSERT INTO camera(code) VALUES ('OLD')")
    monkeypatch.undo()
    assert migrate(conn) == len(all_migrations)
    assert conn.execute("SELECT code FROM camera").fetchone()[0] == "OLD"
    conn.close()


def _seed_reuse(conn: sqlite3.Connection) -> dict[str, int]:
    ids = _seed(conn)
    x = conn.execute
    f1 = x("INSERT INTO frame(media_id, frame_index, extract_rule, frame_relpath) "
           "VALUES (?, 0, 'r', 'a.jpg')", (ids["media"],)).lastrowid
    f2 = x("INSERT INTO frame(media_id, frame_index, extract_rule, frame_relpath) "
           "VALUES (?, 1, 'r', 'b.jpg')", (ids["media"],)).lastrowid
    run = x("INSERT INTO model_run(started_at, adapter, detector_json, params_json, is_mock) "
            "VALUES (?, 'mock', '{}', '{}', 1)", (NOW,)).lastrowid
    d1 = x("INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
           "VALUES (?, ?, 'animal', 0.9, '[0,0,1,1]')", (f1, run)).lastrowid
    d2 = x("INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
           "VALUES (?, ?, 'animal', 0.9, '[0,0,1,1]')", (f2, run)).lastrowid
    ids["frame_reuse"] = x("INSERT INTO frame_reuse(frame_id, model_run_id, source_frame_id, "
                           "change_score, rule, at) VALUES (?, ?, ?, 0.0, 'burst_gate_v1', ?)",
                           (f2, run, f1, NOW)).lastrowid
    x("INSERT INTO detection_copy(detection_id, source_detection_id) VALUES (?, ?)", (d2, d1))
    ids.update(f1=f1, f2=f2, run=run, d1=d1, d2=d2)
    return ids


def test_burst_reuse_provenance_is_append_only(db):
    ids = _seed_reuse(db)
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.execute("UPDATE frame_reuse SET change_score=1 WHERE id=?", (ids["frame_reuse"],))
    with pytest.raises(sqlite3.DatabaseError, match="never deleted"):
        db.execute("DELETE FROM frame_reuse WHERE id=?", (ids["frame_reuse"],))
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.execute("UPDATE detection_copy SET source_detection_id=? WHERE detection_id=?",
                   (ids["d2"], ids["d2"]))
    with pytest.raises(sqlite3.DatabaseError, match="never deleted"):
        db.execute("DELETE FROM detection_copy WHERE detection_id=?", (ids["d2"],))


def test_burst_reuse_rows_are_unique_per_frame_and_run_and_never_self_sourced(db):
    ids = _seed_reuse(db)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO frame_reuse(frame_id, model_run_id, source_frame_id, "
                   "change_score, rule, at) VALUES (?, ?, ?, 0, 'r', ?)",
                   (ids["f2"], ids["run"], ids["f1"], NOW))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO frame_reuse(frame_id, model_run_id, source_frame_id, "
                   "change_score, rule, at) VALUES (?, ?, ?, 0, 'r', ?)",
                   (ids["f1"], ids["run"], ids["f1"], NOW))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO detection_copy(detection_id, source_detection_id) "
                   "VALUES (?, ?)", (ids["d1"], 999999))


def test_migration_012_adds_a_nullable_volume_and_keeps_old_batches(tmp_path, monkeypatch):
    from vanam.db import repo
    every = repo._migrations()
    monkeypatch.setattr(repo, "_migrations", lambda: every[:11])
    conn = connect(tmp_path / "old.sqlite")
    migrate(conn)
    conn.execute("INSERT INTO import_batch(started_at, status, source_path) "
                 "VALUES (?, 'interrupted', 'E:/')", (NOW,))
    monkeypatch.undo()
    assert migrate(conn) == len(every) >= 12
    row = conn.execute("SELECT source_path, status, source_volume FROM import_batch").fetchone()
    assert tuple(row) == ("E:/", "interrupted", None)
    conn.close()
