"""Migration 013 and persisted verification runs."""

from __future__ import annotations

import json
import sqlite3

import pytest
from typer.testing import CliRunner

from vanam.cli import app
from vanam.db import repo
from vanam.db.repo import connect, current_version, migrate
from vanam.verify import VerifyReport, latest_verify_run, record_verify_run

NOW = "2026-12-22T00:00:00+00:00"


@pytest.fixture
def before_013(tmp_path, monkeypatch):
    """A database at version 12 that already holds an import job and an event made by it."""
    everything = repo._migrations()
    monkeypatch.setattr(repo, "_migrations", lambda: [m for m in everything if m[0] < 13])
    conn = connect(tmp_path / "old.sqlite")
    migrate(conn)
    monkeypatch.undo()
    assert current_version(conn) == 12
    x = conn.execute
    batch = x("INSERT INTO import_batch(started_at, status) VALUES (?, 'complete')",
              (NOW,)).lastrowid
    run = x("INSERT INTO grouping_run(created_at, gap_seconds, fusion_rule, status) "
            "VALUES (?, 1, 'x', 'active')", (NOW,)).lastrowid
    event = x("INSERT INTO event(grouping_run_id) VALUES (?)", (run,)).lastrowid
    x("INSERT INTO job(id, kind, params_json, state, progress_json, error, created_at, "
      "started_at, finished_at, batch_id) VALUES (7, 'prepare', '{\"source\": \"C\"}', 'done', "
      "'{}', 'e', ?, 'b', 'c', ?)", (NOW, batch))
    x("INSERT INTO batch_event(event_id, batch_id, job_id, created_at) VALUES (?, ?, 7, ?)",
      (event, batch, NOW))
    yield conn
    conn.close()


def test_migration_013_keeps_every_job_and_the_events_that_point_to_it(before_013):
    conn = before_013
    old = dict(conn.execute("SELECT * FROM job").fetchone())
    migrate(conn)
    new = dict(conn.execute("SELECT * FROM job").fetchone())
    assert {k: new[k] for k in old} == old
    assert new["stop_requested_at"] is None and new["stop_requested_by"] is None
    assert conn.execute("SELECT job_id FROM batch_event").fetchone()[0] == 7
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):         # the reference still guards the job
        conn.execute("DELETE FROM job")
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert "job_old" not in names


def test_migration_013_keeps_one_active_import_per_card_and_allows_the_new_kinds(before_013):
    conn = before_013
    migrate(conn)
    sql = ("INSERT INTO job(kind, params_json, state, created_at) "
           "VALUES (?, '{\"source\": \"C\"}', 'queued', 'x')")
    for kind in ("backup", "recheck", "prepare"):
        conn.execute(sql, (kind,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, ("prepare",))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, ("anything",))


def test_verify_run_rows_are_append_only(project):
    record_verify_run(project, VerifyReport(checked=1), None, NOW, "os:t")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        project.conn.execute("UPDATE verify_run SET checked=2")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        project.conn.execute("DELETE FROM verify_run")


def test_record_verify_run_stores_counts_and_caps_details(project):
    report = VerifyReport(checked=6000,
                          missing=[f"originals/ab/{'x' * 40}{i}.mp4" for i in range(5000)],
                          changed=["originals/c.mp4"])
    run_id = record_verify_run(project, report, None, NOW, "os:t")
    row = latest_verify_run(project.conn, None)
    assert row["id"] == run_id
    assert (row["checked"], row["missing"], row["changed"]) == (6000, 5000, 1)
    assert (row["unreadable"], row["orphans"], row["temps"]) == (0, 0, 0)
    assert row["actor"] == "os:t" and row["started_at"] == NOW and row["finished_at"]
    assert len(row["details_json"].encode()) <= 64 * 1024
    assert json.loads(row["details_json"])["truncated"] is True


def test_small_details_not_truncated_and_batch_scoped_lookup(project):
    batch = project.conn.execute(
        "INSERT INTO import_batch(started_at, status) VALUES (?, 'running')", (NOW,)).lastrowid
    record_verify_run(project, VerifyReport(missing=["a"]), batch, NOW, "os:t")
    record_verify_run(project, VerifyReport(), None, NOW, "os:t")
    row = latest_verify_run(project.conn, batch)
    assert row["batch_id"] == batch
    details = json.loads(row["details_json"])
    assert details["missing"] == ["a"] and "truncated" not in details
    assert latest_verify_run(project.conn, None)["batch_id"] is None
    assert latest_verify_run(project.conn, 999) is None


def test_cli_verify_writes_a_run(tmp_path):
    runner = CliRunner()
    proj = tmp_path / "p"
    assert runner.invoke(app, ["init", str(proj), "--name", "D", "--mock"]).exit_code == 0
    r = runner.invoke(app, ["--project", str(proj), "verify"])
    assert r.exit_code == 0, r.output
    assert "OK:" in r.output
    conn = connect(proj / "vanam.sqlite")
    assert conn.execute("SELECT count(*) FROM verify_run").fetchone()[0] == 1
    conn.close()


def _cli_project(tmp_path):
    runner = CliRunner()
    proj = tmp_path / "p"
    assert runner.invoke(app, ["init", str(proj), "--name", "D", "--mock"]).exit_code == 0
    return runner, proj


def _runs(proj):
    conn = connect(proj / "vanam.sqlite")
    rows = conn.execute("SELECT batch_id FROM verify_run ORDER BY id").fetchall()
    conn.close()
    return [r[0] for r in rows]


def test_cli_verify_unknown_batch_is_unchanged_and_records_nothing(tmp_path):
    runner, proj = _cli_project(tmp_path)
    r = runner.invoke(app, ["--project", str(proj), "verify", "--batch", "999"])
    assert r.exit_code == 0, r.output
    assert "OK: 0" in r.output
    assert _runs(proj) == []


def test_cli_verify_keeps_report_and_exit_code_when_recording_fails(tmp_path, monkeypatch):
    import vanam.cli as cli
    runner, proj = _cli_project(tmp_path)
    (proj / "originals" / "stray.bin").write_bytes(b"x")     # orphan -> problems
    def boom(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(cli, "record_verify_run", boom)
    r = CliRunner().invoke(app, ["--project", str(proj), "verify"])
    assert r.exit_code == 1
    assert "ORPHAN" in r.output and "PROBLEMS FOUND" in r.output
    assert "WARNING: verification result could not be saved: database is locked" in r.output


def test_cli_verify_problems_exit_1_and_are_recorded(tmp_path):
    runner, proj = _cli_project(tmp_path)
    (proj / "originals" / "stray.bin").write_bytes(b"x")
    r = runner.invoke(app, ["--project", str(proj), "verify"])
    assert r.exit_code == 1 and "ORPHAN" in r.output
    conn = connect(proj / "vanam.sqlite")
    assert conn.execute("SELECT orphans FROM verify_run").fetchone()[0] == 1
    conn.close()


def test_cli_verify_multi_batch_records_one_run_per_batch(tmp_path):
    runner, proj = _cli_project(tmp_path)
    conn = connect(proj / "vanam.sqlite")
    ids = [conn.execute("INSERT INTO import_batch(started_at, status) VALUES (?, 'complete')",
                        (NOW,)).lastrowid for _ in range(2)]
    conn.commit()
    conn.close()
    r = runner.invoke(app, ["--project", str(proj), "verify", "--batch", str(ids[0]),
                            "--batch", str(ids[1]), "--batch", "999"])
    assert r.exit_code == 0, r.output
    assert _runs(proj) == ids


def test_partial_clean_run_does_not_hide_failing_project_run(project):
    record_verify_run(project, VerifyReport(checked=3, missing=["a"]), None, NOW, "os:t")
    batch = project.conn.execute(
        "INSERT INTO import_batch(started_at, status) VALUES (?, 'running')", (NOW,)).lastrowid
    record_verify_run(project, VerifyReport(checked=1), batch, NOW, "os:t")
    latest = latest_verify_run(project.conn, None)
    assert latest["missing"] == 1 and latest["batch_id"] is None
