"""Record the real stock models' answers for demo cards A-C into demo-data/cache/.

Run from the repo root (weights installed with `vanam models fetch`; about 11 s per photo on a
laptop CPU, so about 10 minutes):
  uv run --python 3.11 python scripts/build_sample_cache.py
Writes demo-data/cache/stock-analysis-v1.json, which `vanam sample-data load` replays. The run
happens in a throwaway project; nothing else is touched. Demo data only.
"""
import json
import sys
import tempfile
from pathlib import Path

from vanam.analyze import analyze
from vanam.cameras import add_camera
from vanam.ingest.run import ingest
from vanam.models.registry import load_classifier, load_detector
from vanam.project import init_project, open_project
from vanam.sample_data import (
    CACHE_FILE,
    CARDS,
    Recorder,
    _apply_demo_settings,
    default_demo_dir,
)

demo = default_demo_dir()
out = demo / CACHE_FILE
with tempfile.TemporaryDirectory(prefix="vanam-sample-cache-") as tmp:
    root = init_project(Path(tmp) / "project", name="Sample cache")
    _apply_demo_settings(root)
    p = open_project(root)
    try:
        for folder, code, name, label in CARDS:
            add_camera(p, code, name, actor="cache")
            ingest(p, demo / folder, camera=code, label=label, actor="cache")
        rec = Recorder(load_detector("stock", p), load_classifier("stock", p))
        result = analyze(p, actor="cache", detector=rec.as_detector(),
                         classifier=rec.as_classifier())
        if result.detect_errors or result.classify_errors:
            sys.exit(f"errors: {result.errors}")
        doc = rec.document({"classify_min_conf": p.config.classify_min_conf,
                            "country": p.config.country})
    finally:
        p.close()
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(doc, separators=(",", ":"), sort_keys=True), encoding="utf-8")
print(f"wrote {out} ({out.stat().st_size} bytes, {len(doc['frames'])} photos)")
