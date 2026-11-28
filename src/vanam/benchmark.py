"""Measured same-machine benchmark, separate load and inference times."""
from __future__ import annotations

import json
import platform
import time
from dataclasses import asdict
from pathlib import Path

from vanam.models.api import ClassInput
from vanam.models.registry import is_mock, load_classifier, load_detector
from vanam.project import Project
from vanam.timeutil import now_utc


def benchmark(p: Project, folder: Path, *, limit: int = 50) -> dict:
    if limit < 1 or not folder.is_dir():
        raise ValueError('an existing image folder and positive limit are required')
    paths = sorted(str(x) for x in folder.iterdir()
                   if x.suffix.lower() in ('.jpg', '.jpeg', '.png'))[:limit]
    if not paths:
        raise ValueError('folder contains no JPEG/PNG images')
    started = time.perf_counter()
    det = load_detector(p.config.detector, p)
    cls = load_classifier(p.config.classifier, p)
    load_seconds = time.perf_counter() - started
    started = time.perf_counter()
    detected = det.detect(paths)
    det_seconds = time.perf_counter() - started
    items = [ClassInput(r.path, (d.x, d.y, d.w, d.h)) for r in detected if not r.error
             for d in r.detections if d.category == 'animal']
    started = time.perf_counter()
    classified = cls.classify(items) if items else []
    cls_seconds = time.perf_counter() - started
    result = {'at': now_utc(), 'platform': platform.platform(), 'python': platform.python_version(),
              'is_mock': is_mock(det) or is_mock(cls), 'images': len(paths), 'crops': len(items),
              'load_seconds': load_seconds, 'detect_seconds': det_seconds,
              'classify_seconds': cls_seconds,
              'detector': asdict(det.info()), 'classifier': asdict(cls.info()),
              'detect_errors': sum(bool(r.error) for r in detected),
              'classify_errors': sum(bool(r.error) for r in classified),
              'scope': 'This machine and sample only; not field performance or validation.'}
    out = p.root / 'benchmarks'
    out.mkdir(exist_ok=True)
    path = out / (now_utc().replace(':', '').replace('.', '') + '.json')
    with path.open('x', encoding='utf-8') as f:
        json.dump(result, f, sort_keys=True, indent=2)
    result['report_path'] = str(path)
    return result
