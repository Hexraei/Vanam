"""Bundled reference data. species_names.csv: scientific/English names from the SpeciesNet
labels file (Apache-2.0, google/cameratrapai); the tamil column is empty until a verified
source and native review exist (D-044). Unmapped model labels are shown raw (spec 2.2)."""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

CSV = Path(__file__).parent / "species_names.csv"


@lru_cache(maxsize=1)
def species_names() -> list[dict[str, str]]:
    with CSV.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))
