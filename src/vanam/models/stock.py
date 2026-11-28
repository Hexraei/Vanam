"""Stock adapters: MegaDetector MDV6-apa-rtdetr-e + SpeciesNet classifier (docs/CONTEXT.md
section 7.2, milestone M7).

Both wrap published, unmodified models behind the Detector / Classifier contract in api.py.
Findings that shaped this file are recorded in docs/DECISIONS.md (D-040):

- MDV6-apa-rtdetr-e loads through PytorchWildlife 1.3.1's MegaDetectorV6Apache class
  (Apache-2.0 RT-DETR path; weights from Zenodo, Apache-2.0).
- The SpeciesNet classifier takes external bounding boxes directly
  (SpeciesNetClassifier.preprocess(img, bboxes) + batch_predict), so MDV6 detections feed it
  without re-running its own detector. Raw classifier top-k is returned; SpeciesNet's
  geographic filtering lives in its ensemble step and is NOT applied here.
- Neither library reads video; Vanam's own frame extraction (M4) covers that.

Weights are NEVER downloaded at call time: both adapters load from local paths only. Get the
weights once (see docs/RUNBOOK.md) and point vanam.toml at them:

    [model]
    detector = "stock"
    classifier = "stock"
    stock_detector_weights = "weights/MDV6-apa-rtdetr-e.pth"
    stock_classifier_dir = "weights/speciesnet"

Paths are project-relative. Missing files or missing optional dependencies raise
ModelUnavailable with a clear message; the contract tests skip in that case (gate G4).
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Sequence
from pathlib import Path

from vanam.models.api import (
    Classifier,
    ClassInput,
    Cls,
    ComponentInfo,
    Det,
    Detector,
    DetectResult,
)

MDV6_VERSION = "MDV6-apa-rtdetr-e"
MDV6_SOURCE = "https://zenodo.org/records/15398270 (MDV6-apa-rtdetr-e.pth)"
SPECIESNET_VERSION = "5.0.6"
SPECIESNET_SOURCE = "https://github.com/google/cameratrapai (kaggle.com/models/google/speciesnet)"

# Detector returns everything above this floor; Vanam's own thresholds decide what matters.
DETECTION_FLOOR = 0.01


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class StockDetector(Detector):
    """MegaDetector MDV6-apa-rtdetr-e via PytorchWildlife's Apache RT-DETR path."""

    def __init__(self, weights: Path):
        weights = Path(weights)
        if not weights.is_file():
            from vanam.models.registry import ModelUnavailable
            raise ModelUnavailable(
                f"MDV6 weights not found at {weights}. Download MDV6-apa-rtdetr-e.pth once "
                "(see docs/RUNBOOK.md, stock models) and set model.stock_detector_weights.")
        try:
            from PytorchWildlife.models.detection.rtdetr_apache.megadetectorv6_apache import (
                MegaDetectorV6Apache,
            )
        except ImportError as e:
            from vanam.models.registry import ModelUnavailable
            raise ModelUnavailable(
                "PytorchWildlife is not installed. Install the stock extras: "
                "uv sync --extra stock") from e
        self._weights = weights
        self._model = MegaDetectorV6Apache(
            weights=str(weights), device="cpu", pretrained=True, version=MDV6_VERSION)

    def info(self) -> ComponentInfo:
        return ComponentInfo(
            role="detector", name="MegaDetector", version=MDV6_VERSION, label_set_id=None,
            weights_sha256=[_sha256(self._weights)], license="Apache-2.0",
            use_restriction=None, source_url=MDV6_SOURCE)

    def detect(self, image_paths: Sequence[str]) -> list[DetectResult]:
        from PIL import Image

        out = []
        for path in image_paths:
            try:
                with Image.open(path) as im:
                    width, height = im.size
                    im.convert("RGB")  # fail here on corrupt/truncated files
                result = self._model.single_image_detection(
                    str(path), det_conf_thres=DETECTION_FLOOR)
                dets = []
                sv_dets = result["detections"]
                for (x1, y1, x2, y2), conf, class_id in zip(
                        sv_dets.xyxy, sv_dets.confidence, sv_dets.class_id, strict=True):
                    dets.append(Det(
                        category=("animal", "person", "vehicle")[int(class_id)],
                        conf=float(conf),
                        x=max(0.0, float(x1) / width),
                        y=max(0.0, float(y1) / height),
                        w=min(1.0, float(x2 - x1) / width),
                        h=min(1.0, float(y2 - y1) / height)))
                out.append(DetectResult(path=str(path), detections=dets))
            except Exception as e:  # per-item error, never raise
                out.append(DetectResult(path=str(path), detections=[], error=str(e)))
        return out


class StockClassifier(Classifier):
    """SpeciesNet classifier on crops from external (MDV6) boxes, or the whole frame."""

    def __init__(self, model_dir: Path):
        model_dir = Path(model_dir)
        if not model_dir.is_dir():
            from vanam.models.registry import ModelUnavailable
            raise ModelUnavailable(
                f"SpeciesNet model folder not found at {model_dir}. Download the SpeciesNet "
                "model once (see docs/RUNBOOK.md, stock models) and set "
                "model.stock_classifier_dir.")
        try:
            from speciesnet import SpeciesNetClassifier
        except ImportError as e:
            from vanam.models.registry import ModelUnavailable
            raise ModelUnavailable(
                "speciesnet is not installed. Install the stock extras: "
                "uv sync --extra stock") from e
        self._dir = model_dir
        self._model = SpeciesNetClassifier(model_name=str(model_dir), device="cpu")
        self._labels_path = Path(self._model.model_info.classifier_labels)

    def info(self) -> ComponentInfo:
        return ComponentInfo(
            role="classifier", name="SpeciesNet", version=SPECIESNET_VERSION,
            label_set_id=f"speciesnet-{SPECIESNET_VERSION}",
            weights_sha256=[_sha256(Path(self._model.model_info.classifier))],
            license="Apache-2.0", use_restriction=None, source_url=SPECIESNET_SOURCE)

    def classify(self, items: Sequence[ClassInput], *, country: str = "IND",
                 admin1: str | None = None) -> list:
        # country/admin1 are accepted by the contract; the raw SpeciesNet classifier does
        # not geofence (that is its ensemble step). Vanam does not silently filter here;
        # see D-040.
        from PIL import Image
        from speciesnet.utils import BBox

        out = []
        for item in items:
            try:
                with Image.open(item.path) as im:
                    img = im.convert("RGB")
                bboxes = None
                if item.box is not None:
                    bboxes = [BBox(xmin=item.box[0], ymin=item.box[1],
                                   width=item.box[2], height=item.box[3])]
                crops = self._model.preprocess(img, bboxes)
                predictions = self._model.batch_predict([item.path], [crops],
                                                        num_classes=5)
                entry = predictions[0]
                if "failures" in entry:
                    out.append(_cls_error(item, ",".join(entry["failures"])))
                    continue
                top_k = []
                for classifications in entry.get("classifications_list", []):
                    for label, score in classifications:
                        top_k.append(Cls(label=str(label), score=float(score)))
                out.append(_cls_ok(item, top_k))
            except Exception as e:  # per-item error, never raise
                out.append(_cls_error(item, str(e)))
        return out


def _cls_ok(item: ClassInput, top_k: list[Cls]):
    from vanam.models.api import ClassifyResult
    return ClassifyResult(path=str(item.path), box=item.box, top_k=top_k)


def _cls_error(item: ClassInput, error: str):
    from vanam.models.api import ClassifyResult
    return ClassifyResult(path=str(item.path), box=item.box, top_k=[], error=error)


def stock_weights_from_env() -> tuple[Path | None, Path | None]:
    """Contract tests and ad-hoc runs point at stock weights through the environment:
    VANAM_STOCK_DETECTOR_WEIGHTS (the .pth file) and VANAM_STOCK_CLASSIFIER_DIR
    (the SpeciesNet model folder)."""
    det = os.environ.get("VANAM_STOCK_DETECTOR_WEIGHTS")
    cls = os.environ.get("VANAM_STOCK_CLASSIFIER_DIR")
    return (Path(det) if det else None, Path(cls) if cls else None)
