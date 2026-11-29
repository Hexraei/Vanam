"""Mapping a reviewer's decision to a review action (spec 'Review screen', CONTEXT 7A.3)."""
from __future__ import annotations

import pytest

from vanam.review import ReviewError
from vanam.web.api.decisions import resolve_decision

SUGG = [(11, "axis axis"), (12, "sus scrofa")]
AXIS_SPECIESNET = "5c7ce479-x;mammalia;cetartiodactyla;cervidae;axis;axis;chital"


def test_confirm_suggestions_only_is_accept():
    assert resolve_decision("confirm", SUGG, ["axis axis"], [], None) == (
        "accept", ["axis axis"], [])


def test_confirm_matches_suggestions_by_canonical_key():
    sugg = [(11, AXIS_SPECIESNET)]
    assert resolve_decision("confirm", sugg, [AXIS_SPECIESNET], [], None)[0] == "accept"


def test_confirm_with_added_label_is_correct():
    assert resolve_decision("confirm", SUGG, ["axis axis", "bos gaurus"], [], None) == (
        "correct", ["axis axis", "bos gaurus"], [])


def test_confirm_with_wrong_and_replacement_is_correct_with_rejection():
    assert resolve_decision("confirm", SUGG, ["bos gaurus"], [12], None) == (
        "correct", ["bos gaurus"], [12])


def test_cant_tell_is_reject_without_labels():
    assert resolve_decision("cant_tell", SUGG, ["ignored"], [11], None) == ("reject", [], [11])


def test_cant_tell_needs_a_wrong_suggestion():
    with pytest.raises(ReviewError, match="wrong"):
        resolve_decision("cant_tell", SUGG, [], [], None)


def test_confirm_with_nothing_raises():
    with pytest.raises(ReviewError, match="pick at least one species"):
        resolve_decision("confirm", SUGG, [], [], None)


def test_box_link_forces_correct():
    assert resolve_decision("confirm", SUGG, ["axis axis"], [], 99) == (
        "correct", ["axis axis"], [])


def test_empty_and_skip_carry_no_labels():
    assert resolve_decision("empty", SUGG, ["axis axis"], [], None) == ("mark_empty", [], [])
    assert resolve_decision("skip", SUGG, ["axis axis"], [11], None) == ("skip", [], [])


def test_wrong_id_must_be_a_suggestion_of_this_event():
    with pytest.raises(ReviewError, match="suggestion"):
        resolve_decision("confirm", SUGG, ["bos gaurus"], [99], None)


def test_unknown_kind_refused():
    with pytest.raises(ReviewError):
        resolve_decision("accept_all", SUGG, ["axis axis"], [], None)


def test_label_matching_a_rejected_suggestion_is_refused():
    sugg = [(11, AXIS_SPECIESNET)]
    with pytest.raises(ReviewError, match="marked wrong"):
        resolve_decision("confirm", sugg, ["axis axis"], [11], None)


def test_labels_are_deduplicated_by_canonical_key():
    sugg = [(11, AXIS_SPECIESNET)]
    assert resolve_decision("confirm", sugg, [AXIS_SPECIESNET, "axis axis"], [], None) == (
        "accept", [AXIS_SPECIESNET], [])
