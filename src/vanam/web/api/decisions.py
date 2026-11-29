"""Map a reviewer's decision on the review screen to a review action (CONTEXT 7A.3).

Nothing is pre-ticked; only suggestions the reviewer actively marks Wrong are recorded as
rejections. Confirming exactly suggested labels is an accept; adding, replacing or tying a
label to a box is a correct. "Can't tell" after marking a suggestion Wrong is a reject with no
label (it goes to the relabel queue).
"""

from __future__ import annotations

from typing import Literal

from vanam.review import ReviewError
from vanam.species import canonical_key

Kind = Literal["confirm", "cant_tell", "empty", "skip"]
KINDS = ("confirm", "cant_tell", "empty", "skip")


def resolve_decision(kind: str, suggestions: list[tuple[int, str]], labels: list[str],
                     wrong_ids: list[int], detection_id: int | None,
                     ) -> tuple[str, list[str], list[int]]:
    """Return (action, labels, rejected_suggestion_ids) for record_review."""
    if kind not in KINDS:
        raise ReviewError(f"unknown decision {kind!r}")
    if kind == "skip":
        return "skip", [], []
    if kind == "empty":
        return "mark_empty", [], []
    known = {sid for sid, _ in suggestions}
    if any(w not in known for w in wrong_ids):
        raise ReviewError("a rejected suggestion does not belong to this event")
    if kind == "cant_tell":
        if not wrong_ids:
            raise ReviewError("mark a suggestion wrong before choosing can't tell")
        return "reject", [], list(wrong_ids)
    if not labels:
        raise ReviewError("pick at least one species")
    unique: dict[str, str] = {}
    for label in labels:
        unique.setdefault(canonical_key(label), label)
    labels = list(unique.values())
    rejected = {canonical_key(label) for sid, label in suggestions if sid in wrong_ids}
    if rejected & set(unique):
        raise ReviewError("a species you marked wrong cannot also be saved as the answer")
    suggested = {canonical_key(label) for _, label in suggestions}
    only_suggested = all(canonical_key(label) in suggested for label in labels)
    action = ("accept" if only_suggested and not wrong_ids and detection_id is None
              else "correct")
    return action, list(labels), list(wrong_ids)
