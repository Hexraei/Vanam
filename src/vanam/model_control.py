"""Local candidate evaluation and manual activation ledger. No training or auto-switching.

Predictions are supplied by explicit evaluated candidate ids. Event-level classification
metrics do not establish box-level detector recall or an overall frame miss rate.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from typing import Any

from vanam.archive.audit_sample import wilson_interval
from vanam.datasets import reconcile_invalidations
from vanam.db.repo import audit, transaction
from vanam.project import Project
from vanam.review import _latest_action
from vanam.splits import event_split
from vanam.timeutil import now_utc


class ControlError(Exception):
    pass


def register_candidate(p: Project, *, name: str, version: str, role: str,
                       weights_sha256: str, licence_chain_ok: bool = False) -> int:
    if role not in ('detector', 'classifier') or not name.strip() or not version.strip():
        raise ControlError('candidate name, version and detector/classifier role required')
    if len(weights_sha256) != 64 or any(c not in '0123456789abcdef' for c in weights_sha256):
        raise ControlError('weights SHA256 must be 64 lowercase hex characters')
    with transaction(p.conn):
        cur = p.conn.execute(
            "INSERT INTO candidate_model(package_name,package_version,role,weights_sha256,"
            "licence_chain_ok,status,created_at) VALUES (?,?,?,?,?,'proposed',?)",
            (name, version, role, weights_sha256, int(licence_chain_ok), now_utc()))
        assert cur.lastrowid is not None
        audit(p.conn, 'cli', 'candidate_registered', 'candidate_model', cur.lastrowid,
              after={'name': name, 'version': version, 'licence_chain_ok': licence_chain_ok})
        return cur.lastrowid


def _frozen(p: Project) -> dict[int, tuple[set[str], str, int]]:
    reconcile_invalidations(p)
    truth = {}
    for e in p.conn.execute(
        "SELECT e.* FROM event e JOIN grouping_run g ON g.id=e.grouping_run_id "
        "WHERE g.status='active' ORDER BY e.id").fetchall():
        if event_split(p.conn, e['id']) != 'test_frozen':
            continue
        action = _latest_action(p.conn, e['id'])
        if not action or action['action'] not in ('accept', 'correct', 'mark_empty'):
            continue
        invalid = p.conn.execute(
            "SELECT 1 FROM dataset_item di JOIN dataset_item_invalidation inv ON "
            "inv.dataset_item_id=di.id WHERE di.review_action_id=?", (action['id'],)).fetchone()
        if invalid:
            continue
        labels = {r[0] for r in p.conn.execute(
            "SELECT COALESCE(s.scientific_name,eo.free_text_label) FROM event_observation eo "
            "LEFT JOIN species s ON s.id=eo.species_id WHERE eo.review_action_id=? "
            "AND eo.detection_id IS NULL",
            (action['id'],))}
        if action['action'] != 'mark_empty' and not labels:
            continue  # crop labels do not establish the full event label set
        disagreed = p.conn.execute(
            'SELECT 1 FROM second_review WHERE primary_action_id=? AND agrees=0',
            (action['id'],)).fetchone()
        if disagreed:
            continue
        truth[e['id']] = (labels, str(e['camera_id']), action['id'])
    return truth


def truth_snapshot(truth: dict[int, tuple[set[str], str, int]]) -> dict[str, Any]:
    return {str(eid): {'labels': sorted(v[0]), 'camera': v[1], 'action_id': v[2]}
            for eid, v in truth.items()}


def truth_snapshot_sha256(truth: dict[int, tuple[set[str], str, int]]) -> str:
    return hashlib.sha256(json.dumps(truth_snapshot(truth), sort_keys=True).encode()).hexdigest()


def _metrics(truth: dict[int, tuple[set[str], str, int]], predictions: dict[int, list[str]]) \
        -> dict[str, Any]:
    correct = 0
    missed = 0
    positive = 0
    classes: dict[str, Counter[str]] = {}
    cameras: dict[str, Counter[str]] = {}
    confusion: Counter[tuple[str, str]] = Counter()
    for eid, (expected, camera, _aid) in truth.items():
        actual = set(predictions[eid])
        correct += actual == expected
        positive += bool(expected)
        missed += bool(expected) and not actual
        cameras.setdefault(camera, Counter()).update(n=1, correct=int(actual == expected))
        for label in actual | expected:
            counts = classes.setdefault(label, Counter())
            counts.update(tp=int(label in actual and label in expected),
                          fp=int(label in actual and label not in expected),
                          fn=int(label in expected and label not in actual))
        for wanted in expected - actual:
            for got in actual - expected:
                confusion[(wanted, got)] += 1
    per_class = {}
    for label, counts in classes.items():
        tp, fp, fn = counts['tp'], counts['fp'], counts['fn']
        per_class[label] = dict(counts, precision=tp / (tp + fp) if tp + fp else None,
                               recall=tp / (tp + fn) if tp + fn else None,
                               recall_ci95=wilson_interval(tp, tp + fn) if tp + fn else None)
    return {'n': len(truth), 'exact_event_accuracy': correct / len(truth),
            'accuracy_ci95': wilson_interval(correct, len(truth)),
            'animal_events': positive, 'missed_animal_events': missed,
            'event_miss_rate': missed / positive if positive else None,
            'per_class': per_class,
            'by_camera': {cam: dict(v, accuracy=v['correct'] / v['n'])
                          for cam, v in cameras.items()},
            'confusions': [{'expected': a, 'predicted': b, 'n': n}
                           for (a, b), n in confusion.most_common(20)],
            'calibration_diagnostics': {'available': False,
                                        'reason': 'no score probabilities supplied; not fitted'},
            'scope': 'Human-confirmed event labels; not box recall, '
                     'frame miss rate or field validation'}


def compare_models(p: Project, *, a: int, b: int, predictions_a: dict[int, list[str]],
                   predictions_b: dict[int, list[str]], min_accuracy: float,
                   max_regression: float, user_id: int | None,
                   prediction_sets: tuple[int, int] | None = None) -> int:
    if any(not math.isfinite(v) or not 0 <= v <= 1 for v in (min_accuracy, max_regression)):
        raise ControlError('explicit finite accuracy/regression targets between 0 and 1 required')
    ca = p.conn.execute('SELECT * FROM candidate_model WHERE id=?', (a,)).fetchone()
    cb = p.conn.execute('SELECT * FROM candidate_model WHERE id=?', (b,)).fetchone()
    if ca is None or cb is None or ca['role'] != cb['role']:
        raise ControlError('two registered candidates of the same role required')
    if ca['role'] != 'classifier':
        raise ControlError('detector comparison needs box/frame ground truth; '
                           'event labels are insufficient')
    truth = _frozen(p)
    if not truth:
        raise ControlError('no labelled frozen test events; never substitute training/calibration')
    set_evidence: list[dict[str, Any]] = []
    if prediction_sets is not None:
        from vanam.predictions import load_prediction_set
        expected_sha = truth_snapshot_sha256(truth)
        loaded = []
        for pid, expected_candidate in zip(prediction_sets, (a, b), strict=True):
            row, stored = load_prediction_set(p, pid)
            if row['candidate_id'] != expected_candidate:
                raise ControlError('prediction_set does not belong to the compared candidate')
            if row['role'] != 'classifier':
                raise ControlError('prediction_set role mismatch')
            if row['truth_snapshot_sha256'] != expected_sha:
                raise ControlError('prediction_set was generated against different frozen truth; '
                                   'regenerate after label/split changes')
            loaded.append((row, stored))
        predictions_a = loaded[0][1]
        predictions_b = loaded[1][1]
        set_evidence = [{'id': r['id'], 'candidate_id': r['candidate_id'],
                         'weights_sha256': r['weights_sha256'],
                         'truth_snapshot_sha256': r['truth_snapshot_sha256'],
                         'predictions_sha256': r['predictions_sha256'],
                         'model_run_id': r['model_run_id'],
                         'generator_version': r['generator_version']} for r, _ in loaded]
    if set(predictions_a) != set(truth) or set(predictions_b) != set(truth):
        raise ControlError('prediction coverage must exactly match all eligible frozen events')
    for predictions in (predictions_a, predictions_b):
        if any(not isinstance(v, list) or any(not isinstance(s, str) or not s for s in v)
               for v in predictions.values()):
            raise ControlError('predictions must be lists of nonempty label strings')
    ma, mb = _metrics(truth, predictions_a), _metrics(truth, predictions_b)
    passed = (mb['exact_event_accuracy'] >= min_accuracy
              and mb['exact_event_accuracy'] >= ma['exact_event_accuracy'] - max_regression
              and mb['missed_animal_events'] <= ma['missed_animal_events'])
    evidence = {'active': ma, 'candidate': mb, 'prediction_sets': set_evidence,
                'targets': {'min_accuracy': min_accuracy,
                'max_regression': max_regression, 'missed_animal_events': 'no worse'},
                'frozen_items': {str(eid): {'labels': sorted(v[0]), 'action_id': v[2]}
                                 for eid, v in truth.items()},
                'prediction_sha256': [hashlib.sha256(json.dumps(pred, sort_keys=True).encode())
                                      .hexdigest() for pred in (predictions_a, predictions_b)],
                'predictions_a': predictions_a, 'predictions_b': predictions_b,
                'candidate_weights_sha256': cb['weights_sha256'],
                'baseline_weights_sha256': ca['weights_sha256']}
    with transaction(p.conn):
        cur = p.conn.execute(
            "INSERT INTO evaluation_result(candidate_id,compared_to_candidate_id,test_set,"
            "metrics_json,passed,evaluated_at,evaluated_by) VALUES (?,?,'frozen',?,?,?,?)",
            (b, a, json.dumps(evidence, sort_keys=True), int(passed), now_utc(), user_id))
        p.conn.execute('UPDATE candidate_model SET status=? WHERE id=?',
                       ('passed' if passed else 'failed', b))
        audit(p.conn, f'user:{user_id}', 'model_compared', 'candidate_model', b,
              after={'evaluation_id': cur.lastrowid, 'passed': passed})
        assert cur.lastrowid is not None
        return cur.lastrowid


def _officer(p: Project, user_id: int) -> None:
    row = p.conn.execute('SELECT role FROM app_user WHERE id=?', (user_id,)).fetchone()
    if row is None or row['role'] not in ('range_officer', 'admin'):
        raise ControlError('range officer or admin required')


def activate(p: Project, candidate: int, *, user_id: int, reason: str = 'manual adoption') -> int:
    _officer(p, user_id)
    model = p.conn.execute('SELECT * FROM candidate_model WHERE id=?', (candidate,)).fetchone()
    if model is None:
        raise ControlError('candidate not found')
    if not model['licence_chain_ok']:
        raise ControlError('unclear licence chain blocks activation')
    evaluation = p.conn.execute(
        "SELECT er.* FROM evaluation_result er WHERE er.candidate_id=? AND er.passed=1 "
        "AND NOT EXISTS (SELECT 1 FROM evaluation_invalidation inv WHERE "
        "inv.evaluation_id=er.id) ORDER BY er.id DESC LIMIT 1", (candidate,)).fetchone()
    if evaluation is None:
        raise ControlError('a passed, non-invalidated frozen evaluation is required')
    metrics = json.loads(evaluation['metrics_json'])
    truth = _frozen(p)
    recorded = {int(k): v for k, v in metrics['frozen_items'].items()}
    current = {eid: {'labels': sorted(v[0]), 'action_id': v[2]} for eid, v in truth.items()}
    if current != recorded or model['weights_sha256'] != metrics['candidate_weights_sha256']:
        raise ControlError('evaluation is stale after label, split or model change')
    sets = metrics.get('prediction_sets') or []
    if len(sets) != 2:
        raise ControlError('activation requires an evaluation built from trusted prediction_set '
                           'rows generated by vanam model predict, not user-authored JSON alone')
    from vanam.predictions import load_prediction_set
    expected_sha = truth_snapshot_sha256(_frozen(p))
    for entry in sets:
        row, _stored = load_prediction_set(p, entry['id'])
        if row['truth_snapshot_sha256'] != expected_sha:
            raise ControlError('trusted predictions are stale against current frozen truth; '
                               'regenerate and re-evaluate')
        if row['candidate_id'] not in (candidate, evaluation['compared_to_candidate_id']):
            raise ControlError('trusted predictions do not cover the compared models')
    prev = p.conn.execute('SELECT candidate_id FROM model_activation WHERE role=? '
                          'ORDER BY id DESC LIMIT 1', (model['role'],)).fetchone()
    if prev and evaluation['compared_to_candidate_id'] != prev[0]:
        raise ControlError('evaluation baseline is not the current active model')
    with transaction(p.conn):
        p.conn.execute(
            'INSERT INTO model_activation(role,candidate_id,previous_candidate_id,activated_by,'
            'activated_at,reason) VALUES (?,?,?,?,?,?)',
            (model['role'], candidate, prev[0] if prev else None, user_id, now_utc(), reason))
        p.conn.execute("UPDATE candidate_model SET status='active' WHERE id=?", (candidate,))
        audit(p.conn, f'user:{user_id}', 'model_activated', 'candidate_model', candidate,
              after={'previous': prev[0] if prev else None, 'evaluation': evaluation['id']})
    return candidate


def rollback(p: Project, role: str, *, user_id: int) -> int:
    _officer(p, user_id)
    last = p.conn.execute('SELECT * FROM model_activation WHERE role=? ORDER BY id DESC LIMIT 1',
                          (role,)).fetchone()
    if last is None or last['previous_candidate_id'] is None:
        raise ControlError('no previous model to restore')
    previous = last['previous_candidate_id']
    # Rollback records a manual return to the retained prior package, without refitting.
    with transaction(p.conn):
        p.conn.execute(
            'INSERT INTO model_activation(role,candidate_id,previous_candidate_id,activated_by,'
            'activated_at,reason) VALUES (?,?,?,?,?,?)',
            (role, previous, last['candidate_id'], user_id, now_utc(), 'rollback'))
        audit(p.conn, f'user:{user_id}', 'model_rollback', 'candidate_model', previous,
              after={'from': last['candidate_id']})
    return int(previous)
