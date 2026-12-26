"""A decision is saved whole or not at all (DECISIONS D-073). The connection is in autocommit
mode, so only vanam.db.repo.transaction opens a real transaction; `with conn:` opens none."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import vanam
from vanam import review, second_review
from vanam.archive import policy
from vanam.review import ReviewError, record_review, undo_last
from vanam.second_review import record_second_review

TABLES = ("review_action", "event_observation", "event_rejection", "second_review",
          "dataset_item_invalidation", "audit_log")


def everything(project):
    got = {t: project.conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}
    got["events"] = [tuple(r) for r in project.conn.execute("SELECT * FROM event ORDER BY id")]
    got["runs"] = [tuple(r) for r in project.conn.execute("SELECT * FROM grouping_run")]
    return got


def uid(project, name):
    return project.conn.execute("SELECT id FROM app_user WHERE name=?", (name,)).fetchone()[0]


def deer(project):
    return project.conn.execute(
        "SELECT event_id, id FROM event_suggestion WHERE label='deer'").fetchone()


def fail(*args, **kwargs):
    raise RuntimeError("power cut")


def test_failed_review_save_leaves_nothing_behind(webenv, monkeypatch):
    project, _ = webenv
    before = everything(project)
    monkeypatch.setattr(review, "audit", fail)      # the last write of the save
    with pytest.raises(RuntimeError):
        record_review(project, deer(project)[0], "accept", user_id=uid(project, "rani"),
                      labels=["deer"])
    assert everything(project) == before


def test_refused_rejection_leaves_nothing_behind(webenv):
    project, _ = webenv
    before = everything(project)
    with pytest.raises(ReviewError):
        record_review(project, deer(project)[0], "reject", user_id=uid(project, "rani"),
                      rejected_suggestion_ids=[deer(project)[1], 99999])
    assert everything(project) == before


def test_failed_undo_keeps_the_decision_and_history_only_grows(webenv, monkeypatch):
    project, _ = webenv
    eid, rani = deer(project)[0], uid(project, "rani")
    first = record_review(project, eid, "mark_empty", user_id=rani)
    before = everything(project)
    with monkeypatch.context() as mp:
        mp.setattr(review, "audit", fail)
        with pytest.raises(RuntimeError):
            undo_last(project, eid, user_id=rani)
    assert everything(project) == before
    undo = undo_last(project, eid, user_id=rani)
    rows = project.conn.execute("SELECT id, supersedes_id FROM review_action WHERE event_id=? "
                                "ORDER BY id", (eid,)).fetchall()
    assert [tuple(r) for r in rows] == [(first, None), (undo, first)]


def test_failed_second_review_leaves_nothing_behind(webenv, monkeypatch):
    project, _ = webenv
    eid = deer(project)[0]
    record_review(project, eid, "accept", user_id=uid(project, "rani"), labels=["deer"])
    before = everything(project)
    monkeypatch.setattr(second_review, "audit", fail)
    with pytest.raises(RuntimeError):
        record_second_review(project, eid, user_id=uid(project, "perumal"), labels=["gaur"])
    assert everything(project) == before


def test_failed_restore_from_archive_leaves_nothing_behind(webenv, monkeypatch):
    project, _ = webenv
    eid = deer(project)[0]
    project.conn.execute("UPDATE event SET review_state='archived_auto' WHERE id=?", (eid,))
    before = everything(project)
    monkeypatch.setattr(policy, "audit", fail)
    with pytest.raises(RuntimeError):
        policy.restore_event(project, eid, user_id=uid(project, "rani"), actor="t")
    assert everything(project) == before


def test_no_code_relies_on_a_transaction_that_is_never_opened():
    root = Path(vanam.__file__).parent
    found = [f"{p.relative_to(root).as_posix()}:{n}"
             for p in sorted(root.rglob("*.py")) if "web" not in p.relative_to(root).parts
             for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
             if re.match(r"\s*with\s+[\w.]*conn\s*:", line)]
    assert found == []
