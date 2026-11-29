"""Review domain for the React app: role-filtered queue, skipped list, counts, canonical labels."""
from __future__ import annotations

import pytest

from vanam.review import (
    ReviewError,
    event_is_restricted,
    queue_events,
    record_review,
)
from vanam.second_review import record_second_review

AXIS_SPECIESNET = ("5c7ce479-0000-4000-8000-000000000000;mammalia;cetartiodactyla;cervidae;"
                   "axis;axis;chital")


def user_id(project, name):
    return project.conn.execute("SELECT id FROM app_user WHERE name=?", (name,)).fetchone()[0]


def event_id(project, priority):
    return project.conn.execute(
        "SELECT id FROM event WHERE priority_class=?", (priority,)).fetchone()[0]


def test_event_is_restricted_for_person_event(webenv):
    project, _ = webenv
    assert event_is_restricted(project.conn, event_id(project, "protection")) is True
    assert event_is_restricted(project.conn, event_id(project, "normal")) is False


def test_ranger_queue_excludes_restricted(webenv):
    project, _ = webenv
    ids = [q.event_id for q in queue_events(project, role="ranger")]
    assert ids == [event_id(project, "normal")]


def test_protection_queue_has_restricted_first(webenv):
    project, _ = webenv
    ids = [q.event_id for q in queue_events(project, role="protection")]
    assert ids == [event_id(project, "protection"), event_id(project, "normal")]


def test_no_role_keeps_every_event(webenv):
    project, _ = webenv
    assert len(queue_events(project)) == 2


def test_skipped_state_lists_skipped_events(webenv):
    project, _ = webenv
    eid = event_id(project, "normal")
    record_review(project, eid, "skip", user_id=user_id(project, "rani"))
    assert [q.event_id for q in queue_events(project, state="skipped", role="ranger")] == [eid]
    assert queue_events(project, state="pending", role="ranger") == []


def test_unknown_state_refused(webenv):
    project, _ = webenv
    with pytest.raises(ReviewError):
        queue_events(project, state="archived")


def test_camera_filter(webenv):
    project, _ = webenv
    assert len(queue_events(project, role="protection", camera="NOPE")) == 0


def test_counts_saved_on_observation(webenv):
    project, _ = webenv
    eid = event_id(project, "normal")
    action = record_review(project, eid, "accept", user_id=user_id(project, "rani"),
                           labels=["deer"], counts={"deer": 3})
    row = project.conn.execute(
        "SELECT count_note FROM event_observation WHERE review_action_id=?", (action,)).fetchone()
    assert row["count_note"] == 3


def test_zero_count_refused(webenv):
    project, _ = webenv
    with pytest.raises(ReviewError, match="count"):
        record_review(project, event_id(project, "normal"), "accept",
                      user_id=user_id(project, "rani"), labels=["deer"], counts={"deer": 0})
    assert project.conn.execute("SELECT count(*) FROM review_action").fetchone()[0] == 0


def test_second_review_agrees_across_label_formats(webenv):
    project, _ = webenv
    eid = event_id(project, "normal")
    record_review(project, eid, "correct", user_id=user_id(project, "rani"),
                  labels=[AXIS_SPECIESNET])
    assert record_second_review(project, eid, user_id=user_id(project, "perumal"),
                                labels=["axis axis"]) is True


def test_second_review_still_detects_disagreement(webenv):
    project, _ = webenv
    eid = event_id(project, "normal")
    record_review(project, eid, "correct", user_id=user_id(project, "rani"),
                  labels=[AXIS_SPECIESNET])
    assert record_second_review(project, eid, user_id=user_id(project, "perumal"),
                                labels=["sus scrofa"]) is False
