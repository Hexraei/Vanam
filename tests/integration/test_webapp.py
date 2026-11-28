"""Gate G6 (partial, M5): review app auth, queue order, actions, undo, CSRF, restricted hiding.

Tamil rendering is M8 and out of scope here.
"""
from __future__ import annotations

import re
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from test_grouping import add_capture, add_detection, ts

from vanam.config import load_config
from vanam.events.fusion import fuse_events
from vanam.events.grouping import group_events
from vanam.timeutil import now_utc
from vanam.users import add_user
from vanam.web.app import create_app


@pytest.fixture
def webenv(project):
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 300").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    with project.conn:
        project.conn.execute(
            "INSERT INTO import_batch(started_at, finished_at, source_label, status) "
            "VALUES (?, ?, 'test', 'complete')", (now_utc(), now_utc()))
        project.conn.execute("INSERT INTO camera(code, name) VALUES ('C1', 'Cam One')")
    add_user(project, "rani", "ranger", "rani-password-1")
    add_user(project, "perumal", "protection", "perumal-password-1")
    # A normal event with a suggestion, and a protection event.
    cap1 = add_capture(project, utc=ts(0))
    add_detection(project, cap1, "animal", 0.9, labels=[("deer", 0.9)])
    cap2 = add_capture(project, utc=ts(3600))
    add_detection(project, cap2, "person", 0.8)
    run_id = group_events(project).run_id
    fuse_events(project, run_id)
    client = TestClient(create_app(project))
    return project, client


def login(client, name, password):
    return client.post("/login", data={"username": name, "password": password})


def csrf_from(page_html):
    return re.search(r'name="csrf" value="([^"]+)"', page_html).group(1)


def test_pages_require_login(webenv):
    _, client = webenv
    assert client.get("/", follow_redirects=False).status_code == 303
    assert client.get("/events/1", follow_redirects=False).status_code == 303
    assert client.get("/frames/1", follow_redirects=False).status_code == 303


def test_login_success_and_failure(webenv):
    _, client = webenv
    assert login(client, "rani", "wrong-password").status_code == 403
    resp = login(client, "rani", "rani-password-1")
    assert resp.status_code == 200  # followed to the queue
    assert "Review queue" in resp.text


def test_queue_orders_protection_first(webenv):
    _, client = webenv
    login(client, "rani", "rani-password-1")
    body = client.get("/").text
    assert body.index("protection") < body.index("normal")
    assert "MOCK MODEL OUTPUT" in body  # mock banner on every page while models are mock


def test_event_card_shows_suggestions_times_and_shortcuts(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute(
        "SELECT id FROM event WHERE priority_class='normal'").fetchone()[0]
    body = client.get(f"/events/{eid}").text
    assert "deer" in body and "not a probability of correctness" in body
    assert "exif" in body  # timestamp quality flag visible
    assert "keydown" in body  # keyboard shortcuts present
    assert 'src="http' not in body and "href=\"http" not in body  # fully offline


def review_post(client, eid, action, csrf, **extra):
    # list-of-tuples data= is broken in the installed httpx/starlette combo; encode by hand.
    pairs = [("action", action), ("csrf", csrf)]
    for lbl in extra.pop("labels", []):
        pairs.append(("labels", lbl))
    pairs += list(extra.items())
    return client.post(f"/events/{eid}/review", content=urlencode(pairs),
                       headers={"content-type": "application/x-www-form-urlencoded"})


def test_accept_then_undo_flow(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute(
        "SELECT id FROM event WHERE priority_class='normal'").fetchone()[0]
    page = client.get(f"/events/{eid}").text
    resp = review_post(client, eid, "accept", csrf_from(page), labels=["deer"])
    assert resp.status_code == 200
    event = project.conn.execute("SELECT * FROM event WHERE id=?", (eid,)).fetchone()
    assert event["review_state"] == "accepted"
    assert project.conn.execute(
        "SELECT count(*) FROM event_observation").fetchone()[0] == 1
    assert project.conn.execute(
        "SELECT has_reviews FROM grouping_run WHERE status='active'").fetchone()[0] == 1
    # Undo restores pending without deleting anything.
    page = client.get(f"/events/{eid}").text
    client.post(f"/events/{eid}/undo", data={"csrf": csrf_from(page)})
    event = project.conn.execute("SELECT * FROM event WHERE id=?", (eid,)).fetchone()
    assert event["review_state"] == "pending"
    actions = project.conn.execute(
        "SELECT action, supersedes_id FROM review_action WHERE event_id=? ORDER BY id",
        (eid,)).fetchall()
    assert [a[0] for a in actions] == ["accept", "skip"] and actions[1][1] == actions[0][0] or \
        actions[1][1] is not None


def test_correct_with_free_text_and_skip_and_mark_empty(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute(
        "SELECT id FROM event WHERE priority_class='normal'").fetchone()[0]
    page = client.get(f"/events/{eid}").text
    review_post(client, eid, "correct", csrf_from(page), extra_labels="sambar, young")
    obs = project.conn.execute(
        "SELECT free_text_label FROM event_observation ORDER BY id").fetchall()
    assert [o[0] for o in obs] == ["sambar", "young"]
    assert project.conn.execute(
        "SELECT review_state FROM event WHERE id=?", (eid,)).fetchone()[0] == "corrected"


def test_skip_and_mark_empty_need_no_labels(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute(
        "SELECT id FROM event WHERE has_person=0 AND has_vehicle=0 LIMIT 1").fetchone()[0]
    for action, state in (("skip", "skipped"), ("mark_empty", "accepted")):
        page = client.get(f"/events/{eid}").text
        review_post(client, eid, action, csrf_from(page))
        assert project.conn.execute(
            "SELECT review_state FROM event WHERE id=?", (eid,)).fetchone()[0] == state


def test_accept_without_labels_is_refused(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute("SELECT id FROM event LIMIT 1").fetchone()[0]
    page = client.get(f"/events/{eid}").text
    resp = review_post(client, eid, "accept", csrf_from(page))
    assert resp.status_code == 400


def test_post_without_csrf_is_forbidden(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute("SELECT id FROM event LIMIT 1").fetchone()[0]
    resp = review_post(client, eid, "skip", csrf="wrong-token")
    assert resp.status_code == 403
    assert project.conn.execute(
        "SELECT count(*) FROM review_action").fetchone()[0] == 0


def test_restricted_event_hidden_from_ranger_visible_to_protection(webenv):
    project, client = webenv
    prot_event = project.conn.execute(
        "SELECT id FROM event WHERE has_person=1").fetchone()[0]
    login(client, "rani", "rani-password-1")
    body = client.get(f"/events/{prot_event}").text
    assert "Restricted image" in body and "/frames/" not in body.split("Suggestions")[0]
    client2 = TestClient(create_app(project))
    login(client2, "perumal", "perumal-password-1")
    body2 = client2.get(f"/events/{prot_event}").text
    assert "Restricted image" not in body2


def test_queue_labels_fused_score_and_coverage_badge(webenv):
    _, client = webenv
    login(client, "rani", "rani-password-1")
    body = client.get("/").text
    assert "fused score 1.31" not in body  # sanity: exact value not asserted, wording is
    assert "fused score" in body
    assert ("analysis partial" in body or "analysis none" in body)  # prominent, not hidden


def test_event_card_marks_incomplete_coverage_prominently(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute(
        "SELECT id FROM event WHERE analysis_coverage != 'complete' LIMIT 1").fetchone()[0]
    body = client.get(f"/events/{eid}").text
    assert "analysis" in body and "incomplete" in body.lower() or "partial" in body
    assert "do not treat as a complete review" in body


def test_restricted_frame_direct_url_by_role(webenv):
    project, client = webenv
    # Restricted event's frame, requested directly by URL.
    frame_id = project.conn.execute(
        """SELECT f.id FROM frame f JOIN media m ON m.id=f.media_id
           JOIN capture c ON c.media_id=m.id JOIN event_capture ec ON ec.capture_id=c.id
           JOIN event e ON e.id=ec.event_id WHERE e.has_person=1 LIMIT 1""").fetchone()[0]
    # Unauthenticated: redirected to login.
    anon = TestClient(create_app(project))
    assert anon.get(f"/frames/{frame_id}", follow_redirects=False).status_code == 303
    # Ranger: forbidden even though they are logged in.
    login(client, "rani", "rani-password-1")
    assert client.get(f"/frames/{frame_id}").status_code == 403
    # Protection role: allowed through the role check (file itself may 404 in this fixture,
    # but the access check must pass first).
    client2 = TestClient(create_app(project))
    login(client2, "perumal", "perumal-password-1")
    assert client2.get(f"/frames/{frame_id}").status_code != 403


def test_original_serving_route_also_checks_role(webenv):
    # An image capture's original is served through /frames (frame_relpath NULL); the same
    # restriction check applies to the original bytes.
    project, client = webenv
    frame_id = project.conn.execute(
        """SELECT f.id FROM frame f JOIN media m ON m.id=f.media_id
           JOIN capture c ON c.media_id=m.id JOIN event_capture ec ON ec.capture_id=c.id
           JOIN event e ON e.id=ec.event_id
           WHERE e.has_person=1 AND f.frame_relpath IS NULL LIMIT 1""").fetchone()
    if frame_id is not None:
        login(client, "rani", "rani-password-1")
        assert client.get(f"/frames/{frame_id[0]}").status_code == 403


def test_language_switch_sets_cookie_and_renders(webenv):
    _, client = webenv
    login(client, "rani", "rani-password-1")
    r = client.get("/lang/ta", follow_redirects=False)
    assert r.status_code == 303
    assert r.cookies.get("vanam_lang") == "ta"
    q = client.get("/")
    assert q.status_code == 200
    assert "<html lang='ta'>" in q.text
    # ta.json is an English placeholder pending verified translation (D-044)
    assert "Review queue" in q.text
    r = client.get("/lang/xx", follow_redirects=False)
    assert "vanam_lang" not in r.cookies
    r = client.get("/lang/en", follow_redirects=False)
    assert r.cookies.get("vanam_lang") == "en"
    q = client.get("/")
    assert "<html lang='en'>" in q.text


def test_language_links_present_and_offline(webenv):
    _, client = webenv
    login(client, "rani", "rani-password-1")
    q = client.get("/")
    assert "/lang/en" in q.text and "/lang/ta" in q.text
    # no external resources: the app must render fully offline
    assert "http://" not in q.text.replace("http://www.w3.org", "")
    assert "https://" not in q.text


def test_event_page_has_focus_frame_thumbstrip_and_sticky_controls(webenv):
    project, client = webenv
    # add captures close in time so they join event 1 as extra frames, regroup
    c1 = add_capture(project, utc=ts(10))
    add_detection(project, c1, "animal", 0.8)
    c2 = add_capture(project, utc=ts(20))
    add_detection(project, c2, "animal", 0.7)
    run = group_events(project).run_id
    fuse_events(project, run)
    login(client, "rani", "rani-password-1")
    multi = project.conn.execute(
        "SELECT event_id, count(*) AS n FROM event_capture GROUP BY event_id "
        "ORDER BY n DESC LIMIT 1").fetchone()
    assert multi["n"] >= 3
    r = client.get(f"/events/{multi['event_id']}")
    assert r.status_code == 200
    assert "focusbox" in r.text and "thumbstrip" in r.text
    assert "reviewbar" in r.text            # sticky review controls
    assert "frame 1 of" in r.text           # prev/next counter
    assert "ArrowLeft" in r.text and "ArrowRight" in r.text
    # exactly one full-size focus frame, not a vertical stack
    assert r.text.count("class='focusbox'") == 1
    # frames after the first are lazy thumbnails linking ?f=N
    assert "?f=1" in r.text
    r2 = client.get(f"/events/{multi['event_id']}?f=1")
    assert r2.status_code == 200 and "frame 2 of" in r2.text
    r3 = client.get(f"/events/{multi['event_id']}?f=99")  # out of range clamps
    assert r3.status_code == 200


def test_reject_prompts_for_identity_and_stays_negative_only(webenv):
    p, client = webenv
    login(client, 'rani', 'rani-password-1')
    body = client.get('/events/1').text
    assert 'value="reject"' in body
    response = client.post('/events/1/review', data={
        'csrf': csrf_from(body), 'action': 'reject', 'labels': ['deer']})
    assert 'What is it?' in response.text
    action = p.conn.execute("SELECT * FROM review_action ORDER BY id DESC").fetchone()
    assert action['action'] == 'reject'
    assert p.conn.execute('SELECT count(*) FROM event_observation').fetchone()[0] == 0
    assert p.conn.execute('SELECT count(*) FROM event_rejection').fetchone()[0] == 1


def test_box_specific_correction_validates_event_and_saves_link(webenv):
    p, client = webenv
    login(client, 'rani', 'rani-password-1')
    did = p.conn.execute('SELECT min(id) FROM detection').fetchone()[0]
    body = client.get('/events/1').text
    response = client.post('/events/1/review', data={
        'csrf': csrf_from(body), 'action': 'correct', 'extra_labels': 'elephant',
        'detection_id': str(did)})
    assert response.status_code == 200
    obs = p.conn.execute('SELECT * FROM event_observation ORDER BY id DESC').fetchone()
    assert obs['detection_id'] == did
    foreign = p.conn.execute('SELECT max(id) FROM detection').fetchone()[0]
    body = client.get('/events/1').text
    response = client.post('/events/1/review', data={
        'csrf': csrf_from(body), 'action': 'correct', 'extra_labels': 'elephant',
        'detection_id': str(foreign)})
    assert response.status_code == 400


def test_mock_banner_even_without_suggestions(webenv):
    p, client = webenv
    login(client, 'rani', 'rani-password-1')
    # Person-only event can have no species suggestions; it is still mock analysis.
    body = client.get('/events/2').text
    assert 'MOCK MODEL OUTPUT' in body


def test_hidden_restricted_blocks_content_assertions_server_side(webenv):
    p, client = webenv
    login(client, 'rani', 'rani-password-1')
    body = client.get('/events/2').text  # restricted: person detection, ranger role
    assert 'value="accept"' not in body and 'value="correct"' not in body
    assert 'value="reject"' not in body and 'value="mark_empty"' not in body
    assert 'value="skip"' in body
    token = csrf_from(body)
    before = p.conn.execute('SELECT count(*) FROM review_action').fetchone()[0]
    for blind in ('accept', 'reject', 'correct', 'mark_empty'):
        data = {'csrf': token, 'action': blind, 'labels': ['deer']}
        response = client.post('/events/2/review', data=data, follow_redirects=False)
        assert response.status_code == 400, blind
    # direct POST of a skip is allowed (routing, not a content claim)
    response = client.post('/events/2/review', data={'csrf': token, 'action': 'skip'})
    after = p.conn.execute('SELECT action FROM review_action').fetchall()
    assert len(after) == before + 1 and after[-1][0] == 'skip'
    assert p.conn.execute('SELECT count(*) FROM event_observation').fetchone()[0] == 0


def test_restricted_viewer_role_keeps_full_review_controls(webenv):
    _, client = webenv
    login(client, 'perumal', 'perumal-password-1')
    body = client.get('/events/2').text
    for action in ('accept', 'correct', 'skip', 'mark_empty'):
        assert f'value="{action}"' in body


def second_review_post(client, eid, csrf, labels):
    return client.post(f'/events/{eid}/second-review',
                       data={'csrf': csrf, 'labels': labels})


def test_second_review_agreement_flow(webenv):
    p, client = webenv
    eid = p.conn.execute(
        "SELECT id FROM event WHERE priority_class='normal'").fetchone()[0]
    login(client, 'rani', 'rani-password-1')
    page = client.get(f'/events/{eid}').text
    assert 'Independent second review' not in page  # no standing label yet
    review_post(client, eid, 'accept', csrf_from(page), labels=['deer'])
    page = client.get(f'/events/{eid}').text
    assert 'Independent second review' not in page  # own label: not independent
    resp = second_review_post(client, eid, csrf_from(page), 'deer')
    assert resp.status_code == 400 and 'independent' in resp.text
    login(client, 'perumal', 'perumal-password-1')
    page = client.get(f'/events/{eid}').text
    assert 'Independent second review' in page
    resp = second_review_post(client, eid, csrf_from(page), 'deer')
    assert resp.status_code == 200 and 'Agreement' in resp.text
    row = p.conn.execute('SELECT agrees FROM second_review WHERE event_id=?',
                         (eid,)).fetchone()
    assert row[0] == 1


def test_second_review_disagreement_invalidates_primary(webenv):
    p, client = webenv
    eid = p.conn.execute(
        "SELECT id FROM event WHERE priority_class='normal'").fetchone()[0]
    login(client, 'rani', 'rani-password-1')
    page = client.get(f'/events/{eid}').text
    review_post(client, eid, 'accept', csrf_from(page), labels=['deer'])
    login(client, 'perumal', 'perumal-password-1')
    page = client.get(f'/events/{eid}').text
    resp = second_review_post(client, eid, csrf_from(page), 'sambar')
    assert resp.status_code == 200 and 'Disagreement' in resp.text
    assert p.conn.execute('SELECT agrees FROM second_review WHERE event_id=?',
                          (eid,)).fetchone()[0] == 0
    rows = p.conn.execute("SELECT after_json FROM audit_log WHERE action='second_review' "
                          'AND entity_id=?', (eid,)).fetchall()
    assert rows and '"agrees": false' in rows[0][0]
    # disagreement invalidation lands on export items when they exist; none exported yet
    assert p.conn.execute(
        "SELECT count(*) FROM dataset_item_invalidation").fetchone()[0] == 0


def test_second_review_hidden_restricted_refused(webenv):
    p, client = webenv
    login(client, 'perumal', 'perumal-password-1')  # protection can view event 2
    page = client.get('/events/2').text
    review_post(client, 2, 'accept', csrf_from(page), labels=['person'])
    login(client, 'rani', 'rani-password-1')  # ranger: hidden from restricted imagery
    body = client.get('/events/2').text
    assert 'Independent second review' not in body
    resp = second_review_post(client, 2, csrf_from(body), 'person')
    assert resp.status_code == 400 and 'blind' in resp.text
    assert p.conn.execute('SELECT count(*) FROM second_review').fetchone()[0] == 0
