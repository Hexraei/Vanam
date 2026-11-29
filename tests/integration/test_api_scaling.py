"""Queue-facing routes must not issue SQL per event: a 20k-event card would otherwise make every
keystroke-driven request (queue, status, open, decide) do tens of thousands of queries under
the single request lock. Counted, not timed, so the test is deterministic."""
from __future__ import annotations

import pytest
from test_api_hardening import add_event, login

from vanam.review import queue_events, record_review
from vanam.second_review import draw_sample
from vanam.timeutil import now_utc


def grow(project, n, *, start=0):
    run = project.conn.execute("SELECT id FROM model_run LIMIT 1").fetchone()[0]
    ids = []
    for i in range(start, start + n):
        eid = add_event(project, f"2026-03-01T{i // 60 % 24:02d}:{i % 60:02d}:00+00:00",
                        priority=("protection", "normal", "low")[i % 3])
        with project.conn:
            project.conn.execute(
                "INSERT INTO event_suggestion(event_id, model_run_id, label, label_set_id, "
                "fused_score, rank, fusion_rule) VALUES (?, ?, 'deer', 'x', 0.5, 1, 't')",
                (eid, run))
            if i % 7 == 0:  # some restricted
                project.conn.execute("UPDATE event SET has_person=1 WHERE id=?", (eid,))
        ids.append(eid)
    return ids


def statements(client, method, url, **kw):
    conn = client.app.state.web.conn
    seen: list[str] = []
    conn.set_trace_callback(seen.append)
    try:
        resp = client.request(method, url, **kw)
    finally:
        conn.set_trace_callback(None)
    assert resp.status_code == 200, (url, resp.text)
    return len(seen)


def measure(project, client, h):
    first = queue_events(project, role="ranger")[0].event_id
    rani = project.conn.execute("SELECT id FROM app_user WHERE name='rani'").fetchone()[0]
    return {
        "queue": statements(client, "GET", "/api/queue"),
        "queue_camera": statements(client, "GET", "/api/queue?camera=C1"),
        "status": statements(client, "GET", "/api/status"),
        "detail": statements(client, "GET", f"/api/events/{first}"),
        "second_queue": statements(client, "GET", "/api/queue?state=second_review"),
        "decision": statements(client, "POST", f"/api/events/{first}/decision", headers=h,
                               json={"kind": "skip"}),
        "_rani": rani,
    }


@pytest.mark.parametrize("extra", [60])
def test_statement_counts_do_not_grow_with_events(webenv, extra):
    project, client = webenv
    ids = grow(project, 20)
    perumal = project.conn.execute("SELECT id FROM app_user WHERE name='perumal'").fetchone()[0]
    for e in ids[:4]:
        record_review(project, e, "accept", user_id=perumal, labels=["deer"])
    draw_sample(project, size=4, seed=1, user_id=None)
    h = login(client)
    small = measure(project, client, h)
    more = grow(project, extra, start=20)
    for e in more[:12]:
        record_review(project, e, "accept", user_id=perumal, labels=["deer"])
    with project.conn:
        for e in more[:12]:
            project.conn.execute(
                "INSERT INTO second_review_assignment(event_id, drawn_at, seed) VALUES (?, ?, 1)",
                (e, now_utc()))
    big = measure(project, client, h)
    grew = {k: (small[k], big[k]) for k in small if not k.startswith("_") and big[k] > small[k]}
    assert not grew, f"SQL statements grew with event count: {grew}"
