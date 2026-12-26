"""Every write on an event is refused (404, like the photo route) for a caller who may not see
that event's photos: restricted events, and photos no real model has checked yet (D-065, D-130)."""
from __future__ import annotations

import pytest

from vanam.users import add_user

ROLES = ("ranger", "range_officer", "protection", "admin")
PRIVILEGED = ("range_officer", "protection", "admin")


def login(client, name):
    resp = client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})
    return {"X-Vanam-Token": resp.json()["token"]}


def eid_of(project, priority):
    return project.conn.execute(
        "SELECT id FROM event WHERE priority_class=?", (priority,)).fetchone()[0]


@pytest.fixture
def env(webenv):
    project, client = webenv
    add_user(project, "ofra", "range_officer", "ofra-password-1")
    add_user(project, "ada", "admin", "ada-password-1")
    return project, client


def uncheck(project, eid=None):
    """Make the real model's finished pass count as mock, so no photo is checked."""
    with project.conn:
        project.conn.execute("UPDATE model_run SET is_mock=1")


def writes(client, eid, headers):
    return {
        "decision": client.post(f"/api/events/{eid}/decision", headers=headers,
                                json={"kind": "skip"}),
        "undo": client.post(f"/api/events/{eid}/undo", headers=headers),
        "second": client.post(f"/api/events/{eid}/second-review", headers=headers,
                              json={"labels": ["deer"]}),
    }


def missing_body(client, headers):
    return client.post("/api/events/99999/decision", headers=headers,
                       json={"kind": "skip"}).json()


def test_ranger_cannot_write_restricted_event(env):
    project, client = env
    h = login(client, "rani")
    prot = eid_of(project, "protection")
    for name, r in writes(client, prot, h).items():
        assert r.status_code == 404, name
        assert r.json() == missing_body(client, h), name


def test_ranger_cannot_write_unchecked_event(env):
    project, client = env
    normal = eid_of(project, "normal")
    uncheck(project, normal)
    h = login(client, "rani")
    for name, r in writes(client, normal, h).items():
        assert r.status_code == 404, name
        assert r.json() == missing_body(client, h), name
    assert project.conn.execute("SELECT count(*) FROM review_action").fetchone()[0] == 0


def test_ranger_can_decide_checked_event(env):
    project, client = env
    h = login(client, "rani")
    r = client.post(f"/api/events/{eid_of(project, 'normal')}/decision", headers=h,
                    json={"kind": "skip"})
    assert r.status_code == 200


@pytest.mark.parametrize("who", PRIVILEGED)
def test_privileged_roles_can_decide_unchecked_and_restricted(env, who):
    project, client = env
    names = {"range_officer": "ofra", "protection": "perumal", "admin": "ada"}
    normal, prot = eid_of(project, "normal"), eid_of(project, "protection")
    uncheck(project, normal)
    h = login(client, names[who])
    for eid in (normal, prot):
        r = client.post(f"/api/events/{eid}/decision", headers=h, json={"kind": "skip"})
        assert r.status_code == 200, (who, eid)


def test_triage_refuses_hidden_events(env):
    project, client = env
    normal = eid_of(project, "normal")
    uncheck(project, normal)
    h = login(client, "rani")
    r = client.post("/api/triage/decide", headers=h,
                    json={"kind": "empty", "event_ids": [normal]})
    assert r.status_code == 200 and r.json()["saved"] == []
    assert r.json()["refused"] == [{"event_id": normal, "error": "not found"}]


def test_triage_undo_refuses_hidden_events(env):
    project, client = env
    normal = eid_of(project, "normal")
    h = login(client, "rani")
    aid = client.post(f"/api/events/{normal}/decision", headers=h,
                      json={"kind": "skip"}).json()["action_id"]
    uncheck(project, normal)  # the photos became hidden after the decision
    r = client.post("/api/triage/undo", headers=h,
                    json={"actions": [{"event_id": normal, "action_id": aid}]})
    assert r.json()["undone"] == []


def test_can_decide_flag(env):
    project, client = env
    normal, prot = eid_of(project, "normal"), eid_of(project, "protection")
    login(client, "rani")
    assert client.get(f"/api/events/{normal}").json()["can_decide"] is True
    assert client.get(f"/api/events/{prot}").status_code == 404
    uncheck(project, normal)
    d = client.get(f"/api/events/{normal}").json()
    assert d["can_decide"] is False
    assert client.get(f"/api/events/{normal}?mode=second_review").json()["can_decide"] is False
    login(client, "perumal")
    assert client.get(f"/api/events/{normal}").json()["can_decide"] is True
    assert client.get(f"/api/events/{prot}").json()["can_decide"] is True


def test_restricted_event_without_photos_is_still_hidden(env):
    from test_api_review import add_blind_event

    project, client = env
    blind = add_blind_event(project)
    with project.conn:
        project.conn.execute("UPDATE event SET has_person=1 WHERE id=?", (blind,))
    h = login(client, "rani")
    r = client.post("/api/triage/decide", headers=h, json={"kind": "empty", "event_ids": [blind]})
    assert r.json()["refused"] == [{"event_id": blind, "error": "not found"}]
