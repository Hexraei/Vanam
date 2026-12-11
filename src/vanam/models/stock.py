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

import contextlib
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

MDV6_VERSION = "MDV6-apa-rtdetr-e"
MDV6_SOURCE = "https://zenodo.org/records/15398270 (MDV6-apa-rtdetr-e.pth)"
SPECIESNET_VERSION = "5.0.6"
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
    # plain state dict. The file is sha256-verified by info() and hash-pinned in
    # docs/RUNBOOK.md before anyone points Vanam at it.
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


class StockDetector(Detector):
    """MegaDetector MDV6-apa-rtdetr-e via the Apache RT-DETRv2 implementation (D-042)."""

    def __init__(self, weights: Path, device: str = "cpu"):
        weights = Path(weights)
        if not weights.is_file():
            from vanam.models.registry import ModelUnavailable
            raise ModelUnavailable(
                f"MDV6 weights not found at {weights}. Download MDV6-apa-rtdetr-e.pth once "
                "(see docs/RUNBOOK.md, stock models) and set model.stock_detector_weights.")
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


class StockClassifier(Classifier):
    """SpeciesNet classifier on crops from external (MDV6) boxes, or the whole frame.

    Two code paths give the same crops (D-059):
    - batch_size None (default): one photo decode, one SpeciesNet preprocess and one model
      call per box, through SpeciesNet's own preprocess + batch_predict.
    - batch_size N (model.classify_batch): each photo is decoded once for all its boxes,
      crops are cut from the 8-bit image and only the crop is turned into floats, and the
      model runs on N crops per call with no autograd. The crop pixels are the same as
      SpeciesNet's own preprocess; scores match within float rounding.
    fp16 (model.classifier_fp16) runs the model in float16 on a CUDA GPU only. It changes
    scores slightly, so info() marks the version with "+fp16".
    """

    def __init__(self, model_dir: Path, device: str = "cpu", batch_size: int | None = None,
                 fp16: bool = False):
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
        self.device = resolve_device(device)
        self._model = SpeciesNetClassifier(model_name=str(model_dir), device=self.device)
        self._labels_path = Path(self._model.model_info.classifier_labels)
        self.batch_size = batch_size
        # float16 only where it is fast and supported; on CPU the option has no effect.
        self.fp16 = bool(fp16) and self.device == "cuda"

    def info(self) -> ComponentInfo:
        version = (self._model.model_info.version + "+vanam-crop-v1"
                   if self._model.model_info.type_ == "full_image"
                   else self._model.model_info.version)
        if getattr(self, "fp16", False):
            version += "+fp16"
        return ComponentInfo(
            role="classifier", name="SpeciesNet",
            version=version,
            label_set_id=f"speciesnet-{self._model.model_info.version}",
            weights_sha256=[_sha256(Path(self._model.model_info.classifier))],
            license="Apache-2.0", use_restriction=None, source_url=SPECIESNET_SOURCE)

    def classify(self, items: Sequence[ClassInput], *, country: str = "IND",
                 admin1: str | None = None) -> list:
        # country/admin1 are accepted by the contract; the raw SpeciesNet classifier does
        # not geofence (that is its ensemble step). Vanam does not silently filter here;
        # see D-040.
        if getattr(self, "batch_size", None):
            return self._classify_batched(items)
        from PIL import Image
        from speciesnet.utils import BBox

        out = []
        for item in items:
            try:
                if item.box is not None and not box_is_valid(*item.box):
                    out.append(_cls_error(item, f"box {item.box} lies outside the image"))
                    continue
                with Image.open(item.path) as im:
                    img = im.convert("RGB")
                bboxes = None
                box = item.box
                if self._model.model_info.type_ == "always_crop" and box is None:
                    box = (0.0, 0.0, 1.0, 1.0)  # contract: no box = whole image
                if box is not None:
                    if self._model.model_info.type_ == "full_image":
                        # SpeciesNet full_image ignores bboxes. Honor our crop contract
                        # before its own border-crop/resize preprocessing (D-051).
                        x, y, w, h = box
                        width, height = img.size
                        left, top = int(x * width), int(y * height)
                        right = max(left + 1, min(width, int((x + w) * width)))
                        bottom = max(top + 1, min(height, int((y + h) * height)))
                        img = img.crop((left, top, right, bottom))
                    else:
                        bboxes = [BBox(xmin=box[0], ymin=box[1],
                                       width=box[2], height=box[3])]
                crops = self._model.preprocess(img, bboxes)
                predictions = self._model.batch_predict([item.path], [crops],
                                                        num_classes=5)
                entry = predictions[0]
                if "failures" in entry:
                    out.append(_cls_error(item, ",".join(entry["failures"])))
                    continue
                top_k = []
                # speciesnet 5.0.6: each entry is {"classes": [...], "scores": [...]}.
                for classifications in entry.get("classifications_list", []):
                    for label, score in zip(
                            classifications.get("classes", []),
                            classifications.get("scores", []), strict=True):
                        top_k.append(Cls(label=str(label), score=float(score)))
                top_k.sort(key=lambda c: c.score, reverse=True)
                out.append(_cls_ok(item, top_k))
            except Exception as e:  # per-item error, never raise
                out.append(_cls_error(item, str(e)))
        return out


    # --- batched path (model.classify_batch, D-059) ------------------------------------

    def _classify_batched(self, items: Sequence[ClassInput]) -> list:
        """Decode each photo once, cut every box from it, run the model on batch_size crops
        at a time. Same crop rule and same output shape as the one-by-one path."""
        import torchvision.transforms.functional as F  # noqa: PLC0415
        from PIL import Image

        batch_size = int(self.batch_size or 1)
        out: list = [None] * len(items)
        groups: dict[str, list[int]] = {}
        for i, item in enumerate(items):
            groups.setdefault(str(item.path), []).append(i)
        pending: list[tuple[int, object]] = []
        for path, idxs in groups.items():
            todo = []
            for i in idxs:
                box = items[i].box
                if box is not None and not box_is_valid(*box):
                    out[i] = _cls_error(items[i], f"box {box} lies outside the image")
                else:
                    todo.append(i)
            if not todo:
                continue
            try:
                with Image.open(path) as im:
                    img = im.convert("RGB")
                full = F.pil_to_tensor(img)              # uint8, CHW, decoded once
            except Exception as e:  # per-item error, never raise
                for i in todo:
                    out[i] = _cls_error(items[i], str(e))
                continue
            for i in todo:
                try:
                    pending.append((i, self._crop(full, items[i].box)))
                except Exception as e:  # per-item error, never raise
                    out[i] = _cls_error(items[i], str(e))
                if len(pending) >= batch_size:
                    self._flush(items, pending, out)
                    pending = []
        if pending:
            self._flush(items, pending, out)
        return out

    def _crop(self, full, box):
        """One crop as SpeciesNet's preprocess makes it: 480x480 uint8 HWC numpy array.

        Cutting the 8-bit image first and converting only the crop to floats gives the same
        pixels as SpeciesNet (which converts the whole photo first): the 8-bit to float step
        is per pixel, and crops are plain slices."""
        import torch  # noqa: PLC0415
        import torchvision.transforms.functional as F  # noqa: PLC0415

        m = self._model
        height, width = int(full.shape[1]), int(full.shape[2])
        size = [m.IMG_SIZE, m.IMG_SIZE]
        if m.model_info.type_ == "always_crop":
            x, y, w, h = box if box is not None else (0.0, 0.0, 1.0, 1.0)
            # Same integer rule as speciesnet's preprocess (F.crop on the whole photo).
            crop = F.crop(full, int(y * height), int(x * width), int(h * height),
                          int(w * width))
        else:  # full_image: honour the box first (D-051), then SpeciesNet's border crop
            if box is not None:
                x, y, w, h = box
                left, top = int(x * width), int(y * height)
                right = max(left + 1, min(width, int((x + w) * width)))
                bottom = max(top + 1, min(height, int((y + h) * height)))
                full = full[:, top:bottom, left:right]
                height, width = bottom - top, right - left
            target = max(int(height * (1.0 - m.MAX_CROP_RATIO)), height - m.MAX_CROP_SIZE)
            crop = F.center_crop(full, [target, width])
        crop = F.convert_image_dtype(crop, torch.float32)
        crop = F.resize(crop, size, antialias=False)
        crop = F.convert_image_dtype(crop, torch.uint8)
        return crop.permute([1, 2, 0]).numpy()

    def _forward(self, arrays):
        import numpy as np  # noqa: PLC0415
        import torch  # noqa: PLC0415

        # Same scaling as speciesnet's batch_predict (float64 divide, then float32).
        batch = np.stack([a / 255.0 for a in arrays], axis=0, dtype=np.float32)
        x = torch.from_numpy(batch).to(self.device)
        amp = (torch.autocast("cuda", dtype=torch.float16) if self.fp16
               else contextlib.nullcontext())
        with torch.inference_mode(), amp:
            logits = self._model.model(x)
        return logits.float().cpu()

    def _flush(self, items, pending, out) -> None:
        import torch  # noqa: PLC0415

        try:
            logits_rows = list(self._forward([a for _, a in pending]))
        except Exception:
            # One bad crop must not fail the batch: retry one at a time for per-item errors.
            logits_rows = []
            for _, a in pending:
                try:
                    logits_rows.append(self._forward([a])[0])
                except Exception as e:
                    logits_rows.append(e)
        labels = self._model.labels
        for (i, _), row in zip(pending, logits_rows, strict=True):
            if isinstance(row, Exception):
                out[i] = _cls_error(items[i], str(row))
                continue
            scores = torch.softmax(row, dim=-1)
            top, idx = torch.topk(scores, k=min(5, int(scores.shape[-1])))
            out[i] = _cls_ok(items[i], [Cls(label=str(labels[int(j)]), score=float(s))
                                        for s, j in zip(top, idx, strict=True)])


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
