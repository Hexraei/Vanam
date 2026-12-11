"""scripts/species_errors.py (D-060): one cause per wrong burst, read from the label text."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


@pytest.fixture(scope="module")
def se():
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("species_errors", SCRIPTS / "species_errors.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


LABELS = [
    "u1;mammalia;carnivora;canidae;canis;latrans;coyote",
    "u2;mammalia;carnivora;canidae;canis;lupus;gray wolf",
    "u3;mammalia;carnivora;canidae;;;dog family",
    "u4;mammalia;carnivora;felidae;lynx;rufus;bobcat",
    "u5;mammalia;carnivora;felidae;lynx;lynx;eurasian lynx",
    "u6;mammalia;carnivora;felidae;panthera;leo;lion",
    "f1856211-cfb7-4a5b-9158-c0f72fd09ee6;;;;;;blank",
    "1f689929-883d-4dae-958c-3d57ab5b6c16;;;;;;animal",
    "u7;mammalia;primates;hominidae;homo;sapiens;human",
]


def cause(se, label, truth, geofenced=False):
    return se.cause_of(label, truth, se.truth_lineages(truth, LABELS), geofenced)


def test_right_answer(se):
    assert cause(se, LABELS[0], "coyote") == "right"
    # bobcat is scored at genus: the Eurasian lynx still counts as right
    assert cause(se, LABELS[4], "bobcat") == "right"


def test_no_box_and_non_animal_labels(se):
    assert cause(se, None, "coyote") == "no animal box"
    for lab in (LABELS[6], LABELS[7], LABELS[8]):
        assert cause(se, lab, "coyote") == "blank / human / vehicle / 'animal' label"


def test_too_coarse_is_the_right_lineage_above_the_scored_rank(se):
    # coyote is scored at species; "dog family" is on its path but stops at family
    assert cause(se, LABELS[2], "coyote") == "right animal, too coarse a rank"


def test_near_miss_is_right_one_rank_up(se):
    # gray wolf: same genus canis as the coyote, wrong species
    assert cause(se, LABELS[1], "coyote") == "near miss (right at the next rank up)"


def test_geofence_only_counts_when_not_a_near_miss(se):
    assert cause(se, LABELS[5], "coyote", geofenced=True) == \
        "species not found in the USA (geofence)"
    assert cause(se, LABELS[5], "coyote") == "other wrong animal"
    # lion for a bobcat: felidae matches the rank above genus, so near miss wins
    assert cause(se, LABELS[5], "bobcat", geofenced=True) == \
        "near miss (right at the next rank up)"


def test_every_cause_is_in_the_report_order(se):
    seen = {cause(se, lab, "coyote") for lab in [None, *LABELS]}
    assert seen - {"right"} <= set(se.CAUSES)


def test_truth_lineages_finds_each_distinct_path(se):
    assert se.truth_lineages("bobcat", LABELS) == [["mammalia", "carnivora", "felidae", "lynx"]]
    assert se.truth_lineages("coyote", LABELS) == [
        ["mammalia", "carnivora", "canidae", "canis", "latrans"]]


def test_deepest_rank(se):
    assert se.deepest_rank(LABELS[0]) == 5
    assert se.deepest_rank(LABELS[2]) == 3
    assert se.deepest_rank(LABELS[6]) == 0


def test_paired_counts_fixed_and_broken(se):
    pytest.importorskip("numpy")
    d = se.paired([1, 0, 0, 1], [1, 1, 1, 0])
    assert (d["fixed"], d["broken"]) == (2, 1)
    assert d["diff"] == pytest.approx(0.25)
