import json

import pytest
from PIL import Image

from vanam.benchmark import benchmark


def test_benchmark_records_hardware_models_and_mock_warning(project, tmp_path):
    folder = tmp_path / 'images'
    folder.mkdir()
    Image.new('RGB', (32, 32), 'green').save(folder / 'test.jpg')
    result = benchmark(project, folder, limit=1)
    assert result['is_mock'] is True and result['images'] == 1
    assert result['platform'] and result['detector']
    with open(result['report_path']) as f:
        assert json.load(f)['scope'].startswith('This machine')


def test_benchmark_rejects_empty_folder(project, tmp_path):
    with pytest.raises(ValueError, match='no JPEG'):
        benchmark(project, tmp_path)
