"""End-to-end trusted candidate loop with real SpeciesNet packages (env-gated).

Skipped unless VANAM_SPECIESNET_A_DIR (always_crop 4.0.3a folder) and
VANAM_SPECIESNET_B_DIR (full_image 4.0.3b folder) exist locally. Uses real weights and
real inference, so it proves register -> predict -> compare -> licence -> activate ->
rollback with trusted generated prediction_sets, not synthetic rows.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import shutil
from pathlib import Path

import pytest
from test_datasets import allow, labelled  # noqa: F401
from test_splits import sproject  # noqa: F401

from vanam.model_control import activate, compare_models, register_candidate, rollback
from vanam.models.package import inspect_package
from vanam.models.registry import load_classifier
from vanam.predictions import generate_predictions, load_prediction_set

DIR_A = os.environ.get("VANAM_SPECIESNET_A_DIR", "/tmp/vanam-weights/speciesnet-4.0.3a")
DIR_B = os.environ.get("VANAM_SPECIESNET_B_DIR", "/tmp/vanam-weights/speciesnet")
pytestmark = pytest.mark.skipif(
    not (Path(DIR_A).is_dir() and Path(DIR_B).is_dir()),
    reason="SpeciesNet 4.0.3a/4.0.3b weight folders not present",
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _make_package(src: Path, dest: Path, name: str) -> Path:
    dest.mkdir(parents=True)
    info = json.loads((src / "info.json").read_text())
    # The stock SpeciesNet loader needs a complete local model folder (its ModelInfo
    # reads info.json), so the package carries one: every referenced file plus the
    # detector weight, with the upstream detector URL rewritten to the local copy.
    for key in ("classifier", "classifier_labels", "taxonomy", "geofence"):
        target = dest / src.joinpath(info[key]).name
        if not target.exists():
            try:
                os.link(src / info[key], target)
            except OSError:
                shutil.copy2(src / info[key], target)
    detector_name = "md_v5a.0.1.pt"
    if info["detector"].startswith(("http://", "https://")):
        detector_src = src / detector_name
        assert detector_src.is_file(), f"local detector weight missing in {src}"
        if not (dest / detector_name).exists():
            try:
                os.link(detector_src, dest / detector_name)
            except OSError:
                shutil.copy2(detector_src, dest / detector_name)
    else:
        detector_name = Path(info["detector"]).name
    (dest / "info.json").write_text(
        json.dumps(
            {
                "version": info["version"],
                "type": info["type"],
                "classifier": Path(info["classifier"]).name,
                "classifier_labels": Path(info["classifier_labels"]).name,
                "detector": detector_name,
                "taxonomy": Path(info["taxonomy"]).name,
                "geofence": Path(info["geofence"]).name,
            },
            indent=4,
        )
    )
    weight = dest / Path(info["classifier"]).name
    (dest / "labels.json").write_text(
        json.dumps(
            [
                line.split(";")[0]
                for line in (dest / Path(info["classifier_labels"]).name).read_text().splitlines()
                if line
            ]
        )
    )
    (dest / "LICENSE_NOTES.md").write_text(
        "SpeciesNet (google/cameratrapai), Apache-2.0 code; weight licence per Kaggle page. "
        "Test package for the trusted prediction loop."
    )
    manifest = {
        "manifest_version": 1,
        "role": "classifier",
        "name": name,
        "version": info["version"],
        "base_model": {
            "name": "speciesnet",
            "source_url": "https://github.com/google/cameratrapai",
            "base_version": info["version"],
        },
        "input": {
            "type": "crop",
            "crop_padding_fraction": 0,
            "resize": [480, 480],
            "color": "RGB",
            "preprocessing": {
                "library": "speciesnet",
                "library_version": importlib.metadata.version("speciesnet"),
                "interpolation": "package-internal",
                "antialias": "package-internal",
                "letterbox": False,
                "normalisation": "package-internal",
            },
        },
        "label_set_id": f"speciesnet-{info['version']}",
        "weights": [{"file": weight.name, "sha256": _sha256(weight)}],
        "runtime": {
            "framework": "pytorch",
            "framework_version": "torch",
            "python_version": "3.11",
            "adapter": "vanam-speciesnet",
        },
        "license": {
            "weights": "Apache-2.0 (per Kaggle listing; verify for distribution)",
            "use_restriction": None,
        },
        "training_data_summary": "See publisher paper/repo; not restated here.",
        "eval_data_summary": "Publisher-held; local frozen evaluation is Vanam's.",
        "created_by": "test-loop",
        "created_at": "2026-11-29",
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return dest


def _write_real_frames(p) -> None:
    """The generic fixtures register media rows only; real inference needs real pixels."""
    from PIL import Image

    rows = p.conn.execute("SELECT stored_relpath FROM media").fetchall()
    for i, r in enumerate(rows):
        path = p.root / r["stored_relpath"]
        path.parent.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGB", (640, 480), (60 + 10 * i, 90, 30))
        img.save(path, format="JPEG")


def _register(p, package: Path, name: str) -> int:
    data = inspect_package(package)
    cid = register_candidate(
        p,
        name=name,
        version=data["version"],
        role="classifier",
        weights_sha256=data["weights"][0]["sha256"],
        licence_chain_ok=False,
    )
    p.conn.execute(
        "INSERT INTO app_setting(key,value) VALUES (?,?)",
        (f"candidate_path:{cid}", str(package.resolve())),
    )
    p.conn.execute(
        "INSERT INTO app_setting(key,value) VALUES (?,?)",
        (f"candidate_manifest_sha256:{cid}", _sha256(package / "manifest.json")),
    )
    p.conn.commit()
    return cid


def test_trusted_candidate_loop_with_real_packages(labelled, tmp_path):  # noqa: F811
    p, eid, aid, uid = labelled
    allow(p)
    _write_real_frames(p)
    p.conn.execute("UPDATE split_assignment SET split='test_frozen'")
    p.conn.execute("UPDATE app_user SET role='range_officer' WHERE id=?", (uid,))
    p.conn.commit()
    pkg_a = _make_package(Path(DIR_A), tmp_path / "pkg-a", "speciesnet-always-crop")
    pkg_b = _make_package(Path(DIR_B), tmp_path / "pkg-b", "speciesnet-full-image")
    a = _register(p, pkg_a, "speciesnet-always-crop")
    b = _register(p, pkg_b, "speciesnet-full-image")

    set_a = generate_predictions(p, a, user_id=uid)
    set_b = generate_predictions(p, b, user_id=uid)
    row_a, preds_a = load_prediction_set(p, set_a)
    row_b, preds_b = load_prediction_set(p, set_b)
    assert row_a["weights_sha256"] != row_b["weights_sha256"]
    assert set(preds_a) == set(preds_b) == {eid}

    evaluation = compare_models(
        p,
        a=a,
        b=b,
        predictions_a={},
        predictions_b={},
        min_accuracy=0.0,
        max_regression=1.0,
        user_id=uid,
        prediction_sets=(set_a, set_b),
    )
    ev = p.conn.execute("SELECT * FROM evaluation_result WHERE id=?", (evaluation,)).fetchone()
    metrics = json.loads(ev["metrics_json"])
    assert [s["id"] for s in metrics["prediction_sets"]] == [set_a, set_b]
    assert metrics["candidate"]["n"] == 1

    from vanam.model_control import ControlError

    with pytest.raises(ControlError, match="licence"):
        activate(p, b, user_id=uid)
    p.conn.execute("UPDATE candidate_model SET licence_chain_ok=1 WHERE id IN (?,?)", (a, b))
    p.conn.commit()
    activate(p, b, user_id=uid)
    # active registry now overrides the configured spec for new analysis
    component = load_classifier("stock", project=p)
    assert component.info().name == "speciesnet-full-image"
    # rollback is refused: the first activation recorded no previous candidate
    with pytest.raises(ControlError, match="no previous"):
        rollback(p, "classifier", user_id=uid)
    # a second comparison makes a adoptable, and rollback restores b
    compare_models(
        p,
        a=b,
        b=a,
        predictions_a={},
        predictions_b={},
        min_accuracy=0.0,
        max_regression=1.0,
        user_id=uid,
        prediction_sets=(set_b, set_a),
    )
    activate(p, a, user_id=uid)
    assert rollback(p, "classifier", user_id=uid) == b
    component = load_classifier("stock", project=p)
    assert component.info().name == "speciesnet-full-image"


def test_prediction_set_refuses_tampered_hash(labelled, tmp_path):  # noqa: F811
    from vanam.predictions import PredictError

    p, eid, aid, uid = labelled
    allow(p)
    _write_real_frames(p)
    p.conn.execute("UPDATE split_assignment SET split='test_frozen'")
    p.conn.execute("UPDATE app_user SET role='range_officer' WHERE id=?", (uid,))
    p.conn.commit()
    pkg_a = _make_package(Path(DIR_A), tmp_path / "pkg-a2", "speciesnet-always-crop")
    a = _register(p, pkg_a, "speciesnet-always-crop")
    set_a = generate_predictions(p, a, user_id=uid)
    row, _ = load_prediction_set(p, set_a)
    payload = json.loads(row["predictions_json"])
    payload["predictions"] = {str(eid): ["tampered"]}
    # append-only trigger blocks UPDATE; simulate corruption by inserting a bad row
    p.conn.execute(
        "INSERT INTO prediction_set(candidate_id, role, generated_at, generated_by, "
        "generator_version, schema_version, weights_sha256, truth_snapshot_sha256, "
        "predictions_json, predictions_sha256, model_run_id) VALUES (?, 'classifier', "
        "'2026-01-01', NULL, 'vanam-predict-1', 1, 'x', 'x', ?, 'deadbeef', NULL)",
        (a, json.dumps(payload)),
    )
    bad_id = p.conn.execute("SELECT max(id) FROM prediction_set").fetchone()[0]
    with pytest.raises(PredictError, match="hash mismatch"):
        load_prediction_set(p, bad_id)
