"""The detector weights are hash-checked BEFORE torch.load (D-161)."""

import hashlib

import pytest

from vanam.models import stock
from vanam.models.registry import ModelUnavailable


def _weights(tmp_path, data=b"not a real checkpoint"):
    p = tmp_path / "w.pth"
    p.write_bytes(data)
    return p


def test_mismatch_is_refused_before_anything_is_loaded(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(stock, "_load_megadetector", lambda w: called.append(w))
    with pytest.raises(ModelUnavailable, match="do not match"):
        stock.StockDetector(_weights(tmp_path))          # default pin, wrong file
    assert called == []


def test_missing_hash_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(stock, "_load_megadetector", lambda w: pytest.fail("loaded"))
    with pytest.raises(ModelUnavailable, match="no expected hash"):
        stock.StockDetector(_weights(tmp_path), expected_sha256="")


def test_matching_hash_goes_on_to_load(tmp_path, monkeypatch):
    data = b"abc"
    seen = []

    class _M:
        def to(self, device):
            return self
    monkeypatch.setattr(stock, "_load_megadetector", lambda w: seen.append(w) or _M())
    stock.StockDetector(_weights(tmp_path, data),
                        expected_sha256=hashlib.sha256(data).hexdigest())
    assert len(seen) == 1


def test_default_pin_is_the_runbook_hash():
    assert stock.MDV6_SHA256 == "8017129225455be75998195453282f1984aa1c46ebb77b05dd7db97f1bf79117"
