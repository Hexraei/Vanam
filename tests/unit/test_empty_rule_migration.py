"""Migration 014: the empty-frame rule tables, on a fresh and on an existing project database."""

from __future__ import annotations

import sqlite3

import pytest

from vanam.db import repo
from vanam.db.repo import connect, current_version, migrate

NOW = "2026-12-27T00:00:00+00:00"


def test_fresh_database_has_the_tables_and_nothing_in_them(tmp_path):
    conn = connect(tmp_path / "v.sqlite")
    migrate(conn)
    assert current_version(conn) >= 14
    assert conn.execute("SELECT count(*) FROM frame_empty_rule").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM empty_decision").fetchone()[0] == 0


@pytest.fixture
def old_project(tmp_path, monkeypatch):
    everything = repo._migrations()
    monkeypatch.setattr(repo, "_migrations", lambda: [m for m in everything if m[0] < 14])
    conn = connect(tmp_path / "old.sqlite")
    migrate(conn)
    monkeypatch.undo()
    assert current_version(conn) == 13
    x = conn.execute
    run = x("INSERT INTO grouping_run(created_at, gap_seconds, fusion_rule, status) "
            "VALUES (?, 1, 'x', 'active')", (NOW,)).lastrowid
    event = x("INSERT INTO event(grouping_run_id) VALUES (?)", (run,)).lastrowid
    yield conn, event
    conn.close()


def test_existing_database_keeps_every_row_and_no_photo_is_suppressed(old_project):
    conn, event = old_project
    before = conn.execute("SELECT count(*) FROM event").fetchone()[0]
    migrate(conn)
    assert current_version(conn) >= 14
    assert conn.execute("SELECT count(*) FROM event").fetchone()[0] == before
    # no verdict rows: every photo of an existing project is "not suppressed"
    assert conn.execute("SELECT count(*) FROM frame_empty_rule").fetchone()[0] == 0


def test_rule_rows_and_decisions_are_append_only(tmp_path):
    conn = connect(tmp_path / "v.sqlite")
    migrate(conn)
    x = conn.execute
    user = x("INSERT INTO app_user(name, role, password_hash, created_at) "
             "VALUES ('u','ranger','scrypt$x',?)", (NOW,)).lastrowid
    run = x("INSERT INTO grouping_run(created_at, gap_seconds, fusion_rule, status) "
            "VALUES (?, 1, 'x', 'active')", (NOW,)).lastrowid
    event = x("INSERT INTO event(grouping_run_id) VALUES (?)", (run,)).lastrowid
    x("INSERT INTO empty_decision(event_id, action, user_id, at) VALUES (?, 'not_empty', ?, ?)",
      (event, user, NOW))
    for sql in ("UPDATE empty_decision SET action='undo_not_empty'", "DELETE FROM empty_decision"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            x(sql)
    with pytest.raises(sqlite3.IntegrityError):
        x("INSERT INTO empty_decision(event_id, action, user_id, at) VALUES (?, 'bogus', ?, ?)",
          (event, user, NOW))
