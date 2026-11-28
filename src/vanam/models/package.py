"""Verified manifest + hash loader. No executing Python supplied by a package.

Only already-supported MDV6 RT-DETR and SpeciesNet classifier layouts can run. New
architectures refuse until their inference contract is implemented and tested.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import jsonschema

from vanam.models.registry import ModelUnavailable

SCHEMA = {
    'type': 'object',
    'required': ['manifest_version', 'role', 'name', 'version', 'base_model', 'input',
                 'weights', 'runtime', 'license', 'training_data_summary', 'eval_data_summary',
                 'created_by', 'created_at'],
    'properties': {
        'manifest_version': {'const': 1},
        'role': {'enum': ['detector', 'classifier']},
        'name': {'type': 'string', 'minLength': 1},
        'version': {'type': 'string', 'minLength': 1},
        'base_model': {'type': 'object', 'required': ['name', 'source_url', 'base_version']},
        'input': {'type': 'object', 'required': ['type', 'resize', 'color']},
        'weights': {'type': 'array', 'minItems': 1, 'items': {'type': 'object',
                    'required': ['file', 'sha256'], 'properties': {
                        'file': {'type': 'string'},
                        'sha256': {'type': 'string', 'pattern': '^[a-f0-9]{64}$'}}}},
        'runtime': {'type': 'object', 'required': ['framework', 'framework_version',
                                                 'python_version']},
        'license': {'type': 'object', 'required': ['weights', 'use_restriction'],
                    'properties': {'weights': {'type': 'string', 'minLength': 1}}},
        'training_data_summary': {'type': 'string', 'minLength': 1},
        'eval_data_summary': {'type': 'string', 'minLength': 1},
        'created_by': {'type': 'string', 'minLength': 1},
        'created_at': {'type': 'string', 'minLength': 1},
    },
}


def inspect_package(root: Path, role: str | None = None) -> dict[str, Any]:
    root = root.resolve()
    try:
        data = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
        jsonschema.validate(data, SCHEMA)
        if role and data['role'] != role:
            raise ValueError('package role mismatch')
        for section in ('base_model', 'input', 'runtime'):
            for key, value in data[section].items():
                if isinstance(value, str) and (not value.strip() or 'TO_FILL' in value):
                    raise ValueError(f'{section}.{key} is unresolved')
        if data['input']['color'] != 'RGB':
            raise ValueError('only RGB model inputs are supported')
        resize = data['input']['resize']
        if not isinstance(resize, list) or len(resize) != 2 or any(
                not isinstance(v, int) or isinstance(v, bool) or v < 1 for v in resize):
            raise ValueError('resize must contain two positive integers')
        for entry in data['weights']:
            path = (root / entry['file']).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise ValueError('weight path missing or escapes package')
            h = hashlib.sha256()
            with path.open('rb') as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(chunk)
            if h.hexdigest() != entry['sha256']:
                raise ValueError('weight hash mismatch')
        if not (root / 'LICENSE_NOTES.md').read_text(encoding='utf-8').strip():
            raise ValueError('LICENSE_NOTES.md is empty')
        if data['role'] == 'detector' and set(data.get('output_categories', [])) != {
                'animal', 'person', 'vehicle'}:
            raise ValueError('detector must declare animal/person/vehicle output categories')
        if data['role'] == 'classifier':
            if not data.get('label_set_id') or not (root / 'labels.json').is_file():
                raise ValueError('classifier requires label_set_id and labels.json')
            if not isinstance(json.loads((root / 'labels.json').read_text()), (list, dict)):
                raise ValueError('classifier labels.json must contain labels')
            if 'crop_padding_fraction' not in data['input']:
                raise ValueError('classifier crop padding rule required')
        return dict(data)
    except (OSError, ValueError, jsonschema.ValidationError) as e:
        raise ModelUnavailable(f'invalid model package: {e}') from e


def load_package(root: Path, role: str) -> Any:
    from vanam.models.api import ComponentInfo
    from vanam.models.stock import StockClassifier, StockDetector

    data = inspect_package(root, role)
    component: Any
    runtime = data['runtime'].get('adapter')
    if role == 'detector' and runtime == 'vanam-mdv6-rtdetr':
        component = StockDetector(root / data['weights'][0]['file'])
    elif role == 'classifier' and runtime == 'vanam-speciesnet':
        if data['input']['crop_padding_fraction'] != 0:
            raise ModelUnavailable('stock classifier supports zero crop padding only')
        component = StockClassifier(root)
        expected = {w['sha256'] for w in data['weights']}
        if not set(component.info().weights_sha256).issubset(expected):
            raise ModelUnavailable('runtime-selected classifier weight is not in manifest')
    else:
        raise ModelUnavailable('package architecture not supported; runtime.adapter must name '
                               'a tested Vanam stock-compatible adapter; no arbitrary code runs')
    info = ComponentInfo(role=role, name=data['name'], version=data['version'],
                         label_set_id=data.get('label_set_id'),
                         weights_sha256=[w['sha256'] for w in data['weights']],
                         license=data['license']['weights'],
                         use_restriction=data['license']['use_restriction'],
                         source_url=data['base_model']['source_url'])
    component.info = lambda: info
    return component
