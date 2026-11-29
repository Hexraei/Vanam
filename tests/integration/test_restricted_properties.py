"""Seeded random review histories: the queue a role sees never contains restricted events it
may not view, and otherwise equals the full queue. Checked after every random step."""
from __future__ import annotations

import random

import pytest

from vanam.review import ReviewError, event_is_restricted, queue_events, record_review, undo_last
from vanam.timeutil import now_utc


def add_event(project, rng, n):
    conn = project.conn
    with conn:
        media = conn.execute(
            "INSERT INTO media(sha256, kind, size_bytes, stored_relpath, created_at) "
            "VALUES (lower(hex(randomblob(32))), 'image', 10, 'originals/x.jpg', ?)",
            (now_utc(),)).lastrowid
        cap = conn.execute(
            "INSERT INTO capture(media_id, batch_id, camera_id, original_filename, captured_utc, "
            "timestamp_quality, was_duplicate_content, state, restricted, created_at) "
            "VALUES (?, 1, 1, 'X.JPG', ?, 'exif', 0, 'imported', ?, ?)",
            (media, f"2026-02-01T{n % 24:02d}:{n % 60:02d}:00+00:00",
             int(rng.random() < 0.3), now_utc())).lastrowid
        run = conn.execute("SELECT id FROM grouping_run WHERE status='active'").fetchone()[0]
        eid = conn.execute(
            "INSERT INTO event(grouping_run_id, camera_id, start_utc, priority_class, has_person, "
            "has_vehicle) VALUES (?, 1, ?, ?, ?, ?)",
            (run, f"2026-02-01T{n % 24:02d}:00:00+00:00",
             rng.choice(["protection", "normal", "low"]), int(rng.random() < 0.2),
             int(rng.random() < 0.1))).lastrowid
        conn.execute("INSERT INTO event_capture(event_id, capture_id) VALUES (?, ?)", (eid, cap))


def check(project):
    conn = project.conn
    for state in ("pending", "skipped"):
        full = [q.event_id for q in queue_events(project, state=state)]
        assert [q.event_id for q in queue_events(project, state=state, role="protection")] == full
        assert [q.event_id for q in queue_events(project, state=state, role="admin")] == full
        visible = [i for i in full if not event_is_restricted(conn, i)]
        for role in ("ranger", "range_officer"):
            assert [q.event_id for q in queue_events(project, state=state, role=role)] == visible


@pytest.mark.parametrize("seed", range(6))
def test_queues_hide_restricted_through_random_histories(webenv, seed):
    project, _ = webenv
    rng = random.Random(seed)
    for n in range(12):
        add_event(project, rng, n)
    users = [r[0] for r in project.conn.execute("SELECT id FROM app_user")]
    ids = [r[0] for r in project.conn.execute("SELECT id FROM event")]
    check(project)
    for _ in range(40):
        eid, user = rng.choice(ids), rng.choice(users)
        op = rng.choice(["skip", "accept", "mark_empty", "undo"])
        try:
            if op == "undo":
                undo_last(project, eid, user_id=user, actor="test")
            else:
                record_review(project, eid, op, user_id=user,
                              labels=["deer"] if op == "accept" else None)
        except ReviewError:
            pass  # e.g. undo with nothing to undo
        check(project)
