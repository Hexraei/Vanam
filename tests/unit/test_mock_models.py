"""Mock adapters: fake but deterministic, keyed on file content, and loudly labelled."""

from __future__ import annotations

import shutil

import pytest
from fixtures.make_fixtures import jpeg_bytes

from vanam.models.api import ClassInput
from vanam.models.mock import MockClassifier, MockDetector
from vanam.models.registry import ModelUnavailable, is_mock, load_classifier, load_detector


@pytest.fixture
def pics(tmp_path):
    out = []
    for i in range(40):
        p = tmp_path / f"p{i}.jpg"
        p.write_bytes(jpeg_bytes(i, size=(96, 72)))
        out.append(str(p))
    return out


def test_mock_outputs_depend_on_content_not_name(pics, tmp_path):
    renamed = tmp_path / "other_name.jpg"
    shutil.copy(pics[0], renamed)
    det = MockDetector()
    a, b = det.detect([pics[0], str(renamed)])
    assert a.detections == b.detections


def test_mock_detector_produces_a_mix_of_empty_and_non_empty_frames(pics):
    results = MockDetector().detect(pics)
    empty = sum(1 for r in results if not r.detections)
    assert 0 < empty < len(pics)
    cats = {d.category for r in results for d in r.detections}
    assert "animal" in cats


def test_mock_classifier_depends_on_box(pics):
    cls = MockClassifier()
    a, b = cls.classify([ClassInput(pics[0], (0.1, 0.1, 0.3, 0.3)),
                         ClassInput(pics[0], (0.5, 0.5, 0.3, 0.3))])
    assert [c.label for c in a.top_k] != [c.label for c in b.top_k] or \
        [c.score for c in a.top_k] != [c.score for c in b.top_k]


def test_mock_classifier_gives_five_labels(pics):
    [r] = MockClassifier().classify([ClassInput(pics[0], None)])
    assert len(r.top_k) == 5


def test_mock_components_say_they_are_fake():
    for info in (MockDetector().info(), MockClassifier().info()):
        assert "mock" in info.name
        assert info.use_restriction and "fake" in info.use_restriction


def test_registry_flags_mock_and_explains_unavailable_adapters(monkeypatch):
    monkeypatch.delenv("VANAM_STOCK_DETECTOR_WEIGHTS", raising=False)
    monkeypatch.delenv("VANAM_STOCK_CLASSIFIER_DIR", raising=False)
    assert is_mock(load_detector("mock")) and is_mock(load_classifier("mock"))
    with pytest.raises(ModelUnavailable, match="weights"):
        load_detector("stock")
    with pytest.raises(ModelUnavailable, match="classifier folder"):
        load_classifier("stock")
    with pytest.raises(ModelUnavailable, match="invalid model package"):
        load_classifier("package:models/x/0.1.0")
    with pytest.raises(ValueError, match="unknown"):
        load_detector("magic")


def test_mock_error_messages_are_stable_and_readable(tmp_path):
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not an image")
    [a] = MockDetector().detect([str(bad)])
    [b] = MockDetector().detect([str(bad)])
    assert a.error == b.error and "0x" not in a.error
    assert "not a recognised image" in a.error
