"""Confidence band for an event's top suggestion: 'confident' or 'careful'.

A band only changes how a suggestion is presented and how the queue can be sorted. Every event
is still decided by a person; nothing is accepted, hidden or deleted because of a band.

The rule: the top label is species level (a family, genus, order, class or blank label never
is), its classifier score is at least min_score, and its lead over the runner-up is at least
min_margin. Scores are model scores, not probabilities. The defaults were chosen on the
camera-trap tune split of the public proxy set (docs/MODEL_EVAL.md, D-210); they are not
validated for any other cameras.
"""

from __future__ import annotations

import math
from typing import Literal

Band = Literal["confident", "careful"]

DEFAULT_CONFIDENT_SCORE = 0.60
DEFAULT_CONFIDENT_MARGIN = 0.60


def is_species_level(label: str | None) -> bool:
    """True when a SpeciesNet label (7 fields, or the 5-field class;order;family;genus;species
    key) names a species. Blank, vehicle, class, order, family and genus labels are not."""
    if not label:
        return False
    parts = label.strip().split(";")
    if len(parts) >= 7:
        parts = parts[1:6]
    parts = (parts + [""] * 5)[:5]
    return all(parts)


def _valid(x: float | None) -> bool:
    return x is not None and math.isfinite(x) and 0.0 <= x <= 1.0


def confidence_band(label: str | None, score: float | None, runner_up: float | None = None, *,
                    min_score: float = DEFAULT_CONFIDENT_SCORE,
                    min_margin: float = DEFAULT_CONFIDENT_MARGIN) -> Band:
    """'confident' only when the label is species level and both the score and the margin
    (score minus the runner-up's score; a missing runner-up counts as 0) reach their limits.
    Anything missing, malformed or tied is 'careful'."""
    if not is_species_level(label) or not _valid(score):
        return "careful"
    if runner_up is not None and not _valid(runner_up):
        return "careful"
    assert score is not None
    margin = score - (runner_up or 0.0)
    return "confident" if score >= min_score and margin >= min_margin else "careful"
