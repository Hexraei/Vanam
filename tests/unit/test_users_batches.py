"""Users (scrypt passwords, lockout) and partial-batch acknowledgement."""

from __future__ import annotations

import pytest

from vanam.batches import BatchError, acknowledge_batch, list_batches
from vanam.ingest import run as run_mod
from vanam.ingest.run import ingest
from vanam.users import MAX_FAILED_ATTEMPTS, AuthError, UserError, add_user, authenticate


def test_password_is_stored_hashed_with_scrypt(project):
    add_user(project, "ravi", "range_officer", "correct horse battery")
    stored = project.conn.execute("SELECT password_hash FROM app_user").fetchone()[0]
    assert stored.startswith("scrypt$") and "correct horse" not in stored


def test_short_passwords_and_pins_are_refused(project):
    with pytest.raises(UserError, match="at least"):
        add_user(project, "ravi", "ranger", "1234")


def test_authenticate_returns_user_and_resets_failures(project):
    uid = add_user(project, "ravi", "ranger", "correct horse battery")
    with pytest.raises(AuthError):
        authenticate(project, "ravi", "wrong password")
    assert authenticate(project, "ravi", "correct horse battery").id == uid
    assert project.conn.execute("SELECT failed_attempts FROM app_user").fetchone()[0] == 0


def test_repeated_failures_lock_the_account(project):
    add_user(project, "ravi", "ranger", "correct horse battery")
    for _ in range(MAX_FAILED_ATTEMPTS):
        with pytest.raises(AuthError):
            authenticate(project, "ravi", "wrong password")
    with pytest.raises(AuthError, match="locked"):
        authenticate(project, "ravi", "correct horse battery")


def test_locked_account_still_runs_a_password_check(project, monkeypatch):
    from vanam import users
    add_user(project, "ravi", "ranger", "correct horse battery")
    for _ in range(MAX_FAILED_ATTEMPTS):
        with pytest.raises(AuthError):
            authenticate(project, "ravi", "wrong password")
    calls = []
    real = users.check_password
    monkeypatch.setattr(users, "check_password",
                        lambda pw, stored: calls.append(pw) or real(pw, stored))
    with pytest.raises(users.AccountLocked):
        authenticate(project, "ravi", "correct horse battery")
    assert calls == ["correct horse battery"]


def test_unknown_user_fails_like_a_wrong_password(project):
    with pytest.raises(AuthError, match="invalid"):
        authenticate(project, "nobody", "whatever password")


def _partial_batch(project, card, monkeypatch):
    target = card.images[0]
    real = run_mod.sha256_file
    monkeypatch.setattr(run_mod, "sha256_file",
                        lambda p: (_ for _ in ()).throw(OSError("bad")) if p == target
                        else real(p))
    result = ingest(project, card.root)
    monkeypatch.undo()
    assert result.status == "partial"
    return result.batch_id


def test_partial_batch_needs_acknowledgement(project, card, monkeypatch):
    bid = _partial_batch(project, card, monkeypatch)
    [b] = list_batches(project.conn)
    assert b.id == bid and b.needs_acknowledgement
    assert b.counts["source_unreadable"] == 1


def test_complete_batch_needs_no_acknowledgement(project, card):
    ingest(project, card.root)
    [b] = list_batches(project.conn)
    assert not b.needs_acknowledgement


def test_acknowledgement_is_recorded_and_audited(project, card, monkeypatch):
    bid = _partial_batch(project, card, monkeypatch)
    user = add_user(project, "ravi", "range_officer", "correct horse battery")
    acknowledge_batch(project, bid, user_id=user, actor="user:ravi")
    [b] = list_batches(project.conn)
    assert not b.needs_acknowledgement and b.acknowledged_by == "ravi"
    n = project.conn.execute("SELECT count(*) FROM audit_log WHERE action='batch_acknowledged' "
                             "AND entity_id=?", (bid,)).fetchone()[0]
    assert n == 1


def test_acknowledged_partial_batch_is_not_resumed(project, card, monkeypatch):
    bid = _partial_batch(project, card, monkeypatch)
    user = add_user(project, "ravi", "range_officer", "correct horse battery")
    acknowledge_batch(project, bid, user_id=user, actor="user:ravi")
    again = ingest(project, card.root)
    assert again.batch_id != bid and not again.resumed


def test_complete_batch_cannot_be_acknowledged(project, card):
    result = ingest(project, card.root)
    user = add_user(project, "ravi", "range_officer", "correct horse battery")
    with pytest.raises(BatchError, match="complete"):
        acknowledge_batch(project, result.batch_id, user_id=user, actor="user:ravi")


def test_rangers_cannot_acknowledge_partial_batches(project, card, monkeypatch):
    bid = _partial_batch(project, card, monkeypatch)
    user = add_user(project, "kumar", "ranger", "correct horse battery")
    with pytest.raises(BatchError, match="range_officer"):
        acknowledge_batch(project, bid, user_id=user, actor="user:kumar")
