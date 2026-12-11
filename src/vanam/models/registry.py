"""Turn a config spec ("mock" | "stock" | "package:<path>") into an adapter."""

from __future__ import annotations

import hashlib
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


def _active_spec(project: Any, role: str, fallback: str) -> str:
    if project is None:
        return fallback
    row = project.conn.execute(
        "SELECT ma.candidate_id, cm.licence_chain_ok, cm.weights_sha256 "
        "FROM model_activation ma JOIN candidate_model cm ON cm.id=ma.candidate_id "
        "WHERE ma.role=? ORDER BY ma.id DESC LIMIT 1", (role,)).fetchone()
    if row is None:
        return fallback
    if not row["licence_chain_ok"]:
        raise ModelUnavailable("active candidate licence chain is no longer approved")
    path = project.conn.execute("SELECT value FROM app_setting WHERE key=?",
                                (f"candidate_path:{row['candidate_id']}",)).fetchone()
    if path is None:
        raise ModelUnavailable("active candidate has no verified package path; refusing fallback")
    from vanam.models.package import inspect_package
    manifest = inspect_package(Path(path["value"]), role)
    recorded = project.conn.execute("SELECT value FROM app_setting WHERE key=?",
        (f"candidate_manifest_sha256:{row['candidate_id']}",)).fetchone()
    if recorded is None or hashlib.sha256(
            (Path(path["value"]) / "manifest.json").read_bytes()).hexdigest() != recorded[0]:
        raise ModelUnavailable("active manifest changed since registration")
    if manifest["weights"][0]["sha256"] != row["weights_sha256"]:
        raise ModelUnavailable("active package changed since registration")
    return "package:" + path["value"]


def _device(project: Any) -> str:
    cfg = getattr(project, "config", None)
    return getattr(cfg, "device", "cpu") if cfg is not None else "cpu"


def load_detector(spec: str, project: Any = None) -> Detector:
    spec = _check(_active_spec(project, "detector", spec))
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
        return StockDetector(det, device=_device(project))
    from vanam.models.package import load_package

    path = Path(spec.removeprefix("package:"))
    if project is not None and not path.is_absolute():
        path = project.root / path
    return load_package(path, "detector")


def load_classifier(spec: str, project: Any = None) -> Classifier:
    spec = _check(_active_spec(project, "classifier", spec))
    if spec == "mock":
        return MockClassifier()
    if spec == "stock":
        from vanam.models.stock import StockClassifier

        _, cls = _stock_paths(project)
        if cls is None:
            raise ModelUnavailable(
                "the stock SpeciesNet adapter needs its model folder: set "
                "model.stock_classifier_dir in vanam.toml (or VANAM_STOCK_CLASSIFIER_DIR)")
        cfg = getattr(project, "config", None)
        species_list = getattr(cfg, "species_list", None)
        if species_list is not None and project is not None:
            species_list = Path(species_list)
            if not species_list.is_absolute():
                species_list = project.root / species_list
        return StockClassifier(cls, device=_device(project),
                               input_mode=getattr(cfg, "stock_classifier_input", "crop"),
                               species_list=species_list)
    from vanam.models.package import load_package

    path = Path(spec.removeprefix("package:"))
    if project is not None and not path.is_absolute():
        path = project.root / path
    return load_package(path, "classifier")


def is_mock(component: Any) -> bool:
    return bool(getattr(component, "is_mock", False))
