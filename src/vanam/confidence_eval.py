"""The 'Confidence routing' section of the eval report (D-210).

Reads the per-photo rows of results.csv: how many photos a score or margin limit would call
confident (coverage), and how those photos turned out. Rules are chosen on the tune split
only; the test split is reported for the chosen rule and never used to pick it.
"""

from __future__ import annotations

from collections.abc import Sequence

from vanam.confidence import (
    DEFAULT_CONFIDENT_MARGIN,
    DEFAULT_CONFIDENT_SCORE,
    confidence_band,
    is_species_level,
)

GRID = tuple(round(0.30 + 0.05 * i, 2) for i in range(14))      # 0.30 .. 0.95
MARGINS = (0.0, 0.2, 0.4, 0.6, 0.8)
_OUTCOMES = ("exact", "rolled_up", "wrong", "blank")
_SOURCES = ("camera_trap", "field_photo")


def _f(row: dict[str, str], key: str) -> float | None:
    try:
        return float(row[key])
    except (KeyError, ValueError):
        return None


def _pct(n: int, d: int) -> str:
    return "n/a" if d == 0 else f"{100.0 * n / d:.1f}%"


def animal_rows(rows: Sequence[dict[str, str]], split: str, source: str
                ) -> list[dict[str, str]]:
    """Animal-truth photos the classifier answered for (it has a top-1 score)."""
    return [r for r in rows if r["split"] == split and r["source_type"] == source
            and r["truth"] != "empty" and r["outcome"] in _OUTCOMES
            and _f(r, "top1_score") is not None]


def band_of(row: dict[str, str], min_score: float, min_margin: float) -> str:
    return confidence_band(row.get("top1_label"), _f(row, "top1_score"), _f(row, "top2_score"),
                           min_score=min_score, min_margin=min_margin)


def _stats(sel: Sequence[dict[str, str]], total: int) -> str:
    n = len(sel)
    cnt = {o: sum(r["outcome"] == o for r in sel) for o in _OUTCOMES}
    return (f"{n} | {_pct(n, total)} | {_pct(cnt['exact'], n)} | {_pct(cnt['rolled_up'], n)} | "
            f"{_pct(cnt['wrong'], n)} | {_pct(cnt['blank'], n)}")


_HEAD = ["| n | coverage | exact | rolled-up | wrong | blank |", "|---|---|---|---|---|---|"]


def tradeoff_table(rows: Sequence[dict[str, str]], *, species_only: bool) -> list[str]:
    lines = ["| top-1 score >= t " + _HEAD[0], "|---" + _HEAD[1]]
    for t in GRID:
        sel = [r for r in rows if (_f(r, "top1_score") or 0.0) >= t
               and (not species_only or is_species_level(r["top1_label"]))]
        lines.append(f"| {t:.2f} | {_stats(sel, len(rows))} |")
    return lines


def margin_table(rows: Sequence[dict[str, str]], min_score: float) -> list[str]:
    lines = [f"| species-level, score >= {min_score:.2f}, margin >= m " + _HEAD[0],
             "|---" + _HEAD[1]]
    for m in MARGINS:
        sel = [r for r in rows if is_species_level(r["top1_label"])
               and (_f(r, "top1_score") or 0.0) >= min_score
               and (_f(r, "top1_score") or 0.0) - (_f(r, "top2_score") or 0.0) >= m]
        lines.append(f"| {m:.1f} | {_stats(sel, len(rows))} |")
    return lines


def rule_table(rows: Sequence[dict[str, str]], min_score: float, min_margin: float) -> list[str]:
    lines = ["| split | source | photos answered " + _HEAD[0], "|---|---|---" + _HEAD[1]]
    for split in ("tune", "test"):
        for source in _SOURCES:
            base = animal_rows(rows, split, source)
            if not base:
                continue
            conf = [r for r in base if band_of(r, min_score, min_margin) == "confident"]
            lines.append(f"| {split} | {source} | {len(base)} | {_stats(conf, len(base))} |")
    return lines


def empty_alarm_lines(rows: Sequence[dict[str, str]], min_score: float, min_margin: float
                      ) -> list[str]:
    lines = ["| split | empty frames | false alarms (animal named) | of those, called confident |",
             "|---|---|---|---|"]
    for split in ("tune", "test"):
        emp = [r for r in rows if r["split"] == split and r["source_type"] == "camera_trap"
               and r["truth"] == "empty"]
        if not emp:
            continue
        fa = [r for r in emp if r["outcome"] == "false_alarm" and _f(r, "top1_score") is not None]
        conf = [r for r in fa if band_of(r, min_score, min_margin) == "confident"]
        lines.append(f"| {split} | {len(emp)} | {len(fa)} | {len(conf)} |")
    return lines


def routing_section(rows: Sequence[dict[str, str]],
                    min_score: float = DEFAULT_CONFIDENT_SCORE,
                    min_margin: float = DEFAULT_CONFIDENT_MARGIN) -> list[str]:
    out = ["", "## Confidence routing", "",
           "Which photos would show as a confident suggestion and which as needs a careful look. "
           "A band only orders and labels the queue; every event still goes to a person, nothing "
           "is accepted, hidden or deleted. Scores are model scores, not probabilities. "
           "Proxy set: camera-trap rows are from other countries and field photos are daytime "
           "iNaturalist photos, so none of this is validation for the owner's cameras and it is "
           "not an accuracy claim. The tables below use the tune split only; the rule was chosen "
           "there. Photos without an answer (no detection, error) and empty frames are left out "
           "of the tables.", ""]
    for source in _SOURCES:
        base = animal_rows(rows, "tune", source)
        if not base:
            continue
        sp = sum(is_species_level(r["top1_label"]) for r in base)
        out += [f"### Tune, {source.replace('_', ' ')}s (n={len(base)}; "
                f"{_pct(sp, len(base))} answered with a species-level label)", "",
                "Any label, score limit t:", ""] + tradeoff_table(base, species_only=False) + [
                "", "Species-level labels only (rolled-up labels never count as confident):", ""
                ] + tradeoff_table(base, species_only=True) + [
                "", "Margin (top-1 minus top-2) added:", ""] + margin_table(base, min_score) + [""]
    out += [f"### The rule: confident = species-level label, score >= {min_score:.2f}, margin "
            f">= {min_margin:.2f}", "",
            "Chosen on the camera-trap tune split: highest exact rate among the settings that "
            "still keep about 75% of photos. Test rows are reported once, not used to choose.",
            ""] + rule_table(rows, min_score, min_margin) + [
            "", "Empty camera-trap frames the detector fired on (false alarms):", ""
            ] + empty_alarm_lines(rows, min_score, min_margin) + [""]
    return out
