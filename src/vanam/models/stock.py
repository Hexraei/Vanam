"""Stock adapters: MegaDetector MDV6-apa-rtdetr-e + SpeciesNet classifier (docs/CONTEXT.md
section 7.2, milestone M7).

Both wrap published, unmodified models behind the Detector / Classifier contract in api.py.
Findings that shaped this file are recorded in docs/DECISIONS.md (D-040, D-042):

- MDV6-apa-rtdetr-e loads through the Apache-2.0 RT-DETRv2 implementation bundled in
  PytorchWildlife 1.3.1 (weights from Zenodo, Apache-2.0), but NOT through
  PytorchWildlife's wrapper class: D-042 loads the checkpoint memory-mapped and offline,
  which also avoids that package's eager ultralytics/yolov5 imports.
- The SpeciesNet classifier takes external bounding boxes directly
  (SpeciesNetClassifier.preprocess(img, bboxes) + batch_predict), so MDV6 detections feed it
  without re-running its own detector. The country filter (SpeciesNet's geofence and roll-up
  on the top-5) is applied by StockClassifier (D-180).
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
    box_is_valid,
)
from vanam.models.local_species import MODES as LOCAL_SPECIES_MODES
from vanam.models.local_species import LocalSpeciesTable, load_table

MDV6_VERSION = "MDV6-apa-rtdetr-e"
MDV6_SHA256 = "8017129225455be75998195453282f1984aa1c46ebb77b05dd7db97f1bf79117"
MDV6_SOURCE = "https://zenodo.org/records/15398270 (MDV6-apa-rtdetr-e.pth)"
SPECIESNET_SOURCE = "https://github.com/google/cameratrapai (kaggle.com/models/google/speciesnet)"

# Detector returns everything above this floor; Vanam's own thresholds decide what matters.
DETECTION_FLOOR = 0.01
# Frames sent through the detector in one forward pass. Results are the same as one at a
# time; batching only cuts per-call overhead (measured by scripts/measure_vanam.py).
DETECT_BATCH = 8


def resolve_device(device: str) -> str:
    """'cpu' | 'cuda' | 'auto' (model.device in vanam.toml) to a torch device string.

    'cuda' with no usable GPU is refused rather than silently falling back, so a run never
    reports GPU speed it did not have."""
    if device not in ("cpu", "cuda", "auto"):
        raise ValueError(f"unknown device {device!r}; use cpu, cuda or auto")
    if device == "cpu":
        return "cpu"
    try:
        import torch  # noqa: PLC0415
        available = torch.cuda.is_available()
    except ImportError:
        available = False
    if device == "auto":
        return "cuda" if available else "cpu"
    if not available:
        from vanam.models.registry import ModelUnavailable
        raise ModelUnavailable(
            'model.device = "cuda" but no CUDA GPU is usable (install a CUDA build of torch, '
            'or set device = "auto" or "cpu")')
    return "cuda"

# Adapter preprocessing signatures (docs/CONTEXT.md 7.2). A candidate package manifest
# must declare input.preprocessing matching these exactly, plus the installed library
# version, or load_package refuses (activation gate; no candidate is above this bar).
MDV6_PREPROCESSING = {
    "library": "torchvision",
    "interpolation": "bilinear",
    "antialias": True,
    "letterbox": False,
    "normalisation": "none",
}
SPECIESNET_PREPROCESSING = {
    "library": "speciesnet",
    "interpolation": "package-internal",
    "antialias": "package-internal",
    "letterbox": False,
    "normalisation": "package-internal",
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_megadetector(weights: Path):
    """Load MDV6-apa-rtdetr-e memory-efficiently and offline (D-042).

    PytorchWildlife's MegaDetectorV6Apache class is NOT used: its torch.load materializes
    the whole 1.2 GB checkpoint (OOM on <=2 GB machines), its constructor downloads a
    ResNet101 backbone that the checkpoint then overwrites (breaks offline loading), and
    importing it pulls in PytorchWildlife's eager ultralytics/yolov5 imports. We load the
    same Apache-2.0 RT-DETRv2 implementation directly from the rtdetr_apache subtree with
    an mmap'd checkpoint and the backbone pretrained download disabled.
    """
    import importlib.util
    import sys

    spec = importlib.util.find_spec("PytorchWildlife")
    if spec is None or spec.origin is None:
        from vanam.models.registry import ModelUnavailable
        raise ModelUnavailable(
            "PytorchWildlife is not installed. Install the stock extras: "
            "uv sync --extra stock")
    import torch  # noqa: PLC0415
    import torch.nn as nn  # noqa: PLC0415

    pw_dir = Path(spec.origin).parent
    subtree = pw_dir / "models" / "detection" / "rtdetr_apache"
    config = subtree / "rtdetrv2_pytorch" / "configs" / "rtdetrv2" / (
        "rtdetrv2_r101vd_6x_megadetector.yml" if MDV6_VERSION.endswith("-e")
        else "rtdetrv2_r18vd_120e_megadetector.yml")
    # The subtree package uses relative imports, so it must be importable as
    # `rtdetrv2_pytorch`; this path entry avoids importing PytorchWildlife itself.
    sys.path.insert(0, str(subtree))
    try:
        from rtdetrv2_pytorch.src.core import YAMLConfig  # noqa: PLC0415
    finally:
        sys.path.remove(str(subtree))

    cfg = YAMLConfig(str(config), resume=None, PResNet={"pretrained": False})
    # weights_only=False: the checkpoint is a full training archive (ema/module), not a
    # plain state dict. StockDetector.__init__ checks the file's sha256 against the pinned
    # hash BEFORE calling this function (D-161), so unpickling only ever sees known bytes.
    checkpoint = torch.load(str(weights), map_location="cpu", mmap=True, weights_only=False)
    state = checkpoint["ema"]["module"] if "ema" in checkpoint else checkpoint["model"]
    cfg.model.load_state_dict(state)
    del checkpoint, state

    class _Model(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.model = cfg.model.deploy()
            self.postprocessor = cfg.postprocessor.deploy()

        def forward(self, images, orig_target_sizes):
            return self.postprocessor(self.model(images), orig_target_sizes)

    model = _Model().eval().requires_grad_(False)
    return model


def verify_weights(path: Path, expected_sha256: str | None) -> str:
    """Refuse a weights file whose sha256 is not the expected one, before torch.load."""
    from vanam.models.registry import ModelUnavailable
    expected = (expected_sha256 or "").strip().lower()
    if not expected:
        raise ModelUnavailable(
            f"no expected hash is set for the weights at {path.name}; refusing to load it")
    actual = _sha256(path)
    if actual != expected:
        raise ModelUnavailable(
            f"the weights at {path.name} do not match the expected sha256 "
            f"(expected {expected[:12]}..., found {actual[:12]}...); refusing to load them. "
            "Download the file again (docs/RUNBOOK.md, stock models).")
    return actual


class StockDetector(Detector):
    """MegaDetector MDV6-apa-rtdetr-e via the Apache RT-DETRv2 implementation (D-042)."""

    def __init__(self, weights: Path, device: str = "cpu",
                 expected_sha256: str | None = MDV6_SHA256):
        weights = Path(weights)
        if not weights.is_file():
            from vanam.models.registry import ModelUnavailable
            raise ModelUnavailable(
                f"MDV6 weights not found at {weights}. Download MDV6-apa-rtdetr-e.pth once "
                "(see docs/RUNBOOK.md, stock models) and set model.stock_detector_weights.")
        verify_weights(weights, expected_sha256)
        self._weights = weights
        self.device = resolve_device(device)
        try:
            self._model = _load_megadetector(weights).to(self.device)
        except ImportError as e:
            from vanam.models.registry import ModelUnavailable
            raise ModelUnavailable(
                "PytorchWildlife is not installed. Install the stock extras: "
                "uv sync --extra stock") from e

    def info(self) -> ComponentInfo:
        return ComponentInfo(
            role="detector", name="MegaDetector", version=MDV6_VERSION, label_set_id=None,
            weights_sha256=[_sha256(self._weights)], license="Apache-2.0",
            use_restriction=None, source_url=MDV6_SOURCE)

    def detect(self, image_paths: Sequence[str]) -> list[DetectResult]:
        out: list[DetectResult] = []
        for i in range(0, len(image_paths), DETECT_BATCH):
            out.extend(self._detect_batch(image_paths[i:i + DETECT_BATCH]))
        return out

    def _detect_batch(self, image_paths: Sequence[str]) -> list[DetectResult]:
        import torchvision.transforms as T  # noqa: PLC0415
        from PIL import Image

        transform = T.Compose([T.Resize((640, 640)), T.ToTensor()])
        results: dict[int, DetectResult] = {}
        loaded: list[tuple[int, object, int, int]] = []    # (index, tensor, width, height)
        for i, path in enumerate(image_paths):
            try:
                with Image.open(path) as im:
                    width, height = im.size
                    loaded.append((i, transform(im.convert("RGB")), width, height))
            except Exception as e:  # per-item error, never raise
                results[i] = DetectResult(path=str(path), detections=[], error=str(e))
        if loaded:
            try:
                outputs = self._forward(loaded)
            except Exception:
                # One bad item must not fail the batch: retry one at a time for per-item errors.
                outputs = []
                for item in loaded:
                    try:
                        outputs.extend(self._forward([item]))
                    except Exception as e:
                        outputs.append(e)
            for (i, _, width, height), res in zip(loaded, outputs, strict=True):
                path = str(image_paths[i])
                if isinstance(res, Exception):
                    results[i] = DetectResult(path=path, detections=[], error=str(res))
                else:
                    labels, boxes, scores = res
                    results[i] = DetectResult(
                        path=path, detections=_to_dets(labels, boxes, scores, width, height))
        return [results[i] for i in range(len(image_paths))]

    def _forward(self, items):
        import torch  # noqa: PLC0415

        batch = torch.stack([t for _, t, _, _ in items]).to(self.device)
        sizes = torch.tensor([[w, h] for _, _, w, h in items], device=self.device)
        with torch.no_grad():
            labels, boxes, scores = self._model(batch, sizes)
        return [(labels[k].cpu(), boxes[k].cpu(), scores[k].cpu()) for k in range(len(items))]


def _to_dets(labels, boxes, scores, width: int, height: int) -> list[Det]:
    keep = scores > DETECTION_FLOOR
    dets = []
    for label, box, conf in zip(labels[keep], boxes[keep], scores[keep], strict=True):
        # MDV6 boxes can extend past the image edge; clip to the frame.
        x1, y1, x2, y2 = (float(v) for v in box)
        x1, y1 = min(max(0.0, x1), width), min(max(0.0, y1), height)
        x2, y2 = min(max(x1, x2), width), min(max(y1, y2), height)
        if x2 - x1 <= 0.0 or y2 - y1 <= 0.0:
            continue
        dets.append(Det(
            category=("animal", "person", "vehicle")[int(label)],
            conf=float(conf),
            x=x1 / width,
            y=y1 / height,
            w=(x2 - x1) / width,
            h=(y2 - y1) / height))
    return dets


CLASSIFY_INPUTS = ("crop", "frame")
# Photos preprocessed (and held in memory as 480x480 arrays) before one classifier call.
CLASSIFY_CHUNK = 32


class StockClassifier(Classifier):
    """SpeciesNet classifier, fed either the whole frame or a crop of an external (MDV6) box.

    classify_input = "frame": every item is classified as the whole frame, as SpeciesNet's
    own pipeline does (the published model is a full_image model, D-180). "crop" keeps the
    earlier behaviour (D-051): the detector box is cropped first. The country filter (the
    SpeciesNet geofence and taxonomic roll-up) is applied to each top-5 in both modes."""

    applies_geofence = True
    classify_input = "crop"
    _geo_tables: tuple[dict, dict] | None = None
    local_species = "off"                  # "suggest" adds ClassifyResult.suggestions (D-200)
    _local_tables: dict[str, LocalSpeciesTable | None] | None = None

    def __init__(self, model_dir: Path, device: str = "cpu", classify_input: str = "crop",
                 local_species: str = "off"):
        if classify_input not in CLASSIFY_INPUTS:
            raise ValueError(f"unknown classify_input {classify_input!r}; use frame or crop")
        if local_species not in LOCAL_SPECIES_MODES:
            raise ValueError(f"unknown local_species {local_species!r}; use off or suggest")
        self.local_species = local_species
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
        self.classify_input = classify_input
        self.device = resolve_device(device)
        self._model = SpeciesNetClassifier(model_name=str(model_dir), device=self.device)
        self._labels_path = Path(self._model.model_info.classifier_labels)
        self._geo_tables: tuple[dict, dict] | None = None

    def info(self) -> ComponentInfo:
        full_image = self._model.model_info.type_ == "full_image"
        suffix = ("+vanam-frame-v1" if self.classify_input == "frame" else "+vanam-crop-v1")
        return ComponentInfo(
            role="classifier", name="SpeciesNet",
            version=self._model.model_info.version + (suffix if full_image else ""),
            label_set_id=f"speciesnet-{self._model.model_info.version}",
            weights_sha256=[_sha256(Path(self._model.model_info.classifier))],
            license="Apache-2.0", use_restriction=None, source_url=SPECIESNET_SOURCE)

    def _tables(self) -> tuple[dict, dict]:
        """SpeciesNet's taxonomy and geofence tables, read offline from the model folder
        (no weights are loaded by this)."""
        if self._geo_tables is None:
            from speciesnet.ensemble import SpeciesNetEnsemble
            ens = SpeciesNetEnsemble(model_name=str(self._dir), geofence=True)
            self._geo_tables = (ens.taxonomy_map, ens.geofence_map)
        return self._geo_tables

    def _geofence(self, top_k: list[Cls], country: str | None, admin1: str | None) -> list[Cls]:
        """SpeciesNet's own geofence + roll-up on the top-5: the processed label first, then
        the other labels that are allowed in this country (blocked ones are dropped)."""
        if not top_k or not country:
            return top_k
        from speciesnet.geofence_utils import (
            geofence_animal_classification,
            should_geofence_animal_classification,
        )
        taxonomy_map, geofence_map = self._tables()
        label, score, _source = geofence_animal_classification(
            labels=[c.label for c in top_k], scores=[c.score for c in top_k],
            country=country, admin1_region=admin1, taxonomy_map=taxonomy_map,
            geofence_map=geofence_map, enable_geofence=True)
        kept = [c for c in top_k if c.label != label and not should_geofence_animal_classification(
            c.label, country, admin1, geofence_map, True)]
        merged = [Cls(label=str(label), score=float(score)), *kept]
        return sorted(merged, key=lambda c: -c.score)   # stable: the processed label leads ties

    def _suggestions(self, shown: list[Cls], raw: list[Cls], country: str | None):
        """Local species the model's coarse answer contains (D-200), ordered by the raw top-5
        from before the country filter. None unless local_species = "suggest"; the label and
        scores in `shown` are never touched."""
        if self.local_species != "suggest":
            return None
        code = (country or "").upper()
        if self._local_tables is None:
            self._local_tables = {}
        if code not in self._local_tables:
            self._local_tables[code] = load_table(code) if code else None
        table = self._local_tables[code]
        if table is None or not shown:
            return ()
        return tuple(table.suggest(shown[0].label, raw))

    def classify(self, items: Sequence[ClassInput], *, country: str = "IND",
                 admin1: str | None = None) -> list:
        """One decode per photo, one classifier call per chunk of photos (not per box)."""
        out: list = [None] * len(items)
        for start in range(0, len(items), CLASSIFY_CHUNK):
            self._classify_chunk(items, range(start, min(len(items), start + CLASSIFY_CHUNK)),
                                 out, country, admin1)
        return out

    def _classify_chunk(self, items, indices, out, country, admin1) -> None:
        from PIL import Image
        from speciesnet.utils import BBox

        type_ = self._model.model_info.type_
        pending: list[int] = []
        paths: list[str] = []
        crops_list: list = []
        cached_path: str | None = None
        cached_img: Image.Image | None = None
        for i in indices:
            item = items[i]
            try:
                box = None if self.classify_input == "frame" else item.box
                if box is not None and not box_is_valid(*box):
                    out[i] = _cls_error(item, f"box {item.box} lies outside the image")
                    continue
                if item.path != cached_path:               # items of one photo are adjacent
                    with Image.open(item.path) as im:
                        cached_img = im.convert("RGB")
                    cached_path = item.path
                img = cached_img
                assert img is not None
                bboxes = None
                if type_ == "always_crop" and box is None:
                    box = (0.0, 0.0, 1.0, 1.0)  # contract: no box = whole image
                if box is not None:
                    if type_ == "full_image":
                        # A crop run: SpeciesNet full_image ignores bboxes, so honour the
                        # box before its own border-crop/resize preprocessing (D-051).
                        x, y, w, h = box
                        width, height = img.size
                        left, top = int(x * width), int(y * height)
                        right = max(left + 1, min(width, int((x + w) * width)))
                        bottom = max(top + 1, min(height, int((y + h) * height)))
                        img = img.crop((left, top, right, bottom))
                    else:
                        bboxes = [BBox(xmin=box[0], ymin=box[1], width=box[2], height=box[3])]
                crops_list.append(self._model.preprocess(img, bboxes))
                pending.append(i)
                paths.append(str(item.path))
            except Exception as e:  # per-item error, never raise
                out[i] = _cls_error(item, str(e))
        if not pending:
            return
        try:
            predictions = self._model.batch_predict(paths, crops_list, num_classes=5)
            if len(predictions) != len(pending):
                raise RuntimeError("classifier returned a different number of results")
        except Exception as e:
            for i in pending:
                out[i] = _cls_error(items[i], str(e))
            return
        for i, entry in zip(pending, predictions, strict=True):
            item = items[i]
            try:
                if "failures" in entry:
                    out[i] = _cls_error(item, ",".join(entry["failures"]))
                    continue
                top_k = []
                # speciesnet 5.0.6: each entry is {"classes": [...], "scores": [...]}.
                for classifications in entry.get("classifications_list", []):
                    for label, score in zip(
                            classifications.get("classes", []),
                            classifications.get("scores", []), strict=True):
                        top_k.append(Cls(label=str(label), score=float(score)))
                top_k.sort(key=lambda c: c.score, reverse=True)
                shown = self._geofence(top_k, country, admin1)
                out[i] = _cls_ok(item, shown, self._suggestions(shown, top_k, country))
            except Exception as e:  # per-item error, never raise
                out[i] = _cls_error(item, str(e))

def _cls_ok(item: ClassInput, top_k: list[Cls], suggestions=None):
    from vanam.models.api import ClassifyResult
    return ClassifyResult(path=str(item.path), box=item.box, top_k=top_k,
                          suggestions=suggestions)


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
