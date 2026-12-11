"""Local species list for the stock SpeciesNet classifier (D-060, off by default).

A species list is a plain text file of SpeciesNet labels, one per line, copied from the
model folder's label file ("uuid;class;order;family;genus;species;common name"). A line can
name a species, or a coarser taxon such as a genus or an order: every SpeciesNet label at or
below that taxon counts toward it. Lines that start with # and empty lines are skipped.

With a list, the classifier answers only with the listed taxa: each label's score goes to
the deepest listed taxon that contains it, and the totals are scaled to add up to 1. Labels
that no listed taxon contains (other species, blank, "animal", human, vehicle) are dropped.
In the field the list is the reserve's own species checklist.

Measured on 300 Caltech bursts (US data, D-060): a 17-class list raised burst accuracy from
36.7% to 54.3% with SpeciesNet v4.0.3b on crops, and from 74.0% to 91.0% with v4.0.3a. A
list cannot name an animal that is not on it, so keep it complete for the site.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from pathlib import Path


class SpeciesListError(ValueError):
    pass


def taxon_path(label: str) -> tuple[str, ...]:
    """class..species fields of a SpeciesNet label, lower case, trailing empty fields cut."""
    parts = [p.strip().lower() for p in label.split(";")]
    if len(parts) != 7:
        raise SpeciesListError(f"not a SpeciesNet label (needs 7 fields split by ';'): {label!r}")
    path = parts[1:6]
    while path and not path[-1]:
        path.pop()
    return tuple(path)


def load_species_list(path: Path, known_labels: Iterable[str] | None = None) -> list[str]:
    """Read and check a species list file. Refuses lines that are not taxa of the model."""
    path = Path(path)
    if not path.is_file():
        raise SpeciesListError(f"species list not found at {path}")
    known = None if known_labels is None else {lab.strip() for lab in known_labels}
    out: list[str] = []
    seen: set[tuple[str, ...]] = set()
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        tp = taxon_path(line)
        if not tp:
            raise SpeciesListError(
                f"{path.name} line {n}: {line!r} is not an animal taxon (blank, animal, "
                "human and vehicle labels cannot be on a species list)")
        if known is not None and line not in known:
            raise SpeciesListError(
                f"{path.name} line {n}: {line!r} is not a label of this SpeciesNet model; "
                "copy lines exactly from the model folder's label file")
        if tp in seen:
            raise SpeciesListError(f"{path.name} line {n}: {line!r} is listed twice")
        seen.add(tp)
        out.append(line)
    if not out:
        raise SpeciesListError(f"species list {path} has no taxa")
    return out


def species_list_sha(lines: Sequence[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def restrict_to_list(classes: Sequence[str], scores: Sequence[float],
                     species_list: Sequence[str]) -> list[tuple[str, float]]:
    """Sum each label's score into the deepest listed taxon that contains it.

    Returns (listed label, share) for every listed taxon that got any score, highest first
    (ties keep list order), with shares adding up to 1. Empty when nothing matched.
    """
    taxa = [(taxon_path(lab), i, lab) for i, lab in enumerate(species_list)]
    taxa.sort(key=lambda t: -len(t[0]))          # deepest first
    mass = [0.0] * len(species_list)
    for label, score in zip(classes, scores, strict=True):
        try:
            tp = taxon_path(label)
        except SpeciesListError:
            continue
        for path, i, _ in taxa:
            if len(tp) >= len(path) and tp[:len(path)] == path:
                mass[i] += float(score)
                break
    total = sum(mass)
    if total <= 0:
        return []
    ranked = sorted((i for i in range(len(species_list)) if mass[i] > 0),
                    key=lambda i: (-mass[i], i))
    return [(species_list[i], mass[i] / total) for i in ranked]
