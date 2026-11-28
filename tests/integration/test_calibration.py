"""Calibration fits only labelled frames in the persisted calibration split."""
import json

import pytest
from test_datasets import allow, labelled  # noqa: F401
from test_splits import sproject  # noqa: F401

from vanam.calibration import CalibrationError, calibrate


@pytest.fixture
def sample(labelled):  # noqa: F811
    p, eid, aid, uid = labelled
    allow(p)
    p.conn.execute("UPDATE split_assignment SET split='calibration'")
    mid = p.conn.execute("SELECT media_id FROM capture LIMIT 1").fetchone()[0]
    fid = p.conn.execute("INSERT INTO frame(media_id,frame_index) VALUES (?,0)", (mid,)).lastrowid
    run = p.conn.execute(
        "INSERT INTO model_run(started_at,finished_at,adapter,detector_json,params_json,is_mock) "
        "VALUES ('2026-01-01','2026-01-01','stock',?, '{}',0)",
        (json.dumps({'name': 'detector', 'version': 'v1'}),)).lastrowid
    p.conn.execute("INSERT INTO frame_analysis(frame_id,model_run_id,stage,state,at) "
                   "VALUES (?,?,'detect','done',?)",
                   (fid, run, '2026-01-01'))
    p.conn.commit()
    return p, fid, run, uid


def test_frozen_never_fits_calibration(sample, tmp_path):
    p, fid, run, uid = sample
    p.conn.execute("UPDATE split_assignment SET split='test_frozen'")
    p.conn.commit()
    with pytest.raises(CalibrationError, match='calibration split'):
        calibrate(p, [{'frame_id': fid, 'has_animal': False}], run_id=run,
                  miss_upper_limit=0.9, approved_by=uid, out=tmp_path / 'cal.json')


def test_mock_cannot_calibrate(sample, tmp_path):
    p, fid, run, uid = sample
    p.conn.execute('UPDATE model_run SET is_mock=1')
    p.conn.commit()
    with pytest.raises(CalibrationError, match='mock'):
        calibrate(p, [{'frame_id': fid, 'has_animal': False}], run_id=run,
                  miss_upper_limit=0.9, approved_by=uid, out=tmp_path / 'cal.json')


def test_role_gate(sample, tmp_path):
    p, fid, run, uid = sample
    with pytest.raises(CalibrationError, match='officer'):
        calibrate(p, [{'frame_id': fid, 'has_animal': False}], run_id=run,
                  miss_upper_limit=0.9, approved_by=uid, out=tmp_path / 'cal.json')


def test_frame_calibration_writes_provenance_and_ci(sample, tmp_path):
    p, fid, run, uid = sample
    p.conn.execute("UPDATE app_user SET role='range_officer' WHERE id=?", (uid,))
    p.conn.commit()
    out = calibrate(p, [{'frame_id': fid, 'has_animal': False}], run_id=run,
                    miss_upper_limit=0.9, approved_by=uid, out=tmp_path / 'cal.json')
    data = json.loads(out.read_text())
    assert data['split'] == 'calibration' and data['sample']['size'] == 1
    assert data['model_name'] == 'detector' and data['model_version'] == 'v1'
    assert data['sample']['misses'] == 0 and len(data['miss_ci95']) == 2
    assert data['reliability_table'] and data['source_frame_ids'] == [fid]
