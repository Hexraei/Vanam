"""Seeded independent-review sample and agreement ledger, no automatic truth claims."""
from __future__ import annotations

import json
import random

from vanam.datasets import invalidate_action
from vanam.db.repo import audit, transaction
from vanam.project import Project
from vanam.review import ReviewError, _latest_action
from vanam.species import canonical_label
from vanam.timeutil import now_utc


def _eligible(p: Project) -> list[int]:
    """Active-run events whose standing decision is a human accept or correct."""
    eligible = []
    for row in p.conn.execute("SELECT e.id FROM event e JOIN grouping_run g "
                              "ON g.id=e.grouping_run_id WHERE g.status='active' ORDER BY e.id"):
        action = _latest_action(p.conn, row['id'])
        if action and action['action'] in ('accept', 'correct'):
            eligible.append(row['id'])
    return eligible


def sample_reviews(p: Project, *, size: int, seed: int) -> list[int]:
    if size < 1:
        raise ReviewError('positive sample size required')
    eligible = _eligible(p)
    return random.Random(seed).sample(eligible, min(size, len(eligible)))


def draw_sample(p: Project, *, size: int, seed: int, user_id: int | None) -> list[int]:
    """Draw and persist a seeded sample from eligible events not already assigned."""
    if size < 1:
        raise ReviewError('positive sample size required')
    assigned = {r[0] for r in p.conn.execute("SELECT event_id FROM second_review_assignment")}
    eligible = [e for e in _eligible(p) if e not in assigned]
    drawn = random.Random(seed).sample(eligible, min(size, len(eligible)))
    at = now_utc()
    with transaction(p.conn):
        for eid in drawn:
            p.conn.execute(
                "INSERT INTO second_review_assignment(event_id, drawn_by, drawn_at, seed) "
                "VALUES (?, ?, ?, ?)", (eid, user_id, at, seed))
        audit(p.conn, f'user:{user_id}' if user_id else 'cli', 'second_review_sample',
              'event', None, after={'seed': seed, 'size': size, 'drawn': drawn})
    return drawn


def awaiting_second_review(p: Project, *, user_id: int) -> list[int]:
    """Assigned events with no second review yet whose standing accept/correct is by another
    user, in assignment order."""
    # One statement: the standing action is the newest one that is neither an undo marker
    # nor undone (same rule as review._latest_action).
    return [r[0] for r in p.conn.execute(
        """SELECT a.event_id FROM second_review_assignment a
           JOIN review_action ra ON ra.id = (
               SELECT r.id FROM review_action r
               WHERE r.event_id = a.event_id AND r.supersedes_id IS NULL
                 AND NOT EXISTS (SELECT 1 FROM review_action n WHERE n.supersedes_id = r.id)
               ORDER BY r.id DESC LIMIT 1)
           WHERE NOT EXISTS (SELECT 1 FROM second_review s WHERE s.event_id = a.event_id)
             AND ra.action IN ('accept', 'correct') AND ra.user_id != ?
           ORDER BY a.id""", (user_id,))]


def record_second_review(p: Project, event_id: int, *, user_id: int, labels: list[str]) -> bool:
    primary = _latest_action(p.conn, event_id)
    if primary is None or primary['action'] not in ('accept', 'correct'):
        raise ReviewError('event needs a standing human label')
    if primary['user_id'] == user_id:
        raise ReviewError('second reviewer must be independent of the first reviewer')
    if not p.conn.execute('SELECT 1 FROM app_user WHERE id=?', (user_id,)).fetchone():
        raise ReviewError('reviewer not found')
    expected = {r[0] for r in p.conn.execute(
        "SELECT COALESCE(s.scientific_name,eo.free_text_label) FROM event_observation eo "
        "LEFT JOIN species s ON s.id=eo.species_id WHERE eo.review_action_id=?",
        (primary['id'],))}
    agrees = ({canonical_label(p.conn, x) for x in expected}
              == {canonical_label(p.conn, x) for x in labels})
    with transaction(p.conn):
        p.conn.execute(
            'INSERT INTO second_review(event_id,primary_action_id,reviewer_id,'
            'labels_json,agrees,at) '
            'VALUES (?,?,?,?,?,?)',
            (event_id, primary['id'], user_id, json.dumps(labels), int(agrees), now_utc()))
        if not agrees:
            invalidate_action(p.conn, primary['id'], reason='second_reviewer_disagrees',
                              user_id=user_id)
        audit(p.conn, f'user:{user_id}', 'second_review', 'event', event_id,
              after={'primary_action': primary['id'], 'agrees': agrees, 'labels': labels})
    return agrees
