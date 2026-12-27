"""The confidence band rule: species-level label, score and margin both clear their limits."""

import pytest

from vanam.confidence import (
    DEFAULT_CONFIDENT_MARGIN,
    DEFAULT_CONFIDENT_SCORE,
    confidence_band,
    is_species_level,
)

SPECIES = "uuid;mammalia;artiodactyla;cervidae;axis;axis;chital"
FAMILY = "uuid;mammalia;artiodactyla;cervidae;;;cervidae family"
BLANK = "f1856211-cfb7-4a5b-9158-c0f72fd09ee6;;;;;;blank"


def band(label=SPECIES, score=0.9, second=0.05, **kw):
    return confidence_band(label, score, second, **kw)


def test_defaults_are_the_tune_choice():
    assert (DEFAULT_CONFIDENT_SCORE, DEFAULT_CONFIDENT_MARGIN) == (0.60, 0.60)


def test_species_label_clearing_both_limits_is_confident():
    assert band() == "confident"


def test_score_below_limit_is_careful():
    assert band(score=0.59, second=0.0) == "careful"


def test_margin_below_limit_is_careful():
    assert band(score=0.9, second=0.5) == "careful"


def test_limits_are_inclusive():
    assert band(score=0.9, second=0.3, min_score=0.9, min_margin=0.6) == "confident"


@pytest.mark.parametrize("label", [FAMILY, "uuid;mammalia;;;;;mammalia class",
                                   "uuid;mammalia;artiodactyla;cervidae;axis;;axis species"])
def test_rolled_up_labels_are_never_confident(label):
    assert band(label=label, score=1.0, second=0.0) == "careful"


def test_blank_and_empty_labels_are_careful():
    assert band(label=BLANK, score=1.0, second=0.0) == "careful"
    assert band(label="", score=1.0, second=0.0) == "careful"
    assert band(label=None) == "careful"


def test_missing_score_is_careful():
    assert confidence_band(SPECIES, None, 0.0) == "careful"


def test_missing_runner_up_counts_as_zero():
    assert confidence_band(SPECIES, 0.7, None) == "confident"


def test_tie_has_no_margin():
    assert band(score=0.5, second=0.5) == "careful"
    assert band(score=0.9, second=0.9) == "careful"


def test_nan_and_out_of_range_scores_are_careful():
    assert confidence_band(SPECIES, float("nan"), 0.0) == "careful"
    assert confidence_band(SPECIES, 1.2, 0.0) == "careful"
    assert confidence_band(SPECIES, 0.9, float("nan")) == "careful"


def test_five_field_key_is_accepted():
    assert is_species_level("mammalia;artiodactyla;cervidae;axis;axis")
    assert not is_species_level("mammalia;artiodactyla;cervidae;;")
