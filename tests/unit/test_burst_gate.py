"""Burst reuse gate (D-056): change measure, burst planning and config."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from vanam.burst_gate import (
    GateFrame,
    change,
    group_bursts,
    load_fingerprint,
    plan_burst,
    rule_string,
)
from vanam.config import ConfigError, load_config, render_default_config


def _scene(seed: int = 0, base: float = 120.0, spread: float = 12.0) -> np.ndarray:
    """A textured greyscale scene, 480x640, values around base."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:480, 0:640]
    a = base + spread * np.sin(xx / 23.0) * np.cos(yy / 31.0) + rng.normal(0, 3, (480, 640))
    return np.clip(a, 0, 255)


def _fp(tmp_path, a: np.ndarray, name: str):
    path = tmp_path / name
    Image.fromarray(a.astype(np.uint8), "L").save(path)
    fp = load_fingerprint(str(path))
    assert fp is not None
    return fp


def test_fingerprint_shape_crop_and_gamma(tmp_path):
    fp = _fp(tmp_path, np.full((480, 640), 64.0), "flat.png")
    assert fp.shape == (208, 320) and fp.dtype == np.float32
    assert np.allclose(fp, np.sqrt(64.0) * 16.0)          # gamma lift a = sqrt(a) * 16


def test_identical_frames_have_zero_change(tmp_path):
    a = _fp(tmp_path, _scene(1), "a.png")
    b = _fp(tmp_path, _scene(1), "b.png")
    assert change(a, b, 1.0) == 0.0


def test_global_brightness_shift_alone_is_not_a_change(tmp_path):
    scene = _scene(2)
    a = _fp(tmp_path, scene, "a.png")
    b = _fp(tmp_path, np.clip(scene + 20.0, 0, 255), "b.png")
    assert change(a, b, 1.0) <= 0.02


def test_dark_object_entering_a_dark_region_is_a_change(tmp_path):
    # The dusk warthog case: a dark animal walks into a dark part of the frame. A global
    # normalisation hid it; the gamma lift and per-tile spread make it count.
    scene = _scene(3, base=18.0, spread=4.0)
    with_animal = scene.copy()
    with_animal[300:360, 200:290] = 6.0
    a = _fp(tmp_path, scene, "a.png")
    b = _fp(tmp_path, with_animal, "b.png")
    score = change(a, b, 1.0)
    assert score > 0.02
    assert change(a, a, 1.0) == 0.0


def test_unreadable_image_gives_no_fingerprint(tmp_path):
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not an image at all")
    assert load_fingerprint(str(bad)) is None
    assert load_fingerprint(str(tmp_path / "missing.jpg")) is None


def test_rule_string_names_version_and_settings():
    assert rule_string(1.0, 0.02, 10) == "burst_gate_v1;z=1.0;max=0.02;win=10"


def still(fid, cam, t, media=None):
    return GateFrame(frame_id=fid, media_id=media or fid, frame_index=None, camera_id=cam,
                     time_utc=None if t is None else f"2026-03-01T18:00:{t:02d}+00:00")


def test_still_bursts_follow_camera_and_time_window():
    frames = [still(1, 1, 0), still(2, 1, 1), still(3, 1, 2),       # one burst
              still(4, 1, 30),                                       # 28 s later: new burst
              still(5, 2, 1),                                        # other camera
              still(6, None, 1), still(7, None, 2),                  # no camera: alone
              still(8, 1, None)]                                     # no time: alone
    bursts = group_bursts(frames, 10)
    assert [1, 2, 3] in bursts and [4] in bursts and [5] in bursts
    assert [6] in bursts and [7] in bursts and [8] in bursts
    assert sorted(f for b in bursts for f in b) == list(range(1, 9))


def test_still_window_is_measured_from_the_previous_still():
    frames = [still(1, 1, 0), still(2, 1, 8), still(3, 1, 16), still(4, 1, 27)]
    assert group_bursts(frames, 10) == [[1, 2, 3], [4]]


def test_video_frames_form_one_burst_per_media_in_frame_order():
    frames = [GateFrame(12, 7, 2, None, None), GateFrame(10, 7, 0, None, None),
              GateFrame(11, 7, 1, None, None), GateFrame(20, 8, 0, None, None)]
    assert group_bursts(frames, 10) == [[10, 11, 12], [20]]


def _planner(values: dict[int, float | None]):
    """Fingerprint stand-ins: equal values mean identical frames; None is unreadable."""
    loads: list[int] = []

    def fp(fid):
        loads.append(fid)
        v = values[fid]
        if v is None:
            return None
        rng = np.random.default_rng(int(v * 1000))
        return (rng.random((208, 320)) * 200).astype(np.float32)
    return fp, loads


def test_plan_reuses_frames_that_match_the_last_detected_frame():
    fp, _ = _planner({1: 1.0, 2: 1.0, 3: 5.0, 4: 5.0, 5: 1.0})
    detect, reuse = plan_burst([1, 2, 3, 4, 5], fp, z=1.0, max_change=0.02)
    assert detect == [1, 3, 5]                       # 5 is compared with 3, not with 1
    assert [(r.frame_id, r.source_frame_id) for r in reuse] == [(2, 1), (4, 3)]
    assert all(r.change_score == 0.0 for r in reuse)


def test_plan_never_reuses_unreadable_frames():
    fp, _ = _planner({1: 1.0, 2: None, 3: 1.0})
    detect, reuse = plan_burst([1, 2, 3], fp, z=1.0, max_change=0.02)
    assert 2 in detect and not any(r.frame_id == 2 for r in reuse)


def test_single_frame_burst_loads_nothing():
    fp, loads = _planner({1: 1.0})
    assert plan_burst([1], fp, z=1.0, max_change=0.02) == ([1], [])
    assert loads == []


def test_plan_on_resume_uses_frames_already_handled_in_the_run():
    fp, _ = _planner({1: 1.0, 2: 1.0, 3: 1.0})
    detect, reuse = plan_burst([1, 2, 3], fp, z=1.0, max_change=0.02,
                               fixed={1: "ref", 2: "skip"})
    assert detect == [] and [(r.frame_id, r.source_frame_id) for r in reuse] == [(3, 1)]


# --- config -----------------------------------------------------------------------------

def _write(tmp_path, text: str):
    (tmp_path / "vanam.toml").write_text(text, encoding="utf-8")
    return load_config(tmp_path)


def test_default_config_has_the_gate_off_with_placeholder_values(tmp_path):
    cfg = _write(tmp_path, render_default_config("X"))
    assert cfg.reuse_gate is False
    assert (cfg.reuse_tile_z, cfg.reuse_max_change, cfg.reuse_window_seconds) == (1.0, 0.02, 10)
    assert "not validated" in render_default_config("X").split("[analysis]")[1]


def test_old_config_without_analysis_section_keeps_the_gate_off(tmp_path):
    cfg = _write(tmp_path, '[project]\nname = "old"\n')
    assert cfg.reuse_gate is False and cfg.reuse_tile_z is None


def test_gate_on_needs_every_setting(tmp_path):
    with pytest.raises(ConfigError, match="reuse_max_change"):
        _write(tmp_path, "[analysis]\nreuse_gate = true\nreuse_tile_z = 1.0\n"
                         "reuse_window_seconds = 10\n")


@pytest.mark.parametrize("line,match", [
    ("reuse_gate = 1", "reuse_gate"),
    ("reuse_tile_z = 0", "reuse_tile_z"),
    ("reuse_tile_z = -1.5", "reuse_tile_z"),
    ('reuse_tile_z = "1"', "reuse_tile_z"),
    ("reuse_max_change = 1.5", "reuse_max_change"),
    ("reuse_max_change = -0.1", "reuse_max_change"),
    ("reuse_window_seconds = 0", "reuse_window_seconds"),
    ("reuse_window_seconds = true", "reuse_window_seconds"),
])
def test_gate_settings_are_validated(tmp_path, line, match):
    with pytest.raises(ConfigError, match=match):
        _write(tmp_path, f"[analysis]\n{line}\n")


def test_gate_settings_accept_edge_values(tmp_path):
    cfg = _write(tmp_path, "[analysis]\nreuse_gate = true\nreuse_tile_z = 0.5\n"
                           "reuse_max_change = 0\nreuse_window_seconds = 2.5\n")
    assert cfg.reuse_gate and cfg.reuse_max_change == 0.0 and cfg.reuse_window_seconds == 2.5
