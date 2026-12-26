"""GET /api/notices: what needs attention, as a kind and a count (D-122)."""
from __future__ import annotations

import pytest
from test_api_sessions import sign_in

from vanam.timeutil import now_utc
from vanam.verify import VerifyReport, record_verify_run


def notices(client):
    resp = client.get("/api/notices")
    assert resp.status_code == 200, resp.text
    return {n["kind"]: n["count"] for n in resp.json()}


def add_batch(project, status, acknowledged=None):
    return project.conn.execute(
        "INSERT INTO import_batch(started_at, status, acknowledged_at) VALUES (?, ?, ?)",
        (now_utc(), status, acknowledged)).lastrowid


def copied(project, media_id, state):
    project.conn.execute(
        "INSERT INTO backup_copy(media_id, target_root, target_relpath, state, at) "
        "VALUES (?, 'F:/x', 'r', ?, ?)", (media_id, state, now_utc()))


def test_notices_need_a_session(webenv):
    assert webenv[1].get("/api/notices").status_code == 401


@pytest.mark.parametrize("name", ["rani", "perumal"])
def test_every_role_gets_the_same_shape(webenv, name):
    _, client = webenv
    sign_in(client, name)
    body = client.get("/api/notices").json()
    assert body == [{"kind": "no_verified_copy", "severity": "warning", "count": 2}]


def test_only_unacknowledged_unfinished_imports_are_counted(webenv):
    project, client = webenv
    sign_in(client)
    for status, ack in (("partial", None), ("interrupted", None), ("partial", "2026-01-01"),
                        ("complete", None), ("running", None)):
        add_batch(project, status, ack)
    assert notices(client)["partial_batch"] == 2


def test_mock_notice_follows_the_latest_run(webenv):
    project, client = webenv
    sign_in(client)
    assert "mock_run" not in notices(client)            # the newest run in the fixture is real
    for mock in (1, 1):
        project.conn.execute(
            "INSERT INTO model_run(started_at, adapter, detector_json, params_json, is_mock) "
            "VALUES (?, 'mock', '{}', '{}', ?)", (now_utc(), mock))
    assert notices(client)["mock_run"] >= 2


def test_a_file_counts_as_copied_only_while_its_latest_attempt_is_verified(webenv):
    project, client = webenv
    sign_in(client)
    ids = [r[0] for r in project.conn.execute("SELECT id FROM media ORDER BY id")]
    copied(project, ids[0], "verified")
    assert notices(client)["no_verified_copy"] == len(ids) - 1
    copied(project, ids[0], "failed")
    assert notices(client)["no_verified_copy"] == len(ids)
    for i in ids:
        copied(project, i, "verified")
    assert "no_verified_copy" not in notices(client)


def test_verify_problems_clear_after_a_clean_check_of_the_same_scope(webenv):
    project, client = webenv
    sign_in(client)
    bad, clean = VerifyReport(checked=1, missing=["originals/a.jpg"]), VerifyReport(checked=1)
    batch = add_batch(project, "complete")
    record_verify_run(project, bad, batch, now_utc(), "t")
    record_verify_run(project, bad, None, now_utc(), "t")
    assert notices(client)["verify_problems"] == 2
    record_verify_run(project, clean, batch, now_utc(), "t")
    assert notices(client)["verify_problems"] == 1      # the whole-project check still stands
    record_verify_run(project, clean, None, now_utc(), "t")
    assert "verify_problems" not in notices(client)
    assert "originals" not in client.get("/api/notices").text
