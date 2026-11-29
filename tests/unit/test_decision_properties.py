"""Seeded randomized checks of the decision mapper (no extra dependency: random.Random).

Each run draws many random (kind, suggestions, labels, wrong ids, box) inputs and checks the
invariants CONTEXT 7A.3 relies on, whatever the input. A failure prints the seed and case.
"""
from __future__ import annotations

import random

import pytest

from vanam.review import ReviewError
from vanam.species import canonical_key
from vanam.web.api.decisions import KINDS, resolve_decision

POOL = ["axis axis", "Axis axis", "sus scrofa", "rusa unicolor", "panthera tigris",
        "elephas maximus", "bos gaurus", "  axis axis ",
        "a;b;c;mammalia;cetartiodactyla;cervidae;axis axis",
        "x;y;z;mammalia;cetartiodactyla;suidae;sus scrofa", "deer", "homo sapiens"]


def random_case(rng: random.Random):
    n = rng.randint(0, 4)
    suggestions = [(100 + i, rng.choice(POOL)) for i in range(n)]
    ids = [sid for sid, _ in suggestions]
    wrong = rng.sample(ids, rng.randint(0, len(ids)))
    if rng.random() < 0.1:
        wrong.append(999)  # not this event's suggestion
    labels = [rng.choice(POOL) for _ in range(rng.randint(0, 3))]
    box = rng.choice([None, None, 7])
    return rng.choice(KINDS), suggestions, labels, wrong, box


@pytest.mark.parametrize("seed", range(20))
def test_decision_invariants(seed):
    rng = random.Random(seed)
    for _ in range(300):
        kind, sugg, labels, wrong, box = case = random_case(rng)
        try:
            action, out, rejected = resolve_decision(kind, sugg, labels, wrong, box)
        except ReviewError:
            known = {s for s, _ in sugg}
            # Refusals only ever happen for these reasons.
            assert kind in ("confirm", "cant_tell"), case
            assert (any(w not in known for w in wrong)
                    or (kind == "cant_tell" and not wrong)
                    or (kind == "confirm" and not labels)
                    or (kind == "confirm" and {canonical_key(lab) for s, lab in sugg
                                               if s in wrong}
                        & {canonical_key(lab) for lab in labels})), (seed, case)
            continue
        if kind == "skip":
            assert (action, out, rejected) == ("skip", [], []), case
            continue
        if kind == "empty":
            assert (action, out, rejected) == ("mark_empty", [], []), case
            continue
        # Only actively marked suggestions are ever rejected, all of them, nothing else.
        assert rejected == wrong, (seed, case)
        if kind == "cant_tell":
            assert action == "reject" and out == [] and rejected, (seed, case)
            continue
        keys = [canonical_key(lab) for lab in out]
        assert out and len(keys) == len(set(keys)), (seed, case)  # no duplicate species
        assert set(keys) == {canonical_key(lab) for lab in labels}, (seed, case)
        wrong_keys = {canonical_key(lab) for s, lab in sugg if s in wrong}
        assert not (set(keys) & wrong_keys), (seed, case)
        suggested = {canonical_key(lab) for _, lab in sugg}
        expect_accept = set(keys) <= suggested and not wrong and box is None
        assert action == ("accept" if expect_accept else "correct"), (seed, case)


def test_unknown_kind_always_refused():
    rng = random.Random(0)
    for _ in range(50):
        kind = "".join(rng.choice("abcxyz_") for _ in range(rng.randint(1, 8)))
        if kind in KINDS:
            continue
        with pytest.raises(ReviewError):
            resolve_decision(kind, [], ["deer"], [], None)
