"""Turn a config spec ("mock" | "stock" | "package:<path>") into an adapter."""

from __future__ import annotations

from typing import Any

from vanam.models.api import Classifier, Detector
from vanam.models.mock import MockClassifier, MockDetector


class ModelUnavailable(Exception):
    """The adapter exists in the design but cannot be loaded here (not built yet, or its
    weights are absent)."""


def _check(spec: str) -> str:
    if spec == "mock" or spec == "stock" or spec.startswith("package:"):
        return spec
    raise ValueError(f"unknown model spec {spec!r}; use mock, stock or package:<path>")


def load_detector(spec: str) -> Detector:
    spec = _check(spec)
    if spec == "mock":
        return MockDetector()
    if spec == "stock":
        raise ModelUnavailable("the stock MDV6-apa-rtdetr-e adapter arrives in milestone M7")
    raise ModelUnavailable("the model-package loader arrives in milestone M10")


def load_classifier(spec: str) -> Classifier:
    spec = _check(spec)
    if spec == "mock":
        return MockClassifier()
    if spec == "stock":
        raise ModelUnavailable("the stock SpeciesNet adapter arrives in milestone M7")
    raise ModelUnavailable("the model-package loader arrives in milestone M10")


def is_mock(component: Any) -> bool:
    return bool(getattr(component, "is_mock", False))
