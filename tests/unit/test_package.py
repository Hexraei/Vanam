import hashlib
import json

import pytest

from vanam.models.package import inspect_package, load_package
from vanam.models.registry import ModelUnavailable


@pytest.fixture
def package(tmp_path):
    root = tmp_path / 'model'
    root.mkdir()
    (root / 'weights.bin').write_bytes(b'fixture-not-real-weights')
    (root / 'LICENSE_NOTES.md').write_text('Synthetic fixture, no real model or data.')
    (root / 'labels.json').write_text('["elephant"]')
    manifest = {
        'manifest_version': 1, 'role': 'classifier', 'name': 'fixture', 'version': '1',
        'base_model': {'name': 'fixture', 'source_url': 'https://example.org', 'base_version': '1'},
        'input': {'type': 'crop', 'resize': [224, 224], 'color': 'RGB',
                  'crop_padding_fraction': 0,
                  'preprocessing': {'library': 'speciesnet', 'library_version': '0',
                                    'interpolation': 'package-internal',
                                    'antialias': 'package-internal', 'letterbox': False,
                                    'normalisation': 'package-internal'}},
        'weights': [{'file': 'weights.bin', 'sha256': hashlib.sha256(
            (root / 'weights.bin').read_bytes()).hexdigest()}],
        'runtime': {'framework': 'fixture', 'framework_version': '1', 'python_version': '3.11'},
        'license': {'weights': 'CC0-1.0', 'use_restriction': None},
        'training_data_summary': 'synthetic', 'eval_data_summary': 'synthetic',
        'created_by': 'test', 'created_at': '2026-11-29', 'label_set_id': 'fixture',
    }
    (root / 'manifest.json').write_text(json.dumps(manifest))
    return root, manifest


def test_manifest_and_hash_validation(package):
    root, manifest = package
    assert inspect_package(root)['version'] == '1'
    (root / 'weights.bin').write_bytes(b'changed')
    with pytest.raises(ModelUnavailable, match='hash mismatch'):
        inspect_package(root)


def test_path_escape_refuses(package):
    root, manifest = package
    manifest['weights'][0]['file'] = '../escape'
    (root / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ModelUnavailable, match='escapes package'):
        inspect_package(root)


def test_missing_licence_refuses(package):
    root, manifest = package
    del manifest['license']
    (root / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ModelUnavailable, match='invalid model package'):
        inspect_package(root)


def test_unknown_architecture_does_not_execute_package(package):
    root, manifest = package
    (root / 'loader.py').write_text('raise RuntimeError("must never run")')
    with pytest.raises(ModelUnavailable, match='architecture not supported'):
        load_package(root, 'classifier')


def test_wrong_role_refuses(package):
    root, _ = package
    with pytest.raises(ModelUnavailable, match='role mismatch'):
        inspect_package(root, 'detector')
