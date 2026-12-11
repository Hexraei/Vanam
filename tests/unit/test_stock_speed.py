"""Stock adapter speed options: device choice and batched detection (no torch needed)."""

import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from vanam.models import stock
from vanam.models.api import Det
from vanam.models.registry import ModelUnavailable
from vanam.models.stock import DETECT_BATCH, StockDetector, resolve_device


def test_resolve_device_cpu_and_bad_value():
    assert resolve_device("cpu") == "cpu"
    with pytest.raises(ValueError):
        resolve_device("tpu")


def test_cuda_without_a_gpu_is_refused_and_auto_falls_back(monkeypatch):
    fake = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False))
    monkeypatch.setitem(sys.modules, "torch", fake)
    assert resolve_device("auto") == "cpu"
    with pytest.raises(ModelUnavailable, match="cuda"):
        resolve_device("cuda")
    fake.cuda.is_available = lambda: True
    assert resolve_device("auto") == "cuda" and resolve_device("cuda") == "cuda"


@pytest.fixture
def fake_torch(monkeypatch):
    transforms = SimpleNamespace(Compose=lambda steps: (lambda im: im.size),
                                 Resize=lambda size: None, ToTensor=lambda: None)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "torchvision", SimpleNamespace(transforms=transforms))
    monkeypatch.setitem(sys.modules, "torchvision.transforms", transforms)
    monkeypatch.setattr(stock, "_to_dets", lambda label, *rest: [
        Det(category="animal", conf=label, x=0.1, y=0.1, w=0.2, h=0.2)])


def _images(tmp_path, n, bad=()):
    paths = []
    for i in range(n):
        p = tmp_path / f"{i}.jpg"
        if i in bad:
            p.write_bytes(b"not a jpeg")
        else:
            Image.new("RGB", (40 + i, 30), "green").save(p)
        paths.append(str(p))
    return paths


def test_batched_detect_keeps_order_and_per_item_errors(tmp_path, fake_torch, monkeypatch):
    paths = _images(tmp_path, 2 * DETECT_BATCH + 3, bad={4})
    calls = []

    def forward(self, items):
        calls.append(len(items))
        if any(w == 40 + 7 for _, _, w, _ in items):        # image 7 breaks the model
            raise RuntimeError("bad tensor")
        return [(w / 1000, None, None) for _, _, w, _ in items]

    det = object.__new__(StockDetector)
    det.device = "cpu"
    monkeypatch.setattr(StockDetector, "_forward", forward)
    out = det.detect(paths)
    assert [r.path for r in out] == paths
    assert out[4].error and out[4].detections == []
    assert out[7].error == "bad tensor"
    ok = [i for i in range(len(paths)) if i not in (4, 7)]
    assert all(out[i].error is None and out[i].detections[0].conf == (40 + i) / 1000
               for i in ok)
    assert max(calls) <= DETECT_BATCH
