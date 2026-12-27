"""The empty-frame rule: when does a photo count as "an animal is in it" (D-190).

The stock detector fires on forest clutter (leaves, stems, shadows), mostly with small boxes and
middling scores, and a bare score threshold cannot separate those from real animals without
losing real animals (docs/MODEL_EVAL.md, "Empty frames after the fix"). The whole-frame
classifier is a second, independent opinion: it says "blank" with high score on most of those
frames. The rule keeps the detector's box unless BOTH hold: the classifier's top-1 for the frame
is blank at or above `blank_score`, and the best animal box is below `blank_max_conf`.

This module is pure (no models). `vanam eval` applies it to its stored per-photo facts, and
`vanam analyze` applies the same `EmptyRule.says_empty` to each photo when `[model] empty_rule =
"on"` (D-220, src/vanam/empty_frames.py).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

BLANK_LABEL_SUFFIX = ";blank"


def _is_blank(label: str) -> bool:
    return label.endswith(BLANK_LABEL_SUFFIX)


@dataclass(frozen=True)
class EmptyRule:
    alarm_conf: float = 0.5                   # an animal box at or above this counts
    blank_score: float | None = None          # frame-level blank score that clears a weak box
    blank_max_conf: float = 0.7               # ... when the best animal box is below this

    def __post_init__(self) -> None:
        for name in ("alarm_conf", "blank_score", "blank_max_conf"):
            v = getattr(self, name)
            if v is not None and not 0.0 <= v <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")

    def animal_present(self, max_animal: float, top1_label: str, top1_score: float) -> bool:
        if max_animal < self.alarm_conf:
            return False
        if (self.blank_score is not None and _is_blank(top1_label)
                and top1_score >= self.blank_score and max_animal < self.blank_max_conf):
            return False
        return True

    def says_empty(self, max_animal: float, top1_label: str, top1_score: float, *,
                   protected: bool = False) -> bool:
        """True when the photo is "model says empty". A photo showing a person or vehicle
        (`protected`) is never empty by this rule: it only concerns animal boxes."""
        return not protected and not self.animal_present(max_animal, top1_label, top1_score)

    def as_meta(self) -> dict[str, float | None]:
        return {"alarm_conf": self.alarm_conf, "blank_score": self.blank_score,
                "blank_max_conf": self.blank_max_conf}


def rule_from_meta(meta: dict | None) -> EmptyRule | None:
    if not meta:
        return None
    return EmptyRule(alarm_conf=float(meta["alarm_conf"]),
                     blank_score=None if meta.get("blank_score") is None
                     else float(meta["blank_score"]),
                     blank_max_conf=float(meta.get("blank_max_conf", 0.7)))


def empty_rule_table(rows: Sequence[dict[str, str]], rule: EmptyRule, *, before_conf: float = 0.5,
                     ) -> dict[tuple[str, str], dict[str, int]]:
    """(split, source_type) -> counts before (a plain box >= before_conf) and after the rule."""
    plain = EmptyRule(alarm_conf=before_conf)
    out: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in rows:
        if r.get("error"):
            continue
        key = (r["split"], r["source_type"])
        m = float(r["max_animal_conf"] or 0)
        label, score = r["top1_label"], float(r["top1_score"] or 0)
        before = plain.animal_present(m, label, score)
        after = rule.animal_present(m, label, score)
        o = out[key]
        if r["truth"] == "empty":
            o["empty_n"] += 1
            o["empty_alarm_before"] += before
            o["empty_alarm_after"] += after
            o["person_on_empty"] += float(r["max_person_conf"] or 0) >= before_conf
        else:
            o["animal_n"] += 1
            o["animal_found_before"] += before
            o["animal_found_after"] += after
    return {k: dict(v) for k, v in out.items()}
