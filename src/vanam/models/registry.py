"""Turn a config spec ("mock" | "stock" | "package:<path>") into an adapter."""

from __future__ import annotations

from pathlib import Path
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


def _stock_paths(project: Any) -> tuple[Path | None, Path | None]:
    """Stock weights come from vanam.toml (project-relative) or, for the contract tests and
    ad-hoc runs, from VANAM_STOCK_DETECTOR_WEIGHTS / VANAM_STOCK_CLASSIFIER_DIR."""
    from vanam.models.stock import stock_weights_from_env

    det = cls = None
    if project is not None:
        cfg = project.config
        if cfg.stock_detector_weights:
            det = Path(cfg.stock_detector_weights)
            if not det.is_absolute():
                det = project.root / det
        if cfg.stock_classifier_dir:
            cls = Path(cfg.stock_classifier_dir)
            if not cls.is_absolute():
                cls = project.root / cls
    env_det, env_cls = stock_weights_from_env()
    return (det or env_det, cls or env_cls)


def load_detector(spec: str, project: Any = None) -> Detector:
    spec = _check(spec)
    if spec == "mock":
        return MockDetector()
    if spec == "stock":
        from vanam.models.stock import StockDetector

        det, _ = _stock_paths(project)
        if det is None:
            raise ModelUnavailable(
                "the stock MDV6-apa-rtdetr-e adapter needs its weights: set "
                "model.stock_detector_weights in vanam.toml (or "
                "VANAM_STOCK_DETECTOR_WEIGHTS)")
        return StockDetector(det)
    raise ModelUnavailable("the model-package loader arrives in milestone M10")


def load_classifier(spec: str, project: Any = None) -> Classifier:
    spec = _check(spec)
    if spec == "mock":
        return MockClassifier()
    if spec == "stock":
        from vanam.models.stock import StockClassifier

        _, cls = _stock_paths(project)
        if cls is None:
            raise ModelUnavailable(
                "the stock SpeciesNet adapter needs its model folder: set "
                "model.stock_classifier_dir in vanam.toml (or VANAM_STOCK_CLASSIFIER_DIR)")
        return StockClassifier(cls)
    raise ModelUnavailable("the model-package loader arrives in milestone M10")


def is_mock(component: Any) -> bool:
    return bool(getattr(component, "is_mock", False))
