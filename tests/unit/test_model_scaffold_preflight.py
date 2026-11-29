import hashlib
import json

import pytest
from typer.testing import CliRunner

from vanam.cli import app
from vanam.models.package import inspect_package, preflight_report, scaffold_package
from vanam.models.registry import ModelUnavailable

runner = CliRunner()


def _fill_classifier(root):
    (root / 'weights').mkdir(exist_ok=True)
    (root / 'weights' / 'model.pt').write_bytes(b'not-real-weights')
    manifest = json.loads((root / 'manifest.json').read_text())
    for key in ('name', 'version', 'created_by', 'created_at'):
        manifest[key] = 'filled'
    manifest['base_model'] = {'name': 'speciesnet',
                              'source_url': 'https://github.com/google/cameratrapai',
                              'base_version': '4.0.3a'}
    manifest['input']['resize'] = [224, 224]
    manifest['weights'] = [{'file': 'weights/model.pt',
                            'sha256': hashlib.sha256(b'not-real-weights').hexdigest()}]
    manifest['runtime'] = {'framework': 'pytorch', 'framework_version': '2.x',
                           'python_version': '3.11'}
    manifest['license']['weights'] = 'CC0-1.0'
    manifest['training_data_summary'] = 'synthetic fixture'
    manifest['eval_data_summary'] = 'synthetic fixture'
    manifest['label_set_id'] = 'fixture-labels-v1'
    (root / 'manifest.json').write_text(json.dumps(manifest))
    (root / 'labels.json').write_text('["elephant"]')
    (root / 'LICENSE_NOTES.md').write_text('Synthetic fixture licence notes.')
    return manifest


def test_scaffold_classifier_refuses_until_filled(tmp_path):
    root = scaffold_package(tmp_path / 'pkg', 'classifier')
    assert (root / 'manifest.json').is_file()
    assert (root / 'labels.json').is_file()
    assert (root / 'LICENSE_NOTES.md').is_file()
    with pytest.raises(ModelUnavailable, match='TO_FILL|unresolved'):
        inspect_package(root)
    _fill_classifier(root)
    assert inspect_package(root)['name'] == 'filled'


def test_scaffold_detector_layout(tmp_path):
    root = scaffold_package(tmp_path / 'det', 'detector')
    manifest = json.loads((root / 'manifest.json').read_text())
    assert manifest['role'] == 'detector'
    assert manifest['output_categories'] == ['animal', 'person', 'vehicle']
    assert 'label_set_id' not in manifest
    assert not (root / 'labels.json').exists()


def test_scaffold_refuses_nonempty_dir(tmp_path):
    root = tmp_path / 'busy'
    root.mkdir()
    (root / 'keep.txt').write_text('do not touch')
    with pytest.raises(ModelUnavailable, match='non-empty'):
        scaffold_package(root, 'classifier')
    assert (root / 'keep.txt').read_text() == 'do not touch'


def test_preflight_warns_but_passes_on_filled_package(tmp_path):
    root = scaffold_package(tmp_path / 'pkg', 'classifier')
    _fill_classifier(root)
    report = preflight_report(root)
    assert report['ok']
    assert any('report.md' in w for w in report['warnings'])
    assert any('adapter' in w for w in report['warnings'])


def test_preflight_reports_problems(tmp_path):
    root = scaffold_package(tmp_path / 'pkg', 'classifier')
    report = preflight_report(root)
    assert not report['ok']
    assert report['problems']


def test_preflight_role_mismatch(tmp_path):
    root = scaffold_package(tmp_path / 'pkg', 'classifier')
    _fill_classifier(root)
    report = preflight_report(root, 'detector')
    assert not report['ok']
    assert any('role mismatch' in p for p in report['problems'])


def test_cli_scaffold_and_preflight(tmp_path):
    target = tmp_path / 'pkg'
    result = runner.invoke(app, ['model', 'scaffold', str(target), '--role', 'classifier'])
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ['model', 'preflight', str(target)])
    assert result.exit_code == 1
    assert 'FAIL' in result.output
    _fill_classifier(target)
    result = runner.invoke(app, ['model', 'preflight', str(target)])
    assert result.exit_code == 0, result.output
    assert 'preflight ok' in result.output
