"""fuse_v2 core (D-058): mean log-probability over crops, floor for unlisted labels."""
from __future__ import annotations

import math

import pytest

from vanam.events.fusion import FLOOR_EPS, crop_floor, logmean_fuse


def test_single_crop_with_full_distribution_is_unchanged():
    out = logmean_fuse([[("a", 0.7), ("b", 0.3)]])
    assert out == pytest.approx({"a": 0.7, "b": 0.3})


def test_result_is_softmax_of_mean_log_probability():
    # A product of experts: a crop that finds a label very unlikely (deer 0.04) pulls it
    # down hard, so the label every crop finds plausible (boar) wins.
    crops = [[("deer", 0.6), ("boar", 0.3)], [("deer", 0.6), ("boar", 0.3)],
             [("boar", 0.95), ("deer", 0.04)]]
    out = logmean_fuse(crops)
    assert sum(out.values()) == pytest.approx(1.0)
    zd = (2 * math.log(0.6) + math.log(0.04)) / 3
    zb = (2 * math.log(0.3) + math.log(0.95)) / 3
    assert out["boar"] == pytest.approx(math.exp(zb) / (math.exp(zb) + math.exp(zd)))
    assert max(out, key=out.get) == "boar"


def test_unlisted_label_gets_the_crop_floor():
    # Crop 2 lists only "a" at 0.9: "b" gets min(0.9, 1 - 0.9) = 0.1 there.
    out = logmean_fuse([[("a", 0.5), ("b", 0.5)], [("a", 0.9)]])
    za, zb = (math.log(0.5) + math.log(0.9)) / 2, (math.log(0.5) + math.log(0.1)) / 2
    expect_a = math.exp(za) / (math.exp(za) + math.exp(zb))
    assert out["a"] == pytest.approx(expect_a)


def test_crop_floor_bounds():
    assert crop_floor([0.6, 0.3]) == pytest.approx(0.1)
    assert crop_floor([0.5, 0.2]) == pytest.approx(0.2)
    assert crop_floor([0.99, 0.01]) == FLOOR_EPS  # nothing left over
    assert crop_floor([]) == FLOOR_EPS


def test_temperature_above_one_flattens_and_below_one_sharpens():
    crops = [[("a", 0.7), ("b", 0.3)]]
    base = logmean_fuse(crops)["a"]
    assert logmean_fuse(crops, temperature=2.0)["a"] < base
    assert logmean_fuse(crops, temperature=0.5)["a"] > base


def test_weights_and_empty_crops():
    crops = [[("a", 0.9), ("b", 0.1)], [], [("b", 0.9), ("a", 0.1)]]
    assert logmean_fuse(crops)["a"] == pytest.approx(0.5)
    assert logmean_fuse(crops, weights=[3.0, 1.0, 1.0])["a"] > 0.5
    assert logmean_fuse([[], []]) == {}


def test_bad_arguments_are_refused():
    with pytest.raises(ValueError):
        logmean_fuse([[("a", 1.0)]], temperature=0)
    with pytest.raises(ValueError):
        logmean_fuse([[("a", 1.0)]], weights=[1.0, 2.0])
