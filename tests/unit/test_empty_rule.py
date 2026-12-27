"""The empty-frame rule (D-190): an animal box counts unless the frame is confidently blank."""

from __future__ import annotations

import pytest

from vanam.empty_rule import BLANK_LABEL_SUFFIX, EmptyRule, empty_rule_table, rule_from_meta

BLANK = "b1352c0b-9158-c0f72fd09ee6;;;;;;blank"
DEER = "uuid;mammalia;cetartiodactyla;cervidae;odocoileus;virginianus;white-tailed deer"


def test_default_rule_is_the_plain_threshold() -> None:
    r = EmptyRule(alarm_conf=0.5)
    assert not r.animal_present(0.49, BLANK, 0.99)
    assert r.animal_present(0.5, BLANK, 0.99)          # no blank rule configured
    assert r.animal_present(0.5, DEER, 0.9)


def test_alarm_conf_is_inclusive_and_blank_rule_only_removes() -> None:
    r = EmptyRule(alarm_conf=0.4, blank_score=0.9, blank_max_conf=0.7)
    assert r.animal_present(0.4, DEER, 0.99)
    assert not r.animal_present(0.39, DEER, 0.99)
    # weak box + confident blank: empty
    assert not r.animal_present(0.69, BLANK, 0.9)
    # strong box keeps the photo even if the classifier says blank
    assert r.animal_present(0.7, BLANK, 0.99)
    # blank not confident enough
    assert r.animal_present(0.6, BLANK, 0.89)
    # a named species is never overruled
    assert r.animal_present(0.6, DEER, 0.99)
    # no classification at all: the box stands
    assert r.animal_present(0.6, "", 0.0)


def test_blank_label_match_is_exact_suffix() -> None:
    assert BLANK.endswith(BLANK_LABEL_SUFFIX)
    r = EmptyRule(alarm_conf=0.4, blank_score=0.5, blank_max_conf=0.9)
    assert r.animal_present(0.6, "x;;;;;;blanket", 0.99)


def test_rule_validation_and_meta_round_trip() -> None:
    with pytest.raises(ValueError):
        EmptyRule(alarm_conf=1.5)
    with pytest.raises(ValueError):
        EmptyRule(alarm_conf=0.5, blank_score=2.0)
    r = EmptyRule(alarm_conf=0.4, blank_score=0.9, blank_max_conf=0.7)
    assert rule_from_meta(r.as_meta()) == r
    assert rule_from_meta(None) is None
    assert rule_from_meta({}) is None


def row(truth: str, st: str, split: str, animal: float, person: float = 0.0,
        top1: str = "", score: float = 0.0) -> dict[str, str]:
    return {"truth": truth, "source_type": st, "split": split, "source": "s", "country": "XX",
            "licence": "CC0", "seconds": "", "error": "", "max_vehicle_conf": "0",
            "max_animal_conf": str(animal), "max_person_conf": str(person),
            "top1_label": top1, "top1_score": str(score), "outcome": "x"}


def test_table_counts_before_and_after() -> None:
    rows = [
        row("empty", "camera_trap", "tune", 0.45, top1=BLANK, score=0.99),   # was ok, still ok
        row("empty", "camera_trap", "tune", 0.6, top1=BLANK, score=0.95),    # cleared by rule
        row("empty", "camera_trap", "tune", 0.9, top1=BLANK, score=0.95),    # stays false alarm
        row("empty", "camera_trap", "tune", 0.1, person=0.6),                # person on empty
        row("deer", "camera_trap", "tune", 0.45, top1=DEER, score=0.9),      # newly found
        row("deer", "camera_trap", "tune", 0.6, top1=BLANK, score=0.95),     # lost by rule
        row("deer", "field_photo", "tune", 0.2, top1=DEER, score=0.9),       # missed both
    ]
    rule = EmptyRule(alarm_conf=0.4, blank_score=0.9, blank_max_conf=0.7)
    t = empty_rule_table(rows, rule, before_conf=0.5)
    ct = t[("tune", "camera_trap")]
    assert ct["empty_n"] == 4
    assert ct["empty_alarm_before"] == 2 and ct["empty_alarm_after"] == 1
    assert ct["animal_n"] == 2
    assert ct["animal_found_before"] == 1 and ct["animal_found_after"] == 1
    assert ct["person_on_empty"] == 1
    fp = t[("tune", "field_photo")]
    assert fp["animal_n"] == 1 and fp["animal_found_before"] == 0 and fp["animal_found_after"] == 0


def test_report_gets_a_rule_section_only_when_the_run_used_one() -> None:
    from vanam.evaluate import build_report, load_species_map
    rows = [row("empty", "camera_trap", "tune", 0.6, top1=BLANK, score=0.95)]
    base = build_report(rows, {"variant": "fixed"}, load_species_map())
    assert "Empty-frame rule" not in base
    meta = {"variant": "fixed", "empty_rule": EmptyRule(0.4, 0.9, 0.7).as_meta()}
    text = build_report(rows, meta, load_species_map())
    assert "## Empty-frame rule" in text and "| tune | camera_trap | 1 |" in text


RULE = EmptyRule(alarm_conf=0.4, blank_score=0.9, blank_max_conf=0.7)


def test_says_empty_boundaries_are_the_documented_ones() -> None:
    # alarm_conf 0.4: a box at 0.4 counts, below it the photo is empty
    assert not RULE.says_empty(0.4, DEER, 0.99)
    assert RULE.says_empty(0.399, DEER, 0.99)
    # blank_score 0.9: at 0.9 a weak box is cleared, at 0.899 it is not
    assert RULE.says_empty(0.6, BLANK, 0.9)
    assert not RULE.says_empty(0.6, BLANK, 0.8999)
    # blank_max_conf 0.7: strictly below clears; at 0.7 the box stands
    assert RULE.says_empty(0.6999, BLANK, 0.99)
    assert not RULE.says_empty(0.7, BLANK, 0.99)


def test_a_photo_with_a_person_or_vehicle_is_never_empty_by_the_rule() -> None:
    assert RULE.says_empty(0.5, BLANK, 0.99)
    assert not RULE.says_empty(0.5, BLANK, 0.99, protected=True)
    assert not RULE.says_empty(0.0, "", 0.0, protected=True)   # not even with no animal box
