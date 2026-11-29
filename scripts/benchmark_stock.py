"""Benchmark the stock models on a folder of images (docs/CONTEXT.md milestone M7).

Figures are THIS MACHINE ONLY, for capacity planning on field laptops. They are not
publisher figures and not validation results (spec section 12 applies).

Usage:
    uv run --extra stock python scripts/benchmark_stock.py IMAGES_DIR [--limit N]

Needs VANAM_STOCK_DETECTOR_WEIGHTS and VANAM_STOCK_CLASSIFIER_DIR (or edit the paths
below). Prints detector and classifier throughput with and without detections.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from vanam.models.api import ClassInput
from vanam.models.registry import load_classifier, load_detector


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    folder = Path(sys.argv[1])
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 50
    paths = sorted(str(p) for p in folder.iterdir()
                   if p.suffix.lower() in (".jpg", ".jpeg", ".png"))[:limit]
    if not paths:
        print(f"no images in {folder}")
        return 2

    detector = load_detector("stock")
    start = time.perf_counter()
    det_results = detector.detect(paths)
    det_s = time.perf_counter() - start
    n_dets = sum(len(r.detections) for r in det_results)
    errors = sum(1 for r in det_results if r.error)
    info = detector.info()
    print(f"detector: {info.name} {info.version} (sha256 {info.weights_sha256[0][:12]}...)")
    print(f"  {len(paths)} image(s) in {det_s:.1f}s = {len(paths) / det_s:.2f} img/s, "
          f"{n_dets} detection(s), {errors} per-item error(s)")

    items = [ClassInput(path=r.path, box=(d.x, d.y, d.w, d.h))
             for r in det_results if not r.error for d in r.detections[:3]]
    if items:
        classifier = load_classifier("stock")
        start = time.perf_counter()
        cls_results = classifier.classify(items)
        cls_s = time.perf_counter() - start
        cinfo = classifier.info()
        errors = sum(1 for r in cls_results if r.error)
        print(f"classifier: {cinfo.name} {cinfo.version} "
              f"(sha256 {cinfo.weights_sha256[0][:12]}...)")
        print(f"  {len(items)} crop(s) in {cls_s:.1f}s = {len(items) / cls_s:.2f} crop/s, "
              f"{errors} per-item error(s)")
    else:
        print("classifier: skipped (no detections to classify)")
    print("These are this-machine figures only; not validation results.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
