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
    "type": "object",
    "required": [
        "manifest_version",
        "role",
        "name",
        "version",
        "base_model",
        "input",
        "weights",
        "runtime",
        "license",
        "training_data_summary",
        "eval_data_summary",
        "created_by",
        "created_at",
    ],
    "properties": {
        "manifest_version": {"const": 1},
        "role": {"enum": ["detector", "classifier"]},
        "name": {"type": "string", "minLength": 1},
        "version": {"type": "string", "minLength": 1},
        "base_model": {"type": "object", "required": ["name", "source_url", "base_version"]},
        "input": {
            "type": "object",
            "required": ["type", "resize", "color", "preprocessing"],
            "properties": {
                "preprocessing": {
                    "type": "object",
                    "required": [
                        "library",
                        "library_version",
                        "interpolation",
                        "antialias",
                        "letterbox",
                        "normalisation",
                    ],
                    "properties": {
                        "library": {"type": "string", "minLength": 1},
                        "library_version": {"type": "string", "minLength": 1},
                        "interpolation": {"type": "string", "minLength": 1},
                        "antialias": {
                            "anyOf": [{"type": "boolean"}, {"const": "package-internal"}]
                        },
                        "letterbox": {"type": "boolean"},
                        "normalisation": {
                            "anyOf": [
                                {"const": "none"},
                                {"const": "package-internal"},
                                {
                                    "type": "object",
                                    "required": ["mean", "std"],
                                    "properties": {
                                        "mean": {"type": "array", "items": {"type": "number"}},
                                        "std": {"type": "array", "items": {"type": "number"}},
                                    },
                                },
                            ]
                        },
                    },
                }
            },
        },
        "weights": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["file", "sha256"],
                "properties": {
                    "file": {"type": "string"},
                    "sha256": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
                },
            },
        },
        "runtime": {
            "type": "object",
            "required": ["framework", "framework_version", "python_version"],
        },
        "license": {
            "type": "object",
            "required": ["weights", "use_restriction"],
            "properties": {"weights": {"type": "string", "minLength": 1}},
        },
        "training_data_summary": {"type": "string", "minLength": 1},
        "eval_data_summary": {"type": "string", "minLength": 1},
        "created_by": {"type": "string", "minLength": 1},
        "created_at": {"type": "string", "minLength": 1},
    },
}


def inspect_package(root: Path, role: str | None = None) -> dict[str, Any]:
    root = root.resolve()
    try:
        data = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        jsonschema.validate(data, SCHEMA)
        if role and data["role"] != role:
            raise ValueError("package role mismatch")
        for section in ("base_model", "input", "runtime"):
            for key, value in data[section].items():
                if isinstance(value, str) and (not value.strip() or "TO_FILL" in value):
                    raise ValueError(f"{section}.{key} is unresolved")
        for key, value in data["input"]["preprocessing"].items():
            if isinstance(value, str) and (not value.strip() or "TO_FILL" in value):
                raise ValueError(f"input.preprocessing.{key} is unresolved")
        if data["input"]["color"] != "RGB":
            raise ValueError("only RGB model inputs are supported")
        resize = data["input"]["resize"]
        if (
            not isinstance(resize, list)
            or len(resize) != 2
            or any(not isinstance(v, int) or isinstance(v, bool) or v < 1 for v in resize)
        ):
            raise ValueError("resize must contain two positive integers")
        for entry in data["weights"]:
            path = (root / entry["file"]).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise ValueError("weight path missing or escapes package")
            h = hashlib.sha256()
            with path.open("rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            if h.hexdigest() != entry["sha256"]:
                raise ValueError("weight hash mismatch")
        if not (root / "LICENSE_NOTES.md").read_text(encoding="utf-8").strip():
            raise ValueError("LICENSE_NOTES.md is empty")
        if data["role"] == "detector" and set(data.get("output_categories", [])) != {
            "animal",
            "person",
            "vehicle",
        }:
            raise ValueError("detector must declare animal/person/vehicle output categories")
        if data["role"] == "classifier":
            if not data.get("label_set_id") or not (root / "labels.json").is_file():
                raise ValueError("classifier requires label_set_id and labels.json")
            if not isinstance(json.loads((root / "labels.json").read_text()), (list, dict)):
                raise ValueError("classifier labels.json must contain labels")
            if "crop_padding_fraction" not in data["input"]:
                raise ValueError("classifier crop padding rule required")
        return dict(data)
    except (OSError, ValueError, jsonschema.ValidationError) as e:
        raise ModelUnavailable(f"invalid model package: {e}") from e


def _check_preprocessing(
    data: dict[str, Any], signature: dict[str, Any], library_package: str
) -> None:
    declared = data["input"]["preprocessing"]
    for key, expected in signature.items():
        if declared.get(key) != expected:
            raise ModelUnavailable(
                f"preprocessing mismatch on {key}: manifest declares "
                f"{declared.get(key)!r}, adapter runs {expected!r}; pin an exact, "
                "versioned preprocessing match or use a matching adapter"
            )
    from importlib.metadata import version as pkg_version

    installed = pkg_version(library_package)
    if declared["library_version"] != installed:
        raise ModelUnavailable(
            f"preprocessing library_version mismatch: manifest declares "
            f"{declared['library_version']}, installed {library_package} is {installed}"
        )


def load_package(root: Path, role: str) -> Any:
    from vanam.models.api import ComponentInfo
    from vanam.models.stock import (
        MDV6_PREPROCESSING,
        SPECIESNET_PREPROCESSING,
        StockClassifier,
        StockDetector,
    )

    data = inspect_package(root, role)
    component: Any
    runtime = data["runtime"].get("adapter")
    if role == "detector" and runtime == "vanam-mdv6-rtdetr":
        _check_preprocessing(data, MDV6_PREPROCESSING, "torchvision")
        component = StockDetector(root / data["weights"][0]["file"],
                                  expected_sha256=data["weights"][0]["sha256"])
    elif role == "classifier" and runtime == "vanam-speciesnet":
        _check_preprocessing(data, SPECIESNET_PREPROCESSING, "speciesnet")
        if data["input"]["crop_padding_fraction"] != 0:
            raise ModelUnavailable("stock classifier supports zero crop padding only")
        component = StockClassifier(root)
        expected = {w["sha256"] for w in data["weights"]}
        if not set(component.info().weights_sha256).issubset(expected):
            raise ModelUnavailable("runtime-selected classifier weight is not in manifest")
    else:
        raise ModelUnavailable(
            "package architecture not supported; runtime.adapter must name "
            "a tested Vanam stock-compatible adapter; no arbitrary code runs"
        )
    info = ComponentInfo(
        role=role,
        name=data["name"],
        version=data["version"],
        label_set_id=data.get("label_set_id"),
        weights_sha256=[w["sha256"] for w in data["weights"]],
        license=data["license"]["weights"],
        use_restriction=data["license"]["use_restriction"],
        source_url=data["base_model"]["source_url"],
    )
    component.info = lambda: info
    return component


SCAFFOLD_MANIFEST: dict[str, Any] = {
    "manifest_version": 1,
    "role": "classifier",
    "name": "TO_FILL",
    "version": "TO_FILL",
    "base_model": {"name": "TO_FILL", "source_url": "TO_FILL", "base_version": "TO_FILL"},
    "input": {
        "type": "crop",
        "crop_padding_fraction": 0,
        "resize": [0, 0],
        "color": "RGB",
        "preprocessing": {
            "library": "TO_FILL",
            "library_version": "TO_FILL",
            "interpolation": "TO_FILL",
            "antialias": False,
            "letterbox": False,
            "normalisation": "none",
        },
    },
    "label_set_id": "TO_FILL",
    "weights": [{"file": "weights/model.pt", "sha256": "0" * 64}],
    "runtime": {
        "framework": "TO_FILL",
        "framework_version": "TO_FILL",
        "python_version": "TO_FILL",
    },
    "license": {"weights": "TO_FILL", "use_restriction": None},
    "training_data_summary": "TO_FILL: sources, size, licences, any non-commercial sources",
    "eval_data_summary": "TO_FILL: held-out data description",
    "created_by": "TO_FILL",
    "created_at": "TO_FILL",
}

_LICENSE_TEMPLATE = """# Licence notes

## Weights licence
TO_FILL: the licence of the fine-tuned weights themselves.

## Training data licences
TO_FILL: every dataset used, with its licence. State clearly whether ANY source is
non-commercial or share-alike.

## Restrictions
TO_FILL: any use restrictions that apply (e.g. non-commercial, evaluation only).
"""

_EVAL_TEMPLATE = """# Held-out evaluation report

## Data
TO_FILL: what held-out data this used, size, source, split rule.

## Method
TO_FILL: how it was run (hardware, batching, thresholds).

## Results
TO_FILL: headline numbers with sample sizes. State these are your own held-out
measurements, not field-validated accuracy.

## Caveats
TO_FILL: known failure modes, classes with weak support, domain shift risks.

Held-out per-sample predictions for Vanam's calibration tooling go in
eval/predictions.jsonl (one JSON object per line).
"""


def scaffold_package(root: Path, role: str) -> Path:
    """Write a fill-in package skeleton (docs/CONTEXT.md 7.3). Refuses non-empty dirs."""
    if role not in ("detector", "classifier"):
        raise ModelUnavailable("scaffold role must be detector or classifier")
    root = root.resolve()
    if root.exists() and any(root.iterdir()):
        raise ModelUnavailable(f"refusing to scaffold into non-empty directory: {root}")
    (root / "weights").mkdir(parents=True, exist_ok=True)
    (root / "eval").mkdir(exist_ok=True)
    manifest = json.loads(json.dumps(SCAFFOLD_MANIFEST))
    manifest["role"] = role
    if role == "detector":
        del manifest["label_set_id"]
        manifest["input"] = {
            "type": "full_image",
            "resize": [0, 0],
            "color": "RGB",
            "preprocessing": {
                "library": "TO_FILL",
                "library_version": "TO_FILL",
                "interpolation": "TO_FILL",
                "antialias": False,
                "letterbox": False,
                "normalisation": "none",
            },
        }
        manifest["output_categories"] = ["animal", "person", "vehicle"]
    else:
        (root / "labels.json").write_text(
            json.dumps(["TO_FILL_taxon_string"], indent=2) + "\n", encoding="utf-8"
        )
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (root / "LICENSE_NOTES.md").write_text(_LICENSE_TEMPLATE, encoding="utf-8")
    (root / "eval" / "report.md").write_text(_EVAL_TEMPLATE, encoding="utf-8")
    return root


def preflight_report(root: Path, role: str | None = None) -> dict[str, Any]:
    """Project-free package check. Hard failures block register; warnings do not."""
    problems: list[str] = []
    warnings: list[str] = []
    data: dict[str, Any] | None = None
    try:
        data = inspect_package(root, role)
    except ModelUnavailable as e:
        problems.append(str(e))
    if data is not None:
        report = root / "eval" / "report.md"
        try:
            text = report.read_text(encoding="utf-8")
            if not text.strip() or "TO_FILL" in text:
                warnings.append("eval/report.md is empty or still has TO_FILL sections")
        except OSError:
            warnings.append("eval/report.md missing (held-out evaluation is expected)")
        if not (root / "eval" / "predictions.jsonl").is_file():
            warnings.append(
                "eval/predictions.jsonl missing (held-out predictions help "
                "local calibration tooling)"
            )
        if not data["runtime"].get("adapter"):
            warnings.append(
                "manifest runtime.adapter is not set; activation needs a "
                "tested adapter value (e.g. 'vanam-mdv6-rtdetr' or "
                "'vanam-speciesnet') - coordinate before filling it"
            )
    return {"ok": not problems, "problems": problems, "warnings": warnings, "manifest": data}
