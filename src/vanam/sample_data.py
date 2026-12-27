"""Optional sample data: the demo photos plus CACHED results of the real stock models (D-171).

`demo-data/cache/stock-analysis-v1.json` holds what MegaDetector MDV6-apa-rtdetr-e and SpeciesNet
4.0.3b returned for the demo photos, recorded once by scripts/build_sample_cache.py and keyed by
each photo's sha256. Loading replays those answers through the normal analysis pipeline, so a
sample project opens in seconds. The run is stored as a stock-model run whose parameters say
`cached_sample`; nothing here is a fake model, and nothing is run live.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from vanam.models.api import (
    Classifier,
    ClassifyResult,
    ClassInput,
    Cls,
    ComponentInfo,
    Det,
    Detector,
    DetectResult,
)

CACHE_FORMAT = 1
CACHE_FILE = Path("cache") / "stock-analysis-v1.json"
CARDS = (("CARD_A_CAM-01_Waterhole", "CAM-01", "Waterhole", "Sample card A"),
         ("CARD_B_CAM-02_NightTrail", "CAM-02", "Night trail", "Sample card B"),
         ("CARD_C_CAM-03_RoadCrossing", "CAM-03", "Road crossing", "Sample card C"))
# Demo values written by --accept-placeholders: placeholders, not validated settings.
DEMO_SETTINGS = {
    "# event_gap_seconds = 300": "event_gap_seconds = 300",
    "placeholder_thresholds_accepted = false": "placeholder_thresholds_accepted = true",
    "# session_idle_minutes = 30": "session_idle_minutes = 30",
    "# session_max_hours = 12": "session_max_hours = 12",
}


class SampleDataError(Exception):
    pass


def _sha(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _box_key(box: Sequence[float] | None) -> str:
    return "whole" if box is None else ",".join(f"{v:.6f}" for v in box)


def _info(data: dict) -> ComponentInfo:
    return ComponentInfo(**{**data, "weights_sha256": list(data["weights_sha256"])})


def compact(doc: dict) -> dict:
    """Round every recorded number to 6 decimals so the file stays small."""
    for frame in doc["frames"].values():
        frame["detections"] = [[c, round(conf, 6), round(x, 6), round(y, 6), round(w, 6),
                                round(h, 6)] for c, conf, x, y, w, h in frame["detections"]]
        frame["classes"] = {k: [[lab, round(sc, 6)] for lab, sc in v]
                            for k, v in frame["classes"].items()}
    return doc


class Recorder:
    """Wraps the real detector and classifier and remembers every answer for the cache file."""

    def __init__(self, detector: Detector, classifier: Classifier) -> None:
        self.frames: dict[str, dict] = {}
        self.detector, self.classifier = detector, classifier
        self._sha: dict[str, str] = {}

    def _key(self, path: str) -> str:
        if path not in self._sha:
            self._sha[path] = _sha(path)
        return self._sha[path]

    def document(self, params: dict) -> dict:
        return compact({"format": CACHE_FORMAT,
                        "source": "stock models run once on the demo photos; numbers rounded "
                                  "to 6 decimals",
                        "detector": asdict(self.detector.info()),
                        "classifier": asdict(self.classifier.info()), "params": params,
                        "frames": self.frames})

    def as_detector(self) -> Detector:
        rec = self

        class _D:
            def info(self) -> ComponentInfo:
                return rec.detector.info()

            def detect(self, image_paths: Sequence[str]) -> list[DetectResult]:
                results = rec.detector.detect(image_paths)
                for r in results:
                    if r.error:
                        raise SampleDataError(f"cannot cache a failed frame: {r.path}: {r.error}")
                    rec.frames.setdefault(rec._key(r.path), {"detections": [], "classes": {}})[
                        "detections"] = [[d.category, d.conf, d.x, d.y, d.w, d.h]
                                         for d in r.detections]
                return results
        return _D()

    def as_classifier(self) -> Classifier:
        rec = self

        class _C:
            applies_geofence = getattr(rec.classifier, "applies_geofence", False)

            def info(self) -> ComponentInfo:
                return rec.classifier.info()

            def classify(self, items: Sequence[ClassInput], *, country: str = "IND",
                         admin1: str | None = None) -> list[ClassifyResult]:
                results = rec.classifier.classify(items, country=country, admin1=admin1)
                for r in results:
                    if r.error:
                        raise SampleDataError(f"cannot cache a failed crop: {r.path}: {r.error}")
                    frame = rec.frames.setdefault(rec._key(r.path),
                                                  {"detections": [], "classes": {}})
                    frame["classes"][_box_key(r.box)] = [[c.label, c.score] for c in r.top_k]
                return results
        return _C()


class CachedDetector:
    def __init__(self, doc: dict) -> None:
        self._info, self._frames = _info(doc["detector"]), doc["frames"]

    def info(self) -> ComponentInfo:
        return self._info

    def detect(self, image_paths: Sequence[str]) -> list[DetectResult]:
        out = []
        for path in image_paths:
            frame = self._frames.get(_sha(path))
            if frame is None:
                out.append(DetectResult(path=str(path), detections=[],
                                        error="not in the cached sample results"))
            else:
                out.append(DetectResult(path=str(path), detections=[
                    Det(category=c, conf=conf, x=x, y=y, w=w, h=h)
                    for c, conf, x, y, w, h in frame["detections"]]))
        return out


class CachedClassifier:
    applies_geofence = True    # the recorded answers already went through SpeciesNet's filter

    def __init__(self, doc: dict) -> None:
        self._info, self._frames = _info(doc["classifier"]), doc["frames"]

    def info(self) -> ComponentInfo:
        return self._info

    def classify(self, items: Sequence[ClassInput], *, country: str = "IND",
                 admin1: str | None = None) -> list[ClassifyResult]:
        out = []
        for item in items:
            frame = self._frames.get(_sha(item.path))
            top = None if frame is None else frame["classes"].get(_box_key(item.box))
            if top is None:
                out.append(ClassifyResult(path=str(item.path), box=item.box, top_k=[],
                                          error="not in the cached sample results"))
            else:
                out.append(ClassifyResult(path=str(item.path), box=item.box,
                                          top_k=[Cls(label=lab, score=s) for lab, s in top]))
        return out


def default_demo_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "demo-data"


def read_cache(demo_dir: Path) -> dict:
    path = demo_dir / CACHE_FILE
    if not path.is_file():
        raise SampleDataError(f"the cached sample results {path} were not found; pass "
                              "--demo-data with the demo-data folder of the Vanam source")
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("format") != CACHE_FORMAT:
        raise SampleDataError(f"{path} has format {doc.get('format')}; this Vanam reads "
                              f"format {CACHE_FORMAT}")
    return doc


def _apply_demo_settings(root: Path) -> None:
    toml = root / "vanam.toml"
    text = toml.read_text(encoding="utf-8")
    for old, new in DEMO_SETTINGS.items():
        text = text.replace(old, new, 1)
    toml.write_text(text, encoding="utf-8")


def load_sample(project, demo_dir: Path, *, actor: str, accept_placeholders: bool = False):
    """Import cards A-C and analyse them from the cache. Returns the project (reopened if
    the config had to change) and the AnalyzeResult."""
    from vanam.analyze import analyze
    from vanam.cameras import CameraError, add_camera
    from vanam.events.fusion import fuse_events
    from vanam.events.grouping import group_events
    from vanam.ingest.run import ingest
    from vanam.project import open_project

    doc = read_cache(demo_dir)
    if project.conn.execute("SELECT 1 FROM model_run WHERE hardware_json LIKE '%cached_sample%'"
                            ).fetchone():
        raise SampleDataError("the sample data is already loaded in this project")
    if project.config.detector == "mock" or project.config.classifier == "mock":
        raise SampleDataError("the cached results come from the real stock models; this "
                              "project is set to mock models")
    cfg = project.config
    if cfg.event_gap_seconds is None or not cfg.placeholder_thresholds_accepted \
            or cfg.session_idle_minutes is None or cfg.session_max_hours is None:
        if not accept_placeholders:
            raise SampleDataError(
                "vanam.toml needs event_gap_seconds, session_idle_minutes, session_max_hours and "
                "placeholder_thresholds_accepted = true (placeholders are fine for a demo). Set "
                "them, or rerun with --accept-placeholders to write demo placeholders.")
        root = project.root
        project.close()
        _apply_demo_settings(root)
        project = open_project(root)
    for _folder, code, name, _label in CARDS:
        try:
            add_camera(project, code, name, actor=actor)
        except CameraError:
            pass
    for folder, code, _name, label in CARDS:
        source = demo_dir / folder
        if not source.is_dir():
            raise SampleDataError(f"demo card {source} not found")
        ingest(project, source, camera=code, label=label, actor=actor)
    result = analyze(project, actor=actor, detector=CachedDetector(doc),
                     classifier=CachedClassifier(doc),
                     hardware_extra={"cached_sample": doc["source"]})
    if result.detect_errors or result.classify_errors:
        raise SampleDataError(f"{result.detect_errors + result.classify_errors} photo(s) are "
                              "not in the cached sample results; the demo photos changed")
    fuse_events(project, group_events(project, actor=actor).run_id)
    return project, result
