"""[model] empty_rule keys (D-220): defaults, off when absent, validation."""

from __future__ import annotations

import pytest

from vanam.config import ConfigError, load_config, render_default_config


def write(tmp_path, extra: str, classify_input: str = "frame"):
    text = render_default_config("T").replace(
        'classify_input = "frame"', f'classify_input = "{classify_input}"')
    text = text.replace('empty_rule = "off"\n', extra)
    (tmp_path / "vanam.toml").write_text(text, encoding="utf-8")
    return load_config(tmp_path)


def test_template_writes_the_rule_off_with_documented_defaults(tmp_path):
    (tmp_path / "vanam.toml").write_text(render_default_config("T"), encoding="utf-8")
    cfg = load_config(tmp_path)
    assert cfg.empty_rule == "off"
    assert (cfg.empty_alarm_conf, cfg.empty_blank_score, cfg.empty_blank_max_conf) == (
        0.4, 0.9, 0.7)


def test_a_config_without_the_key_means_off(tmp_path):
    cfg = write(tmp_path, "")
    assert cfg.empty_rule == "off"


def test_on_and_custom_values(tmp_path):
    cfg = write(tmp_path, 'empty_rule = "on"\nempty_alarm_conf = 0.3\nempty_blank_score = 0.95\n'
                          'empty_blank_max_conf = 0.6\n')
    assert (cfg.empty_rule, cfg.empty_alarm_conf, cfg.empty_blank_score,
            cfg.empty_blank_max_conf) == ("on", 0.3, 0.95, 0.6)


@pytest.mark.parametrize("extra", ['empty_rule = "yes"\n', 'empty_rule = true\n',
                                   'empty_alarm_conf = 1.5\n', 'empty_blank_score = "x"\n',
                                   'empty_blank_max_conf = -0.1\n', 'empty_alarm_conf = true\n'])
def test_bad_values_are_refused(tmp_path, extra):
    with pytest.raises(ConfigError):
        write(tmp_path, 'empty_rule = "off"\n' + extra)


def test_on_needs_whole_frame_classification(tmp_path):
    with pytest.raises(ConfigError, match="classify_input"):
        write(tmp_path, 'empty_rule = "on"\n', classify_input="crop")
