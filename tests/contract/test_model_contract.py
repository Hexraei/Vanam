"""Gate G4: the Detector / Classifier contract (docs/CONTEXT.md section 7.1-7.2).

Every adapter (mock now; stock in M7; Sutharshan's packages in M10) must pass this file.
Adapters that are not available on this machine are skipped, never faked.
"""

from __future__ import annotations

import socket
from datetime import datetime

import pytest
from fixtures.make_fixtures import jpeg_bytes

from vanam.models.api import Classifier, ClassInput, Detector
from vanam.models.registry import ModelUnavailable, load_classifier, load_detector

ADAPTERS = ["mock", "stock"]
CATEGORIES = {"animal", "person", "vehicle"}
TOL = 1e-4


def _load(loader, spec):
    try:
        return loader(spec)
    except ModelUnavailable as e:
        pytest.skip(f"{spec} adapter unavailable: {e}")


@pytest.fixture(params=ADAPTERS, scope="session")
def detector(request) -> Detector:
    return _load(load_detector, request.param)


@pytest.fixture(params=ADAPTERS, scope="session")
def classifier(request) -> Classifier:
    return _load(load_classifier, request.param)


@pytest.fixture
def images(tmp_path):
    paths = []
    for i in range(6):
        p = tmp_path / f"img_{i}.jpg"
        p.write_bytes(jpeg_bytes(100 + i, when=datetime(2026, 3, 1, 18, i), size=(160, 120)))
        paths.append(str(p))
    corrupt = tmp_path / "corrupt.jpg"
    corrupt.write_bytes(b"not an image at all")
    full = jpeg_bytes(200, size=(160, 120))
    truncated = tmp_path / "truncated.jpg"
    truncated.write_bytes(full[: len(full) // 2])
    return {"good": paths, "corrupt": str(corrupt), "truncated": str(truncated),
            "missing": str(tmp_path / "does_not_exist.jpg")}


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("model adapter attempted a network connection")
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


# ---------------------------------------------------------------- detector

def test_detector_info_identifies_the_component(detector):
    info = detector.info()
    assert info.role == "detector"
    assert info.name and info.version and info.license
    assert info.label_set_id is None
    assert isinstance(info.weights_sha256, list)


def test_detector_returns_one_result_per_input_in_order(detector, images):
    paths = list(reversed(images["good"]))
    results = detector.detect(paths)
    assert [r.path for r in results] == paths


def test_detector_empty_input(detector):
    assert detector.detect([]) == []


@pytest.fixture(autouse=True)
def _strict_image_loading(monkeypatch):
    """speciesnet and PytorchWildlife set this PIL switch when imported by another test."""
    from PIL import ImageFile
    monkeypatch.setattr(ImageFile, "LOAD_TRUNCATED_IMAGES", False)


def test_detector_bad_files_yield_errors_not_exceptions(detector, images):
    paths = [images["good"][0], images["corrupt"], images["missing"], images["truncated"],
             images["good"][1]]
    results = detector.detect(paths)
    assert len(results) == 5
    assert results[0].error is None and results[4].error is None
    for r in results[1:4]:
        assert r.error and isinstance(r.error, str)
        assert list(r.detections) == []


def test_detector_outputs_are_well_formed(detector, images):
    for r in detector.detect(images["good"]):
        assert r.error is None
        for d in r.detections:
            assert d.category in CATEGORIES
            assert 0.0 <= d.conf <= 1.0
            assert 0.0 <= d.x <= 1.0 and 0.0 <= d.y <= 1.0
            assert 0.0 < d.w <= 1.0 and 0.0 < d.h <= 1.0
            assert d.x + d.w <= 1.0 + TOL and d.y + d.h <= 1.0 + TOL


def test_detector_is_repeatable_on_the_same_machine(detector, images):
    a = detector.detect(images["good"])
    b = detector.detect(images["good"])
    for ra, rb in zip(a, b, strict=True):
        assert [d.category for d in ra.detections] == [d.category for d in rb.detections]
        for da, db in zip(ra.detections, rb.detections, strict=True):
            assert abs(da.conf - db.conf) <= TOL
            for f in ("x", "y", "w", "h"):
                assert abs(getattr(da, f) - getattr(db, f)) <= TOL


def test_detector_makes_no_network_calls(detector, images, no_network):
    detector.detect(images["good"][:2])


# ---------------------------------------------------------------- classifier

def _items(images):
    return [ClassInput(images["good"][0], None),
            ClassInput(images["good"][1], (0.1, 0.2, 0.5, 0.4)),
            ClassInput(images["good"][2], (0.0, 0.0, 1.0, 1.0))]


def test_classifier_info_identifies_the_component(classifier):
    info = classifier.info()
    assert info.role == "classifier"
    assert info.name and info.version and info.license
    assert info.label_set_id


def test_classifier_returns_one_result_per_input_in_order(classifier, images):
    items = list(reversed(_items(images)))
    results = classifier.classify(items, country="IND")
    assert [(r.path, r.box) for r in results] == [(i.path, i.box) for i in items]


def test_classifier_top_k_is_sorted_and_well_formed(classifier, images):
    for r in classifier.classify(_items(images), country="IND"):
        assert r.error is None
        scores = [c.score for c in r.top_k]
        assert len(scores) >= 1
        assert scores == sorted(scores, reverse=True)
        assert all(0.0 <= s <= 1.0 for s in scores)
        assert all(isinstance(c.label, str) and c.label for c in r.top_k)


def test_classifier_bad_inputs_yield_errors_not_exceptions(classifier, images):
    items = [ClassInput(images["corrupt"], None), ClassInput(images["missing"], None),
             ClassInput(images["good"][0], (0.5, 0.5, 0.9, 0.9)),       # box leaves the image
             ClassInput(images["good"][1], None)]
    results = classifier.classify(items, country="IND")
    assert len(results) == 4
    for r in results[:3]:
        assert r.error and list(r.top_k) == []
    assert results[3].error is None


def test_classifier_is_repeatable_on_the_same_machine(classifier, images):
    a = classifier.classify(_items(images), country="IND")
    b = classifier.classify(_items(images), country="IND")
    for ra, rb in zip(a, b, strict=True):
        assert [c.label for c in ra.top_k] == [c.label for c in rb.top_k]
        for ca, cb in zip(ra.top_k, rb.top_k, strict=True):
            assert abs(ca.score - cb.score) <= TOL


def test_classifier_makes_no_network_calls(classifier, images, no_network):
    classifier.classify(_items(images)[:1], country="IND")
