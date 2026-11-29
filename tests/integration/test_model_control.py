"""Model gates are manual, role-bound, licence-bound and reversible."""
import json

import pytest
from test_calibration import sample  # noqa: F401
from test_datasets import labelled  # noqa: F401
from test_splits import sproject  # noqa: F401

from vanam.model_control import (
    ControlError,
    _frozen,
    activate,
    compare_models,
    register_candidate,
    rollback,
    truth_snapshot_sha256,
)


def candidate(p, name, ok=True):
    return register_candidate(p, name=name, version='1', role='classifier',
                              weights_sha256=('a' if name == 'old' else 'b') * 64,
                              licence_chain_ok=ok)


def _synthetic_set(p, candidate_id, weights):
    truth = _frozen(p)
    payload = {'schema_version': 1, 'candidate_id': candidate_id,
               'truth_snapshot_sha256': truth_snapshot_sha256(truth),
               'predictions': {str(k): sorted(v[0]) for k, v in truth.items()}}
    import hashlib as _h
    sha = _h.sha256(json.dumps(payload['predictions'], sort_keys=True).encode()).hexdigest()
    cur = p.conn.execute(
        "INSERT INTO prediction_set(candidate_id, role, generated_at, generated_by, "
        "generator_version, schema_version, weights_sha256, truth_snapshot_sha256, "
        "predictions_json, predictions_sha256, model_run_id) VALUES (?, 'classifier', "
        "'2026-01-01', NULL, 'vanam-predict-1', 1, ?, ?, ?, ?, NULL)",
        (candidate_id, weights, payload['truth_snapshot_sha256'],
         json.dumps(payload, sort_keys=True), sha))
    return cur.lastrowid


def compare(p, a, b):
    eid = p.conn.execute('SELECT id FROM event').fetchone()[0]
    p.conn.execute("UPDATE split_assignment SET split='test_frozen'")
    p.conn.commit()
    weights = {r['id']: r['weights_sha256'] for r in p.conn.execute(
        'SELECT id, weights_sha256 FROM candidate_model')}
    sa = _synthetic_set(p, a, weights[a])
    sb = _synthetic_set(p, b, weights[b])
    return compare_models(p, a=a, b=b, predictions_a={eid: ['elephant']},
                          predictions_b={eid: ['elephant']},
                          min_accuracy=0.5, max_regression=0, user_id=None,
                          prediction_sets=(sa, sb))


def test_raw_json_evaluation_cannot_activate(labelled):  # noqa: F811
    p, eid, aid, uid = labelled
    a, b = candidate(p, 'old'), candidate(p, 'new')
    p.conn.execute("UPDATE app_user SET role='range_officer' WHERE id=?", (uid,))
    p.conn.execute("UPDATE split_assignment SET split='test_frozen'")
    p.conn.commit()
    compare_models(p, a=a, b=b, predictions_a={eid: ['elephant']},
                   predictions_b={eid: ['elephant']}, min_accuracy=0.5,
                   max_regression=0, user_id=None)
    with pytest.raises(ControlError, match='trusted prediction_set'):
        activate(p, b, user_id=uid)


def test_activation_needs_officer_and_passed_gate(labelled):  # noqa: F811
    p, eid, aid, uid = labelled
    a, b = candidate(p, 'old'), candidate(p, 'new')
    with pytest.raises(ControlError, match='officer'):
        activate(p, a, user_id=uid)
    p.conn.execute("UPDATE app_user SET role='range_officer' WHERE id=?", (uid,))
    p.conn.commit()
    with pytest.raises(ControlError, match='evaluation'):
        activate(p, b, user_id=uid)
    compare(p, a, b)
    activate(p, b, user_id=uid)
    assert p.conn.execute('SELECT candidate_id FROM model_activation').fetchone()[0] == b
    assert p.conn.execute("SELECT 1 FROM audit_log WHERE action='model_activated'").fetchone()


def test_unclear_licence_blocks_even_with_passed_eval(labelled):  # noqa: F811
    p, eid, aid, uid = labelled
    a, b = candidate(p, 'old'), candidate(p, 'new', ok=False)
    p.conn.execute("UPDATE app_user SET role='range_officer' WHERE id=?", (uid,))
    p.conn.commit()
    compare(p, a, b)
    with pytest.raises(ControlError, match='licence'):
        activate(p, b, user_id=uid)


def test_rollback_restores_previous_model(labelled):  # noqa: F811
    p, eid, aid, uid = labelled
    a, b = candidate(p, 'old'), candidate(p, 'new')
    p.conn.execute("UPDATE app_user SET role='range_officer' WHERE id=?", (uid,))
    p.conn.commit()
    compare(p, b, a)
    activate(p, a, user_id=uid)
    compare(p, a, b)
    activate(p, b, user_id=uid)
    assert rollback(p, 'classifier', user_id=uid) == a
    row = p.conn.execute('SELECT candidate_id FROM model_activation ORDER BY id DESC').fetchone()
    assert row[0] == a


def test_comparison_requires_frozen_and_exact_coverage(labelled):  # noqa: F811
    p, eid, aid, uid = labelled
    a, b = candidate(p, 'old'), candidate(p, 'new')
    p.conn.execute("UPDATE split_assignment SET split='train'")
    p.conn.commit()
    with pytest.raises(ControlError, match='frozen'):
        compare_models(p, a=a, b=b, predictions_a={eid: ['elephant']},
                       predictions_b={eid: ['elephant']}, min_accuracy=0.5,
                       max_regression=0, user_id=None)
    p.conn.execute("UPDATE split_assignment SET split='test_frozen'")
    p.conn.commit()
    with pytest.raises(ControlError, match='coverage'):
        compare_models(p, a=a, b=b, predictions_a={}, predictions_b={},
                       min_accuracy=0.5, max_regression=0, user_id=None)


def test_invalidation_blocks_activation(labelled):  # noqa: F811
    p, eid, aid, uid = labelled
    a, b = candidate(p, 'old'), candidate(p, 'new')
    p.conn.execute("UPDATE app_user SET role='range_officer' WHERE id=?", (uid,))
    p.conn.commit()
    evaluation = compare(p, a, b)
    p.conn.execute("INSERT INTO evaluation_invalidation(evaluation_id,reason,at) "
                   "VALUES (?,'split','now')",
                   (evaluation,))
    p.conn.commit()
    with pytest.raises(ControlError, match='evaluation'):
        activate(p, b, user_id=uid)


def test_metrics_preserve_per_class_camera_and_confusions(labelled):  # noqa: F811
    p, *_ = labelled
    a, b = candidate(p, 'old'), candidate(p, 'new')
    evaluation = compare(p, a, b)
    metrics = json.loads(p.conn.execute('SELECT metrics_json FROM evaluation_result WHERE id=?',
                                       (evaluation,)).fetchone()[0])
    assert metrics['candidate']['per_class']['elephant']['recall'] == 1
    assert metrics['candidate']['by_camera']
    assert metrics['candidate']['confusions'] == []


def test_crop_only_annotation_is_not_full_event_truth(labelled):  # noqa: F811
    p, eid, aid, uid = labelled
    # Existing dataset tests cover valid box FKs. Here force no event observation,
    # as a mark-empty review is the only legitimate empty target.
    from vanam.review import record_review
    record_review(p, eid, 'reject', user_id=uid)
    a, b = candidate(p, 'old'), candidate(p, 'new')
    p.conn.execute("UPDATE split_assignment SET split='test_frozen'")
    p.conn.commit()
    with pytest.raises(ControlError, match='frozen'):
        compare_models(p, a=a, b=b, predictions_a={eid: []}, predictions_b={eid: []},
                       min_accuracy=0.5, max_regression=0, user_id=None)
