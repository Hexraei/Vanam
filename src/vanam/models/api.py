"""The model contract between the pipeline and any model component (docs/CONTEXT.md 7.1-7.2).

Behaviour rules every adapter follows:
- results come back in input order, exactly one per input, echoing the input path (and box);
- a bad item yields `error`, never an exception;
- no network access at call time;
- outputs are repeatable on the same machine within a stated tolerance.
Scores are model scores, not probabilities of being correct.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ComponentInfo:
    role: str                       # 'detector' | 'classifier'
    name: str
    version: str
    label_set_id: str | None        # classifier only
    weights_sha256: list[str]
    license: str                    # e.g. 'Apache-2.0', 'CC BY-NC 4.0'
    use_restriction: str | None     # e.g. 'non-commercial, evaluation only'
    source_url: str | None


@dataclass(frozen=True)
class Det:
    category: str                   # 'animal' | 'person' | 'vehicle'
    conf: float                     # model score, NOT probability of correctness
    x: float                        # normalized 0..1, top-left origin, relative to the
    y: float                        # ORIGINAL image or frame
    w: float
    h: float


@dataclass(frozen=True)
class DetectResult:
    path: str
    detections: Sequence[Det]
    error: str | None = None        # never raise per file


class Detector(Protocol):
    def info(self) -> ComponentInfo: ...

    def detect(self, image_paths: Sequence[str]) -> list[DetectResult]: ...


Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class ClassInput:
    path: str
    box: Box | None                 # normalized x, y, w, h; None = whole image


@dataclass(frozen=True)
class Cls:
    label: str                      # taxon string exactly as emitted
    score: float                    # classifier score, NOT calibrated probability


@dataclass(frozen=True)
class Suggestion:
    """A local species a reviewer may pick when the model's own label is a coarse taxon.
    Never the model's answer: the label and scores in top_k are untouched (D-200)."""
    slug: str
    name: str                       # common name
    scientific: str
    kind: str                       # raw | taxon | hint | listed (see vanam.models.local_species)
    score: float                    # raw SpeciesNet score behind the suggestion, 0 for listed


@dataclass(frozen=True)
class ClassifyResult:
    path: str
    box: Box | None
    top_k: Sequence[Cls]            # sorted descending, k >= 5 where the model allows
    error: str | None = None
    suggestions: Sequence[Suggestion] | None = None   # only when local_species = "suggest"


class Classifier(Protocol):
    def info(self) -> ComponentInfo: ...

    def classify(self, items: Sequence[ClassInput], *, country: str = "IND",
                 admin1: str | None = None) -> list[ClassifyResult]: ...


CATEGORIES = frozenset({"animal", "person", "vehicle"})
BOX_TOL = 1e-6


def box_is_valid(x: float, y: float, w: float, h: float) -> bool:
    return (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 and 0.0 < w <= 1.0 and 0.0 < h <= 1.0
            and x + w <= 1.0 + BOX_TOL and y + h <= 1.0 + BOX_TOL)
