"""Project root creation, config loading and discovery."""

import pytest

from vanam.config import ConfigError, load_config
from vanam.db.repo import _migrations, connect, current_version
from vanam.project import ProjectError, find_project_root, init_project

FOLDERS = ["originals", "frames", "exports", "calibration", "logs", "backups", "quarantine"]


def test_init_creates_layout_config_and_migrated_db(tmp_path):
    root = tmp_path / "division"
    init_project(root, name="Test Division")
    for folder in FOLDERS:
        assert (root / folder).is_dir()
    assert (root / "vanam.toml").is_file()
    conn = connect(root / "vanam.sqlite")
    assert current_version(conn) == len(_migrations())
    conn.close()


def test_init_refuses_to_overwrite_existing_project(tmp_path):
    init_project(tmp_path / "p", name="P")
    (tmp_path / "p" / "vanam.toml").write_text("# edited by operator\n", encoding="utf-8")
    with pytest.raises(ProjectError, match="already"):
        init_project(tmp_path / "p", name="P")
    assert (tmp_path / "p" / "vanam.toml").read_text(encoding="utf-8") == "# edited by operator\n"


def test_default_config_values(tmp_path):
    init_project(tmp_path / "p", name="P")
    cfg = load_config(tmp_path / "p")
    assert cfg.name == "P"
    assert cfg.timezone == "Asia/Kolkata"
    assert ".jpg" in cfg.image_extensions and ".mp4" in cfg.video_extensions
    # [UNKNOWN] values must not get silent defaults.
    assert cfg.event_gap_seconds is None
    assert cfg.detector == "mock" and cfg.classifier == "mock"


def test_config_rejects_unknown_timezone(tmp_path):
    init_project(tmp_path / "p", name="P")
    toml = tmp_path / "p" / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace("Asia/Kolkata", "Mars/Base"),
                    encoding="utf-8")
    with pytest.raises(ConfigError, match="timezone"):
        load_config(tmp_path / "p")


def test_find_project_root_walks_up(tmp_path):
    init_project(tmp_path / "p", name="P")
    nested = tmp_path / "p" / "exports" / "deep"
    nested.mkdir(parents=True)
    assert find_project_root(nested) == (tmp_path / "p").resolve()


def test_find_project_root_errors_outside_project(tmp_path):
    with pytest.raises(ProjectError, match="vanam init"):
        find_project_root(tmp_path)


@pytest.mark.parametrize("line, msg", [('device = "gpu"', "device"),
                                       ("max_crops_per_frame = 0", "max_crops_per_frame"),
                                       ("max_crops_per_frame = 1.5", "max_crops_per_frame"),
                                       ("max_crops_per_burst = 0", "max_crops_per_burst"),
                                       ("max_crops_per_burst = true", "max_crops_per_burst"),
                                       ("crop_burst_window_seconds = 0",
                                        "crop_burst_window_seconds")])
def test_config_rejects_bad_speed_options(tmp_path, line, msg):
    init_project(tmp_path / "p", name="p")
    toml = tmp_path / "p" / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "[model]\n", f"[model]\n{line}\n", 1), encoding="utf-8")
    with pytest.raises(ConfigError, match=msg):
        load_config(tmp_path / "p")


def test_speed_options_default_off(tmp_path):
    init_project(tmp_path / "p", name="p")
    cfg = load_config(tmp_path / "p")
    assert cfg.device == "cpu" and cfg.max_crops_per_frame is None


@pytest.mark.parametrize("lines, msg", [('rule = "fuse_v3"', "fusion.rule"),
                                        ('rule = "fuse_v2"\ntemperature = 0', "temperature"),
                                        ('rule = "fuse_v2"\ntemperature = true', "temperature"),
                                        ('rule = "fuse_v2"\nabstain_below = 0', "abstain_below"),
                                        ('rule = "fuse_v2"\nabstain_below = 1.5',
                                         "abstain_below"),
                                        ("temperature = 1.5", "need fusion.rule"),
                                        ("abstain_below = 0.6", "need fusion.rule")])
def test_config_rejects_bad_fusion_options(tmp_path, lines, msg):
    init_project(tmp_path / "p", name="p")
    toml = tmp_path / "p" / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "[fusion]\n", f"[fusion]\n{lines}\n", 1), encoding="utf-8")
    with pytest.raises(ConfigError, match=msg):
        load_config(tmp_path / "p")


def test_fusion_defaults_to_fuse_v1(tmp_path):
    init_project(tmp_path / "p", name="p")
    cfg = load_config(tmp_path / "p")
    assert cfg.fusion_rule == "fuse_v1"
    assert cfg.fusion_temperature is None and cfg.fusion_abstain_below is None


def test_fusion_v2_options_load(tmp_path):
    init_project(tmp_path / "p", name="p")
    toml = tmp_path / "p" / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "[fusion]\n", '[fusion]\nrule = "fuse_v2"\ntemperature = 1.6\nabstain_below = 0.7\n',
        1), encoding="utf-8")
    cfg = load_config(tmp_path / "p")
    assert (cfg.fusion_rule, cfg.fusion_temperature, cfg.fusion_abstain_below) == (
        "fuse_v2", 1.6, 0.7)


@pytest.mark.parametrize("line, msg", [("classify_batch = 0", "classify_batch"),
                                       ("classify_batch = 2000", "classify_batch"),
                                       ("classify_batch = true", "classify_batch"),
                                       ('classifier_fp16 = "yes"', "classifier_fp16")])
def test_config_rejects_bad_classifier_speed_options(tmp_path, line, msg):
    init_project(tmp_path / "p", name="p")
    toml = tmp_path / "p" / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "[model]\n", f"[model]\n{line}\n", 1), encoding="utf-8")
    with pytest.raises(ConfigError, match=msg):
        load_config(tmp_path / "p")


def test_classifier_speed_options_default_off_and_load(tmp_path):
    init_project(tmp_path / "p", name="p")
    cfg = load_config(tmp_path / "p")
    assert cfg.classify_batch is None and cfg.classifier_fp16 is False
    toml = tmp_path / "p" / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "[model]\n", "[model]\nclassify_batch = 16\nclassifier_fp16 = true\n", 1),
        encoding="utf-8")
    cfg = load_config(tmp_path / "p")
    assert cfg.classify_batch == 16 and cfg.classifier_fp16 is True
