"""Local species suggestions (D-200): an optional layer over the stock classifier.

SpeciesNet's country filter (D-180) blocks species that are not listed for the country and
rolls the answer up to a family, order or class ("cervidae family", "cat family", "mammal").
This module reads a small hand-written list of the species plausible in a country
(data/local_species_<ISO3>.csv) and, when the answer is such a coarse taxon, lists the local
species it contains as SUGGESTIONS for a reviewer. It never changes the model's label or score
and never claims a suggestion is the answer.

Ordering (best first), using SpeciesNet's raw top-5 from before the country filter:
  raw    the species' own label is in the raw top-5 (score = that raw score)
  hint   a look-alike foreign label is in the raw top-5 (for example white-tailed deer for
         chital), only a hint (score = that raw score)
  taxon  a raw label above species level contains the species, for example a genus label
  listed no raw evidence; ordered by the list's own priority
Ties and "listed" entries are ordered by the file's priority column (encounter-rate rank).
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import resources

from vanam.models.api import Cls, Suggestion

MODES = ("off", "suggest")
KIND_ORDER = {"raw": 0, "hint": 1, "taxon": 2, "listed": 3}
_FIELDS = ("slug", "common_name", "scientific_name", "class", "order", "family", "genus",
           "priority", "label_keys", "hint_keys")


class LocalSpeciesError(Exception):
    """The mapping file is malformed."""


def label_key(label: str) -> str:
    """class;order;family;genus;species of a SpeciesNet label (7-field as emitted, or a
    5-field key)."""
    parts = label.strip().split(";")
    if len(parts) >= 7:
        parts = parts[1:6]
    return ";".join((parts + [""] * 5)[:5])


@dataclass(frozen=True)
class LocalSpecies:
    slug: str
    common: str
    scientific: str
    lineage: tuple[str, str, str, str]      # class, order, family, genus
    priority: float
    label_keys: frozenset[str]
    hint_keys: frozenset[str]


def _ranks(key: str) -> tuple[str, ...]:
    """The filled ranks of a label key, top-down; () if empty. Rank gaps make it invalid."""
    parts = key.split(";")
    filled = [p for p in parts if p]
    if any(parts[i] == "" and parts[i + 1] != "" for i in range(len(parts) - 1)):
        return ()
    return tuple(filled)


class LocalSpeciesTable:
    def __init__(self, species: Sequence[LocalSpecies]):
        self.species = tuple(species)

    def __len__(self) -> int:
        return len(self.species)

    def contained(self, label: str) -> list[LocalSpecies]:
        """Local species inside a label that stops above species level; [] for a species
        label, an empty/blank/animal label or an unknown taxon."""
        key = label_key(label).split(";")
        if key[4]:
            return []                                   # already a species
        ranks = _ranks(";".join(key))
        if not ranks:
            return []
        return [s for s in self.species if s.lineage[:len(ranks)] == ranks]

    def suggest(self, label: str, raw: Sequence[Cls], cap: int | None = None
                ) -> list[Suggestion]:
        """Suggestions for the model's answer `label`, ordered by the raw top-5 `raw` (the
        classifier's scores before the country filter). cap keeps the first cap."""
        found = self.contained(label)
        if not found:
            return []
        raw_keys = [(label_key(c.label), c.score) for c in raw]
        out: list[tuple[tuple[int, float, float], Suggestion]] = []
        for s in found:
            kind, score = "listed", 0.0
            for key, sc in raw_keys:
                k = _evidence(s, key)
                if k is not None and (KIND_ORDER[k], -sc) < (KIND_ORDER[kind], -score):
                    kind, score = k, sc
            out.append(((KIND_ORDER[kind], -score, s.priority),
                        Suggestion(slug=s.slug, name=s.common, scientific=s.scientific,
                                   kind=kind, score=score)))
        out.sort(key=lambda t: t[0])
        sugg = [x for _, x in out]
        return sugg if cap is None else sugg[:cap]


def _evidence(s: LocalSpecies, key: str) -> str | None:
    """How a raw top-5 label (as a 5-field key) bears on one local species."""
    if key in s.label_keys:
        return "raw"
    if key in s.hint_keys:
        return "hint"
    parts = key.split(";")
    if not parts[4]:
        ranks = _ranks(key)
        # a raw label above species (genus or family) that contains the species, and stops at
        # genus: a family-level raw label carries no species information
        if len(ranks) == 4 and s.lineage == ranks:
            return "taxon"
    return None


def parse_table(text: str) -> LocalSpeciesTable:
    rows = list(csv.DictReader(ln for ln in io.StringIO(text) if not ln.startswith("#")))
    if not rows or not set(_FIELDS) <= set(rows[0]):
        raise LocalSpeciesError(f"local species list needs columns {list(_FIELDS)}")
    out: list[LocalSpecies] = []
    seen: set[str] = set()
    for r in rows:
        if r["slug"] in seen:
            raise LocalSpeciesError(f"duplicate slug {r['slug']!r}")
        seen.add(r["slug"])
        try:
            pri = float(r["priority"])
        except ValueError as e:
            raise LocalSpeciesError(f"{r['slug']}: priority must be a number") from e
        lineage = (r["class"], r["order"], r["family"], r["genus"])
        if not all(lineage):
            raise LocalSpeciesError(f"{r['slug']}: class, order, family and genus are required")
        out.append(LocalSpecies(
            slug=r["slug"], common=r["common_name"], scientific=r["scientific_name"],
            lineage=lineage, priority=pri,
            label_keys=frozenset(k for k in r["label_keys"].split("|") if k),
            hint_keys=frozenset(k for k in r["hint_keys"].split("|") if k)))
    return LocalSpeciesTable(out)


def load_table(country: str) -> LocalSpeciesTable | None:
    """The packaged list for an ISO 3166-1 alpha-3 country, or None if there is none."""
    name = f"local_species_{country.upper()}.csv"
    try:
        text = resources.files("vanam.data").joinpath(name).read_text("utf-8")
    except (FileNotFoundError, OSError):
        return None
    return parse_table(text)
