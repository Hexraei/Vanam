"""Mock adapters: FAKE outputs for development and tests (docs/CONTEXT.md 7.1).

Outputs are a deterministic function of the file's bytes (and the box), so the same content
always gives the same fake result, whatever its name. Files are decoded like a real model would,
so unreadable or truncated images produce per-item errors. Runs using these adapters are
recorded with model_run.is_mock = 1, labelled "MOCK MODEL: outputs are fake", and cannot be
exported.
"""

from __future__ import annotations

import hashlib
import io
import random
from collections.abc import Sequence

from PIL import Image, UnidentifiedImageError

from vanam.models.api import (
    ClassifyResult,
    ClassInput,
    Cls,
    ComponentInfo,
    Det,
    DetectResult,
    box_is_valid,
)

MOCK_RESTRICTION = "MOCK: fake outputs for development only; never use or export"

# Real taxon names so later stages (label mapping, UI) are exercised; the scores are fake.
MOCK_LABELS = (
    "panthera tigris", "panthera pardus", "cuon alpinus", "melursus ursinus", "sus scrofa",
    "axis axis", "rusa unicolor", "bos gaurus", "elephas maximus", "lepus nigricollis",
    "hystrix indica", "herpestes edwardsii", "pavo cristatus", "canis aureus",
)


def _decoded_bytes(path: str) -> bytes:
    """Read and fully decode an image; raises OSError/ValueError if that fails."""
    with open(path, "rb") as f:
        data = f.read()
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
    except UnidentifiedImageError as e:
        raise OSError("not a recognised image format") from e
    return data


def _err(e: BaseException) -> str:
    return f"{type(e).__name__}: {e}"


class MockDetector:
    is_mock = True

    def info(self) -> ComponentInfo:
        return ComponentInfo(role="detector", name="mock-detector", version="1",
                             label_set_id=None, weights_sha256=[], license="Apache-2.0",
                             use_restriction=MOCK_RESTRICTION, source_url=None)

    def detect(self, image_paths: Sequence[str]) -> list[DetectResult]:
        out = []
        for path in image_paths:
            try:
                data = _decoded_bytes(path)
            except Exception as e:  # noqa: BLE001 - contract: never raise per file
                out.append(DetectResult(path=path, detections=[], error=_err(e)))
                continue
            rng = random.Random(hashlib.sha256(b"vanam-mock-detector-v1\0" + data).digest())
            n = 0 if rng.random() < 0.45 else 1 + (rng.random() < 0.3) + (rng.random() < 0.1)
            dets = []
            for _ in range(n):
                roll = rng.random()
                category = "animal" if roll < 0.85 else "person" if roll < 0.95 else "vehicle"
                w, h = rng.uniform(0.05, 0.5), rng.uniform(0.05, 0.5)
                x, y = rng.uniform(0.0, 1.0 - w), rng.uniform(0.0, 1.0 - h)
                dets.append(Det(category=category, conf=round(rng.uniform(0.02, 0.99), 4),
                                x=round(x, 4), y=round(y, 4), w=round(w, 4), h=round(h, 4)))
            out.append(DetectResult(path=path, detections=dets))
        return out


class MockClassifier:
    is_mock = True
    label_set_id = "mock-labels-v1"

    def info(self) -> ComponentInfo:
        return ComponentInfo(role="classifier", name="mock-classifier", version="1",
                             label_set_id=self.label_set_id, weights_sha256=[],
                             license="Apache-2.0", use_restriction=MOCK_RESTRICTION,
                             source_url=None)

    def classify(self, items: Sequence[ClassInput], *, country: str = "IND",
                 admin1: str | None = None) -> list[ClassifyResult]:
        out = []
        for item in items:
            if item.box is not None and not box_is_valid(*item.box):
                out.append(ClassifyResult(item.path, item.box, [],
                                          error=f"box {item.box} lies outside the image"))
                continue
            try:
                data = _decoded_bytes(item.path)
            except Exception as e:  # noqa: BLE001 - contract: never raise per file
                out.append(ClassifyResult(item.path, item.box, [], error=_err(e)))
                continue
            seed = hashlib.sha256(b"vanam-mock-classifier-v1\0" + data
                                  + repr(item.box).encode()).digest()
            rng = random.Random(seed)
            labels = rng.sample(MOCK_LABELS, 5)
            raw = [rng.random() ** 2 + 1e-3 for _ in labels]
            total = sum(raw) / rng.uniform(0.6, 1.0)
            top = sorted((Cls(label, round(r / total, 4)) for label, r in zip(labels, raw,
                                                                              strict=True)),
                         key=lambda c: c.score, reverse=True)
            out.append(ClassifyResult(item.path, item.box, top))
        return out
