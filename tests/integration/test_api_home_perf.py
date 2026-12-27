"""Home against fixed answers, and on a large project: time, statements and rows."""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fixtures.home_seed import Seeder
from test_api_home import client  # noqa: F401 - fixture
from test_api_scaling import statements

from vanam.web.api import home

# Budgets are for a developer machine; shared CI runners are several times slower, so CI sets
# VANAM_PERF_SLACK (the statement-count tests stay exact either way).
SLACK = float(os.environ.get("VANAM_PERF_SLACK", "1"))

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
GOLDEN = Path(__file__).parents[1] / "fixtures" / "golden" / "home_seeded.json"
EMPTY_GOLDEN = Path(__file__).parents[1] / "fixtures" / "golden" / "home_empty.json"
VIEWS = {"default": None, "week_50": "2026-W50", "week_51": "2026-W51", "week_01": "2026-W01"}


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(home, "clock", lambda: NOW)


def seed_project(seed: Seeder) -> None:
    a = seed.add_camera("A", "Alpha", 10.0, 77.0)
    b = seed.add_camera("B", "Beta", 10.1, 77.1)
    c = seed.add_camera("C")
    seed.add_camera("EMPTY")
    d = seed.add_camera("NULLONLY")
    f = seed.add_camera("FUT")
    seed.add_species("Asian Elephant", "elephas fixture")
    seed.add_event(a, "2026-12-14T03:00:00+00:00", "elephas fixture")
    seed.add_event(a, "2026-12-15T03:00:00+00:00", "elephas fixture")
    seed.add_event(b, "2026-12-16T03:00:00+00:00", "sambar")
    seed.add_event(b, "2026-12-18T03:00:00+00:00", "elephas fixture")
    seed.add_event(c, "2026-12-18T05:00:00+00:00", "sambar")
    seed.add_event(a, "2026-12-18T07:00:00+00:00", "elephas fixture")
    seed.add_event(c, "2026-12-13T03:00:00+00:00", "sambar")
    seed.add_event(a, "2026-12-18T08:00:00+00:00", "x", captures=[
        ("2026-12-18T08:00:00+00:00", "fs_fallback"), ("2026-12-18T08:01:00+00:00", "exif")])
    seed.add_event(a, "2026-12-18T09:00:00+00:00", "y", captures=[
        ("2026-12-18T09:00:00+00:00", "exif"), ("2026-12-18T09:01:00+00:00", "unknown")])
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "u", time_unknown=True)
    seed.add_event(a, None, "u", captures=[(None, "unknown")])
    seed.add_event(a, "not-a-date", "u", captures=[("not-a-date", "exif")])
    seed.add_event(a, "2031-05-05T06:00:00+00:00", "u")
    seed.add_event(None, "2026-12-18T04:00:00+00:00", None)
    seed.add_event(a, "2025-12-31T03:00:00+00:00", "elephas fixture")
    seed.add_event(a, "2026-01-02T03:00:00+00:00", "elephas fixture")
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "retired", run=seed.grouping_run("retired"))
    run1, run2 = seed.model_run(), seed.new_model_run()
    e = seed.add_event(a, "2026-12-18T10:00:00+00:00", None)
    seed.add_suggestion(e, "old", 0.99, model_run=run1)
    seed.add_suggestion(e, "newrun", 0.1, model_run=run2)
    seed.add_suggestion(e, "second", 0.05, rank=2, model_run=run2)
    seed.add_capture(c, "2026-12-19T11:00:00+00:00", "fs_fallback")
    seed.add_capture(c, "2031-05-05T06:00:00+00:00", "exif")
    seed.add_capture(d, None, "unknown")
    seed.add_capture(d, "garbage", "exif")
    seed.add_capture(f, "2031-05-05T06:00:00+00:00", "exif")
    seed.add_capture(f, "2026-12-17T06:00:00+00:00", "container",
                     corrected_utc="2026-12-17T07:00:00+00:00")


def fetch(client, week):  # noqa: F811
    return client.get("/api/home", params={"week": week} if week else None).json()


def test_home_result_identical_before_and_after(client, project):  # noqa: F811
    seed_project(Seeder(project.conn))
    got = {name: fetch(client, week) for name, week in VIEWS.items()}
    if os.environ.get("VANAM_WRITE_GOLDEN"):
        GOLDEN.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    assert got == json.loads(GOLDEN.read_text(encoding="utf-8"))


def seed_large(conn) -> None:
    import random
    rnd = random.Random(7)
    conn.execute("INSERT INTO import_batch(started_at, status) VALUES('2026-01-01', 'complete')")
    batch = conn.execute("SELECT MAX(id) FROM import_batch").fetchone()[0]
    conn.execute("INSERT INTO model_run(started_at, adapter, detector_json, params_json, "
                 "is_mock) VALUES('2026-01-01', 'stock', '{}', '{}', 0)")
    mrun = conn.execute("SELECT MAX(id) FROM model_run").fetchone()[0]
    conn.execute("INSERT INTO grouping_run(created_at, gap_seconds, fusion_rule, status) "
                 "VALUES('2026-01-01', 60, 'max', 'active')")
    grun = conn.execute("SELECT MAX(id) FROM grouping_run").fetchone()[0]
    cams = []
    for i in range(30):
        conn.execute("INSERT INTO camera(code, name, lat, lon) VALUES(?, ?, 10, 77)",
                     (f"C{i}", f"Cam {i}"))
        cams.append(conn.execute("SELECT MAX(id) FROM camera").fetchone()[0])
    n_cap, n_ev = 200_000, 20_000
    base = conn.execute("SELECT COALESCE(MAX(id), 0) FROM media").fetchone()[0]
    qualities = ["exif"] * 6 + ["container", "fs_fallback", "unknown", "exif"]
    now = NOW
    media_rows, cap_rows = [], []
    for i in range(1, n_cap + 1):
        q = rnd.choice(qualities)
        if i % 500 == 0:
            when = now + timedelta(days=rnd.randint(1, 900))  # future-dated
        else:
            when = now - timedelta(minutes=rnd.randint(0, 60 * 24 * 330))
        utc = None if q == "unknown" and i % 3 == 0 else when.isoformat()
        media_rows.append((f"sha{i}", f"m/{i}.jpg"))
        cap_rows.append((base + i, batch, cams[i % 30], f"f{i}.jpg", q, utc,
                         None if i % 7 else utc))
    conn.execute("BEGIN")  # the connection is in autocommit mode
    try:
        conn.executemany("INSERT INTO media(sha256, kind, size_bytes, stored_relpath, "
                         "created_at) VALUES(?, 'image', 1, ?, '2026-01-01')", media_rows)
        cap0 = conn.execute("SELECT COALESCE(MAX(id), 0) FROM capture").fetchone()[0]
        conn.executemany(
            "INSERT INTO capture(media_id, batch_id, camera_id, original_filename, "
            "timestamp_quality, captured_utc, captured_corrected_utc, was_duplicate_content, "
            "created_at) VALUES(?, ?, ?, ?, ?, ?, ?, 0, '2026-01-01')", cap_rows)
        ev0 = conn.execute("SELECT COALESCE(MAX(id), 0) FROM event").fetchone()[0]
        ev_rows, link_rows, sug_rows = [], [], []
        for j in range(1, n_ev + 1):
            start = now - timedelta(minutes=rnd.randint(0, 60 * 24 * 330))
            if j % 400 == 0:
                start = now + timedelta(days=30)
            ev_rows.append((grun, cams[j % 30], start.isoformat(), start.isoformat(),
                            int(j % 997 == 0)))
            for k in range(10):
                link_rows.append((ev0 + j, cap0 + (j * 10 + k) % n_cap + 1))
            if j % 10:
                sug_rows.append((ev0 + j, mrun, f"label{j % 12}", 0.9, 1))
                sug_rows.append((ev0 + j, mrun, "other", 0.1, 2))
        conn.executemany("INSERT INTO event(grouping_run_id, camera_id, start_utc, end_utc, "
                         "time_unknown) VALUES(?, ?, ?, ?, ?)", ev_rows)
        conn.executemany("INSERT OR IGNORE INTO event_capture(event_id, capture_id) "
                         "VALUES(?, ?)", link_rows)
        conn.executemany(
            "INSERT INTO event_suggestion(event_id, model_run_id, label, label_set_id, "
            "fused_score, rank, fusion_rule) VALUES(?, ?, ?, 'ls', ?, ?, 'max')", sug_rows)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def add_decisions(conn) -> None:
    """On the large project: many reviews, people in some events, and one unfinished import."""
    conn.execute("BEGIN")
    uid = conn.execute("SELECT id FROM app_user").fetchone()[0]
    conn.execute("INSERT INTO review_action(event_id, action, user_id, at) "
                 "SELECT id, CASE id % 5 WHEN 0 THEN 'mark_empty' ELSE 'correct' END, ?, 'x' "
                 "FROM event WHERE id % 2 = 0", (uid,))
    conn.execute("INSERT INTO event_observation(review_action_id, free_text_label) "
                 "SELECT id, 'deer' FROM review_action WHERE action = 'correct'")
    conn.execute("UPDATE event SET has_person = 1 WHERE id % 20 = 1")
    conn.execute("UPDATE capture SET restricted = 1 WHERE id % 50 = 1")
    bad = conn.execute("INSERT INTO import_batch(started_at, status) VALUES ('x', 'partial')"
                       ).lastrowid
    conn.execute("UPDATE capture SET batch_id = ? WHERE id % 1000 = 3", (bad,))
    conn.execute("COMMIT")


@pytest.mark.parametrize("role", ["range_officer", "ranger"])
def test_home_200k_captures_under_budget(client, project, role):  # noqa: F811
    seed_large(project.conn)
    add_decisions(project.conn)
    project.conn.execute("UPDATE app_user SET role = ?", (role,))
    start = time.perf_counter()
    r = client.get("/api/home")
    elapsed = time.perf_counter() - start
    print(f"\nHOME_200K_SECONDS={elapsed:.3f} ({role})")
    assert r.status_code == 200
    body = r.json()
    assert body["events_available"] and body["day"] is not None and body["week"]["total_events"]
    assert elapsed < 0.9 * SLACK


def test_home_statements_do_not_grow_with_the_project(client, project):  # noqa: F811
    """Counted, not timed: a per-event or per-photo query would block every other request."""
    seed = Seeder(project.conn)
    seed_project(seed)
    small = statements(client, "GET", "/api/home")
    for i in range(60):
        seed.add_event(1, f"2026-12-18T10:{i:02d}:00+00:00", "sambar", person=i % 7 == 0)
    assert statements(client, "GET", "/api/home") <= small


def test_home_empty_project_identical(client):  # noqa: F811
    got = {name: fetch(client, week) for name, week in VIEWS.items()}
    if os.environ.get("VANAM_WRITE_GOLDEN"):
        EMPTY_GOLDEN.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n",
                                encoding="utf-8")
    assert got == json.loads(EMPTY_GOLDEN.read_text(encoding="utf-8"))


class _CountingCursor:
    def __init__(self, cur, stats):
        self._cur, self._stats = cur, stats

    def __iter__(self):
        for row in self._cur:
            self._stats["rows"] += 1
            yield row

    def fetchall(self):
        rows = self._cur.fetchall()
        self._stats["rows"] += len(rows)
        self._stats["max_rows"] = max(self._stats["max_rows"], len(rows))
        return rows

    def fetchone(self):
        row = self._cur.fetchone()
        self._stats["rows"] += row is not None
        return row


class _CountingConn:
    """Counts statements and the most rows any one fetchall returned."""

    def __init__(self, conn):
        self._conn = conn
        self.stats = {"statements": 0, "rows": 0, "max_rows": 0}

    def execute(self, sql, params=()):
        self.stats["statements"] += 1
        return _CountingCursor(self._conn.execute(sql, params), self.stats)


def test_camera_points_statement_and_row_guard(project):
    from zoneinfo import ZoneInfo
    seed_large(project.conn)
    counting = _CountingConn(project.conn)
    points, with_captures = home.camera_points(counting, ZoneInfo("Asia/Kolkata"), NOW, set())
    cameras = len(points)
    assert with_captures == cameras == 30
    # 1 existence + 1 camera list + per camera one batch and one quality lookup, plus a
    # little widening for future-dated rows.
    assert counting.stats["statements"] <= 2 + 2 * cameras + 10
    # No fetch may pull a camera's whole history (6,666 rows each here).
    assert counting.stats["max_rows"] <= 4096
    assert counting.stats["rows"] <= 4096


def test_pick_day_adversarial_future_share(project):
    from zoneinfo import ZoneInfo
    conn = project.conn
    seed_large(conn)
    conn.execute("BEGIN")
    conn.execute("UPDATE capture SET captured_utc = '2099-01-01T00:00:00+00:00', "
                 "captured_corrected_utc = NULL WHERE id % 5 < 2")  # 40% in the future
    conn.execute("COMMIT")
    counting = _CountingConn(conn)
    start = time.perf_counter()
    day = home.pick_day(counting, ZoneInfo("Asia/Kolkata"), NOW, set())
    elapsed = time.perf_counter() - start
    print(f"\nPICK_DAY_40PCT_FUTURE_SECONDS={elapsed:.3f}")
    assert day is not None
    assert counting.stats["statements"] <= 3
    assert elapsed < 0.5 * SLACK
