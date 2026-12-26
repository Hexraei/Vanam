"""Grid triage: many likely-empty events, or same-species bursts, decided in one go.

Eligible only when the evidence is complete: fully analysed, has images, not protection, and
(for empties) no suggestion at all or (for bursts) exactly one suggestion. Every save is
re-checked per event on the server, and a batch can be undone as a whole.
"""
from __future__ import annotations

from test_api_hardening import add_event, login, scalar

from vanam.review import record_review


def suggest(project, eid, label, rank=1):
    run = scalar(project, "SELECT id FROM model_run LIMIT 1")
    with project.conn:
        project.conn.execute(
            "INSERT INTO event_suggestion(event_id, model_run_id, label, label_set_id, "
            "fused_score, rank, fusion_rule) VALUES (?, ?, ?, 'x', 0.5, ?, 't')",
            (eid, run, label, rank))


def setup_cases(project):
    """Returns ids by role in the triage."""
    empty1 = add_event(project, "2026-01-02T01:00:00+00:00")
    empty2 = add_event(project, "2026-01-02T01:05:00+00:00")
    partial = add_event(project, "2026-01-02T02:00:00+00:00")
    person = add_event(project, "2026-01-02T03:00:00+00:00", priority="protection")
    deer1 = add_event(project, "2026-01-02T04:00:00+00:00")
    deer2 = add_event(project, "2026-01-02T04:01:00+00:00")
    boar = add_event(project, "2026-01-02T05:00:00+00:00")
    mixed = add_event(project, "2026-01-02T06:00:00+00:00", priority="uncertain")
    with project.conn:
        project.conn.execute("UPDATE event SET analysis_coverage='partial' WHERE id=?",
                             (partial,))
        project.conn.execute("UPDATE event SET has_person=1 WHERE id=?", (person,))
    for e in (deer1, deer2):
        suggest(project, e, "axis axis")
    suggest(project, boar, "sus scrofa")
    suggest(project, mixed, "axis axis")
    suggest(project, mixed, "sus scrofa", rank=2)
    return dict(empty=[empty1, empty2], partial=partial, person=person, deer=[deer1, deer2],
                boar=boar, mixed=mixed)


def test_summary_counts_only_complete_evidence(webenv):
    project, client = webenv
    setup_cases(project)
    login(client)
    body = client.get("/api/triage").json()
    assert body["empty"] == 2
    groups = {g["raw"]: g["count"] for g in body["species"]}
    # The fixture's own deer event is partly analysed, so it is not in a burst.
    assert groups == {"axis axis": 2, "sus scrofa": 1}


def test_events_lists_a_page_in_camera_time_order(webenv):
    project, client = webenv
    c = setup_cases(project)
    login(client)
    body = client.get("/api/triage/events?kind=empty&limit=1").json()
    assert body["total"] == 2 and [r["event_id"] for r in body["rows"]] == c["empty"][:1]
    body = client.get("/api/triage/events?kind=species&label=axis axis").json()
    assert [r["event_id"] for r in body["rows"]] == c["deer"]
    assert client.get("/api/triage/events?kind=species").status_code == 400


def test_bulk_empty_saves_each_and_refuses_ineligible(webenv):
    project, client = webenv
    c = setup_cases(project)
    h = login(client)
    resp = client.post("/api/triage/decide", headers=h, json={
        "kind": "empty", "event_ids": [*c["empty"], c["partial"], c["person"], c["boar"]]})
    body = resp.json()
    assert sorted(s["event_id"] for s in body["saved"]) == sorted(c["empty"])
    assert sorted(r["event_id"] for r in body["refused"]) == sorted(
        [c["partial"], c["person"], c["boar"]])
    states = {r[0] for r in project.conn.execute(
        "SELECT review_state FROM event WHERE id IN (?, ?)", c["empty"])}
    assert states == {"accepted"}
    actions = {r[0] for r in project.conn.execute("SELECT action FROM review_action")}
    assert actions == {"mark_empty"}


def test_bulk_confirm_accepts_the_burst_label_only(webenv):
    project, client = webenv
    c = setup_cases(project)
    h = login(client)
    body = client.post("/api/triage/decide", headers=h, json={
        "kind": "species", "label": "axis axis",
        "event_ids": [*c["deer"], c["boar"], c["mixed"]]}).json()
    assert sorted(s["event_id"] for s in body["saved"]) == sorted(c["deer"])
    assert sorted(r["event_id"] for r in body["refused"]) == sorted([c["boar"], c["mixed"]])
    labels = {r[0] for r in project.conn.execute(
        "SELECT eo.free_text_label FROM event_observation eo")}
    assert labels == {"axis axis"}
    assert {r[0] for r in project.conn.execute("SELECT action FROM review_action")} == {"accept"}


def test_already_decided_event_is_refused(webenv):
    project, client = webenv
    c = setup_cases(project)
    perumal = scalar(project, "SELECT id FROM app_user WHERE name='perumal'")
    record_review(project, c["empty"][0], "skip", user_id=perumal)
    h = login(client)
    body = client.post("/api/triage/decide", headers=h,
                       json={"kind": "empty", "event_ids": c["empty"]}).json()
    assert [s["event_id"] for s in body["saved"]] == [c["empty"][1]]
    assert scalar(project, "SELECT count(*) FROM review_action") == 2


def test_ranger_cannot_triage_restricted(webenv):
    project, client = webenv
    c = setup_cases(project)
    with project.conn:
        project.conn.execute(
            "UPDATE capture SET restricted=1 WHERE id IN (SELECT capture_id FROM event_capture "
            "WHERE event_id=?)", (c["empty"][0],))
    h = login(client)
    assert client.get("/api/triage").json()["empty"] == 1
    body = client.post("/api/triage/decide", headers=h,
                       json={"kind": "empty", "event_ids": c["empty"]}).json()
    assert [s["event_id"] for s in body["saved"]] == [c["empty"][1]]
    assert body["refused"] == [{"event_id": c["empty"][0], "error": "not found"}]


def test_hidden_and_nonexistent_ids_get_the_same_answer(webenv):
    project, client = webenv
    c = setup_cases(project)
    with project.conn:
        project.conn.execute(
            "UPDATE capture SET restricted=1 WHERE id IN (SELECT capture_id FROM event_capture "
            "WHERE event_id=?)", (c["empty"][0],))
    h = login(client)
    body = client.post("/api/triage/decide", headers=h, json={
        "kind": "empty", "event_ids": [c["empty"][0], 987654]}).json()
    errors = {r["event_id"]: r["error"] for r in body["refused"]}
    assert errors[c["empty"][0]] == errors[987654] == "not found"


def test_batch_undo_restores_and_skips_changed_events(webenv):
    project, client = webenv
    c = setup_cases(project)
    h = login(client)
    saved = client.post("/api/triage/decide", headers=h,
                        json={"kind": "empty", "event_ids": c["empty"]}).json()["saved"]
    perumal = scalar(project, "SELECT id FROM app_user WHERE name='perumal'")
    record_review(project, c["empty"][1], "correct", user_id=perumal, labels=["sus scrofa"])
    body = client.post("/api/triage/undo", headers=h, json={"actions": saved}).json()
    assert body["undone"] == [c["empty"][0]]
    assert [r["event_id"] for r in body["refused"]] == [c["empty"][1]]
    assert scalar(project, "SELECT review_state FROM event WHERE id=?", c["empty"][0]) == "pending"
    assert scalar(project, "SELECT review_state FROM event WHERE id=?",
                  c["empty"][1]) == "corrected"


def test_batch_size_is_capped(webenv):
    _, client = webenv
    h = login(client)
    resp = client.post("/api/triage/decide", headers=h,
                       json={"kind": "empty", "event_ids": list(range(1, 300))})
    assert resp.status_code == 422


def test_queue_pages_and_lists_cameras(webenv):
    project, client = webenv
    setup_cases(project)
    add_event(project, "2026-01-03T00:00:00+00:00", camera="C9")
    login(client)
    every = client.get("/api/queue").json()
    page = client.get("/api/queue?limit=3&offset=2").json()
    assert [r["event_id"] for r in page] == [r["event_id"] for r in every[2:5]]
    assert client.get("/api/queue/cameras").json() == ["C1", "C9"]
