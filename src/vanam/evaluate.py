"""`vanam eval`: run the real detector and classifier over a labelled set and score it.

The labelled set is eval/MANIFEST.csv (see eval/README.md). Each photo goes through the same
adapters and the same classify step as `vanam analyze` (analyze.classify_boxes), with the
configured country. Two variants:

- baseline: every animal box is cropped and classified, and no country filter is applied
  (what the app did before D-180);
- fixed: the whole frame is classified and SpeciesNet's country filter is applied (the default).

Scoring is per photo. Animal truth: exact (top-1 is the true species), rolled_up (top-1 is a
genus, family, order or class label that contains the true species), wrong, blank (the model
said blank), no_detection (no animal box at or above the classify floor), error. Empty truth:
correct_empty or false_alarm (an animal box at or above ALARM_CONF); person and vehicle boxes are
counted separately. The results file is appended as it goes, so an interrupted run continues.

This measures a public proxy set, not accuracy for any particular camera or site.
"""

from __future__ import annotations

import csv
import io
import json
import platform
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from vanam.analyze import classify_boxes
from vanam.confidence_eval import routing_section
from vanam.empty_rule import EmptyRule, empty_rule_table, rule_from_meta
from vanam.models.api import Classifier, ClassifyResult, ClassInput, Detector, DetectResult

ALARM_CONF = 0.5
VARIANTS = ("baseline", "fixed")
SPLITS = ("tune", "test", "all")
OUTCOMES = ("exact", "rolled_up", "wrong", "blank", "no_detection", "error")
EMPTY_OUTCOMES = ("correct_empty", "false_alarm")
RESULT_FIELDS = [
    "file", "truth", "split", "source_type", "source", "licence", "country",
    "top1_label", "top1_score", "top2_label", "top2_score", "top3_label", "top3_score",
    "outcome", "n_animal_boxes", "max_animal_conf", "max_person_conf", "max_vehicle_conf",
    "seconds", "error"]
CAL_BINS = ((0.0, 0.5), (0.5, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 0.95), (0.95, 1.0001))
CHUNK = 16


class EvalError(Exception):
    """Bad input: the caller fixes the command line or the files (exit 2)."""


# ---- label map and scoring -------------------------------------------------------------------

@dataclass(frozen=True)
class Species:
    slug: str
    common: str
    scientific: str
    cls: str
    order: str
    family: str
    genus: str
    exact: frozenset[str]           # label keys (class;order;family;genus;species) counted exact
    in_model: bool

    @property
    def lineage(self) -> tuple[str, str, str, str]:
        return (self.cls, self.order, self.family, self.genus)


def label_key(label: str) -> str:
    """A SpeciesNet label without its uuid and common name: class;order;family;genus;species.
    Accepts the 7-field label as emitted, or an already-stripped 5-field key."""
    parts = label.strip().split(";")
    if len(parts) >= 7:
        parts = parts[1:6]
    return ";".join((parts + [""] * 5)[:5])


def label_common(label: str) -> str:
    parts = label.strip().split(";")
    return parts[6] if len(parts) >= 7 else (label_key(label).split(";")[-1] or label)


def load_species_map(text: str | None = None) -> dict[str, Species]:
    if text is None:
        text = resources.files("vanam.data").joinpath("species_eval_map.csv").read_text("utf-8")
    out: dict[str, Species] = {}
    for r in csv.DictReader(io.StringIO(text)):
        exact = frozenset(k for k in r["exact_labels"].split("|") if k)
        out[r["slug"]] = Species(
            slug=r["slug"], common=r["common_name"], scientific=r["scientific_name"],
            cls=r["class"], order=r["order"], family=r["family"], genus=r["genus"],
            exact=exact, in_model=r["in_speciesnet"] == "yes")
    return out


def score_label(truth: Species, top1: str) -> str:
    """exact | rolled_up | wrong | blank for one animal photo's top-1 label."""
    key = label_key(top1)
    if key in truth.exact:
        return "exact"
    parts = key.split(";")
    ranks = [p for p in parts if p]
    common = label_common(top1).lower()
    if not ranks:
        return "blank" if common == "blank" else "wrong"       # vehicle, or an unknown label
    # a label that stops above species and whose ranks are a prefix of the true lineage
    if not parts[4] and tuple(parts[:len(ranks)]) == truth.lineage[:len(ranks)] \
            and all(parts[i] for i in range(len(ranks))):
        return "rolled_up"
    return "wrong"


@dataclass(frozen=True)
class PhotoFacts:
    """What the models said about one photo (detector and classifier already applied)."""
    n_animal_boxes: int             # animal boxes at or above the classify floor
    max_animal: float
    max_person: float
    max_vehicle: float
    top: Sequence[tuple[str, float]]    # the photo's top-3 (label, score); empty if none
    error: str | None = None


def score_photo(truth: str, species: dict[str, Species], facts: PhotoFacts) -> str:
    if facts.error:
        return "error"
    if truth == "empty":
        return "false_alarm" if facts.max_animal >= ALARM_CONF else "correct_empty"
    if truth not in species:
        raise EvalError(f"species slug {truth!r} has no entry in species_eval_map.csv")
    if facts.n_animal_boxes == 0:
        return "no_detection"
    if not facts.top:
        return "error"
    return score_label(species[truth], facts.top[0][0])


# ---- running the models ----------------------------------------------------------------------

def photo_facts(det: DetectResult, results: Sequence[ClassifyResult], floor: float) -> PhotoFacts:
    """Fold one photo's detections and box classifications into per-photo facts. The photo's
    top-3 comes from its most confident animal box (in whole-frame mode every box shares one
    result)."""
    if det.error:
        return PhotoFacts(0, 0.0, 0.0, 0.0, (), det.error)

    def best(cat: str) -> float:
        return max((d.conf for d in det.detections if d.category == cat), default=0.0)

    boxes = [d for d in det.detections if d.category == "animal" and d.conf >= floor]
    errors = [r.error for r in results if r.error]
    top: list[tuple[str, float]] = []
    if results and not errors:
        first = results[0]               # boxes are ordered by detector confidence, best first
        top = [(c.label, c.score) for c in list(first.top_k)[:3]]
    return PhotoFacts(len(boxes), best("animal"), best("person"), best("vehicle"), top,
                      "; ".join(errors) if errors else None)


def evaluate_chunk(det: Detector, cls: Classifier, paths: Sequence[str], *, variant: str,
                   country: str, floor: float, admin1: str | None = None) -> list[PhotoFacts]:
    """Detect, then classify, one chunk of photos the way analyze does."""
    if variant not in VARIANTS:
        raise EvalError(f"unknown variant {variant!r}; use baseline or fixed")
    detected = det.detect(list(paths))
    if len(detected) != len(paths):
        raise RuntimeError("detector returned a different number of results")
    work: list[tuple[int, int, ClassInput]] = []
    for i, d in enumerate(detected):
        if d.error:
            continue
        boxes = sorted((b for b in d.detections if b.category == "animal" and b.conf >= floor),
                       key=lambda b: -b.conf)
        for j, b in enumerate(boxes):
            work.append((i, j, ClassInput(str(paths[i]), (b.x, b.y, b.w, b.h))))
    rows = classify_boxes(cls, work, classify_input="frame" if variant == "fixed" else "crop",
                          country=country if variant == "fixed" else "", admin1=admin1)
    by_photo: dict[int, list[ClassifyResult]] = defaultdict(list)
    for i, _, r in rows:
        by_photo[i].append(r)
    return [photo_facts(d, by_photo.get(i, []), floor) for i, d in enumerate(detected)]


# ---- manifest and results files --------------------------------------------------------------

def read_manifest(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise EvalError(f"labels file not found: {path}")
    with open(path, encoding="utf-8", newline="") as f:
        lines = [ln for ln in f if not ln.startswith("#")]
    rows = list(csv.DictReader(lines))
    need = {"file", "species_slug", "split", "source_type"}
    if not rows or not need <= set(rows[0]):
        raise EvalError(f"{path} is not a Vanam evaluation manifest (needs {sorted(need)})")
    return rows


def select_rows(rows: Sequence[dict[str, str]], *, split: str,
                limit_per_species: int | None) -> list[dict[str, str]]:
    if split not in SPLITS:
        raise EvalError(f"unknown split {split!r}; use tune, test or all")
    picked = [r for r in rows if split == "all" or r["split"] == split]
    if limit_per_species is None:
        return picked
    if limit_per_species < 1:
        raise EvalError("--limit-per-species must be at least 1")
    seen: Counter[str] = Counter()
    out = []
    for r in picked:
        if seen[r["species_slug"]] < limit_per_species:
            seen[r["species_slug"]] += 1
            out.append(r)
    return out


EXCLUSION_REASONS = ("not_the_animal", "dead_animal", "tiny_or_partial", "mislabelled",
                     "duplicate_or_leak", "person_visible", "not_empty", "other")


def read_exclusions(path: Path) -> dict[str, str]:
    """eval/EXCLUDED.csv -> {file: reason}. Never applied unless the caller asks for it."""
    if not path.is_file():
        raise EvalError(f"exclusion file not found: {path}")
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(ln for ln in f if not ln.startswith("#")))
    if not rows or not {"file", "reason"} <= set(rows[0]):
        raise EvalError(f"{path} is not an exclusion list (needs file and reason columns)")
    bad = sorted({r["reason"] for r in rows} - set(EXCLUSION_REASONS))
    if bad:
        raise EvalError(f"{path}: unknown reason code(s) {bad}; use {list(EXCLUSION_REASONS)}")
    return {r["file"]: r["reason"] for r in rows}


def apply_exclusions(rows: Sequence[dict[str, str]], excluded: dict[str, str]
                     ) -> tuple[list[dict[str, str]], Counter[str]]:
    """Drop rows whose file is listed; return the kept rows and a count of removed rows by
    reason. Rows are matched by their 'file' column; the inputs are not modified."""
    kept: list[dict[str, str]] = []
    removed: Counter[str] = Counter()
    for r in rows:
        reason = excluded.get(r["file"])
        if reason is None:
            kept.append(r)
        else:
            removed[reason] += 1
    return kept, removed


def read_results(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _result_row(r: dict[str, str], facts: PhotoFacts, outcome: str, seconds: float) -> dict:
    top = list(facts.top) + [("", 0.0)] * 3
    return {
        "file": r["file"], "truth": r["species_slug"], "split": r["split"],
        "source_type": r["source_type"], "source": r.get("source", ""),
        "licence": r.get("licence", ""), "country": r.get("country", ""),
        "top1_label": top[0][0], "top1_score": f"{top[0][1]:.4f}" if top[0][0] else "",
        "top2_label": top[1][0], "top2_score": f"{top[1][1]:.4f}" if top[1][0] else "",
        "top3_label": top[2][0], "top3_score": f"{top[2][1]:.4f}" if top[2][0] else "",
        "outcome": outcome, "n_animal_boxes": facts.n_animal_boxes,
        "max_animal_conf": f"{facts.max_animal:.4f}", "max_person_conf": f"{facts.max_person:.4f}",
        "max_vehicle_conf": f"{facts.max_vehicle:.4f}", "seconds": f"{seconds:.3f}",
        "error": facts.error or ""}


def device_name(det: Detector) -> str:
    dev = str(getattr(det, "device", "cpu"))
    if dev.startswith("cuda"):
        try:
            import torch  # noqa: PLC0415
            return f"cuda: {torch.cuda.get_device_name(0)}"
        except Exception:
            return "cuda"
    return dev


@dataclass
class RunSummary:
    done: int = 0
    skipped: int = 0
    total: int = 0
    seconds: float = 0.0
    out_dir: Path | None = None
    notes: list[str] = field(default_factory=list)


def run_eval(rows: Sequence[dict[str, str]], *, images_root: Path, det: Detector,
             cls: Classifier, variant: str, out_dir: Path, country: str = "IND",
             floor: float = 0.1, chunk: int = CHUNK, species: dict[str, Species] | None = None,
             split: str = "all", progress: Callable[[str], None] | None = None,
             empty_rule: EmptyRule | None = None) -> RunSummary:
    """Run every row not already in out_dir/results.csv; append each chunk as it finishes."""
    species = species or load_species_map()
    if variant not in VARIANTS:
        raise EvalError(f"unknown variant {variant!r}; use baseline or fixed")
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_path = out_dir / "run_meta.json"
    meta = {"variant": variant, "country": country, "classify_min_conf": floor,
            "alarm_conf": ALARM_CONF, "split": split, "device": device_name(det),
            "detector": det.info().version, "classifier": cls.info().version,
            "python": platform.python_version(), "platform": platform.platform()}
    if empty_rule is not None:
        meta["empty_rule"] = empty_rule.as_meta()
    if meta_path.is_file():
        old = json.loads(meta_path.read_text("utf-8"))
        for k in ("variant", "country", "classify_min_conf", "empty_rule"):
            if old.get(k) != meta.get(k):
                raise EvalError(f"{out_dir} holds a {k}={old.get(k)!r} run; use a new --out folder")
    meta_path.write_text(json.dumps(meta, indent=2, sort_keys=True), "utf-8")
    results_path = out_dir / "results.csv"
    existing = {r["file"] for r in read_results(results_path)}
    todo = [r for r in rows if r["file"] not in existing]
    summary = RunSummary(skipped=len(rows) - len(todo), total=len(rows), out_dir=out_dir)
    new_file = not results_path.is_file()
    with open(results_path, "a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=RESULT_FIELDS, lineterminator="\n")
        if new_file:
            writer.writeheader()
        for start in range(0, len(todo), chunk):
            batch = todo[start:start + chunk]
            t0 = time.perf_counter()
            present = [r for r in batch if (images_root / r["file"]).is_file()]
            facts_by_file: dict[str, PhotoFacts] = {}
            if present:
                facts = evaluate_chunk(det, cls, [str(images_root / r["file"]) for r in present],
                                       variant=variant, country=country, floor=floor)
                facts_by_file = {r["file"]: ft for r, ft in zip(present, facts, strict=True)}
            per = (time.perf_counter() - t0) / len(batch)
            for r in batch:
                ft = facts_by_file.get(r["file"]) or PhotoFacts(
                    0, 0.0, 0.0, 0.0, (), "image file not found")
                writer.writerow(_result_row(r, ft, score_photo(r["species_slug"], species, ft),
                                            per))
            f.flush()
            summary.done += len(batch)
            summary.seconds += per * len(batch)
            if progress:
                progress(f"{summary.skipped + summary.done}/{summary.total}")
    return summary


# ---- report ----------------------------------------------------------------------------------

def _pct(n: int, d: int) -> str:
    return "n/a" if d == 0 else f"{100.0 * n / d:.1f}%"


def _score_of(row: dict[str, str]) -> float | None:
    try:
        return float(row["top1_score"])
    except (KeyError, ValueError):
        return None


def recall_table(rows: Sequence[dict[str, str]], species: dict[str, Species]) -> list[str]:
    by: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        if r["truth"] != "empty":
            by[r["truth"]].append(r)
    lines = ["| species | n | exact | exact recall | rolled-up | exact+rolled-up recall | wrong "
             "| blank | no detection | error |", "|---|---|---|---|---|---|---|---|---|---|"]
    tot: Counter[str] = Counter()
    for slug in sorted(by, key=lambda s: (-len(by[s]), s)):
        c = Counter(r["outcome"] for r in by[slug])
        n = len(by[slug])
        tot.update(c)
        tot["n"] += n
        name = species[slug].common if slug in species else slug
        flag = "" if slug not in species or species[slug].in_model else " (not a SpeciesNet class)"
        lines.append(f"| {name}{flag} | {n} | {c['exact']} | {_pct(c['exact'], n)} | "
                     f"{c['rolled_up']} | {_pct(c['exact'] + c['rolled_up'], n)} | {c['wrong']} | "
                     f"{c['blank']} | {c['no_detection']} | {c['error']} |")
    if tot["n"]:
        n = tot["n"]
        lines.append(f"| all animal photos (pooled; mix depends on the set) | {n} | {tot['exact']} "
                     f"| {_pct(tot['exact'], n)} | {tot['rolled_up']} | "
                     f"{_pct(tot['exact'] + tot['rolled_up'], n)} | {tot['wrong']} | "
                     f"{tot['blank']} | {tot['no_detection']} | {tot['error']} |")
    return lines


def confusion_pairs(rows: Sequence[dict[str, str]], species: dict[str, Species],
                    top: int = 10) -> list[tuple[str, str, int]]:
    c: Counter[tuple[str, str]] = Counter()
    for r in rows:
        if r["truth"] != "empty" and r["outcome"] == "wrong":
            t = species[r["truth"]].common if r["truth"] in species else r["truth"]
            c[(t, label_common(r["top1_label"]))] += 1
    return [(t, p, n) for (t, p), n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:top]]


def calibration_table(rows: Sequence[dict[str, str]]) -> list[str]:
    lines = ["| top-1 score | n | exact | fraction exact | exact or rolled-up | fraction |",
             "|---|---|---|---|---|---|"]
    for lo, hi in CAL_BINS:
        sel = [r for r in rows if r["truth"] != "empty" and (s := _score_of(r)) is not None
               and lo <= s < hi and r["outcome"] in ("exact", "rolled_up", "wrong")]
        ex = sum(r["outcome"] == "exact" for r in sel)
        er = sum(r["outcome"] in ("exact", "rolled_up") for r in sel)
        top = "1.00" if hi > 1 else f"{hi:.2f}"
        lines.append(f"| {lo:.2f} to {top} | {len(sel)} | {ex} | {_pct(ex, len(sel))} | {er} | "
                     f"{_pct(er, len(sel))} |")
    return lines


def empty_stats(rows: Sequence[dict[str, str]]) -> dict[str, int]:
    e = [r for r in rows if r["truth"] == "empty"]
    return {"n": len(e), "animal": sum(r["outcome"] == "false_alarm" for r in e),
            "animal_named": sum(r["outcome"] == "false_alarm"
                                and label_common(r["top1_label"]).lower() != "blank"
                                and bool(r["top1_label"]) for r in e),
            "person": sum(float(r["max_person_conf"] or 0) >= ALARM_CONF for r in e),
            "vehicle": sum(float(r["max_vehicle_conf"] or 0) >= ALARM_CONF for r in e),
            "error": sum(r["outcome"] == "error" for r in e)}


def empty_rule_section(rows: Sequence[dict[str, str]], rule: EmptyRule) -> list[str]:
    """Before/after table for the empty-frame rule (docs/DECISIONS.md D-190)."""
    out = ["## Empty-frame rule", "",
           f"Rule: an animal box at or above {rule.alarm_conf} counts"
           + (f", unless the frame's top-1 is blank at >= {rule.blank_score} and the best box is "
              f"below {rule.blank_max_conf}." if rule.blank_score is not None else "."),
           f"Before = a plain animal box >= {ALARM_CONF}. Animal photos 'found' = any animal box "
           "counts (not species accuracy). Person boxes are not changed by the rule.", "",
           "| split | source | empty n | false alarms before | after | person >= 0.5 on empties "
           "| animal n | found before | after |",
           "|---|---|---|---|---|---|---|---|---|"]
    for (split, st), c in sorted(empty_rule_table(rows, rule, before_conf=ALARM_CONF).items()):
        en, an = c.get("empty_n", 0), c.get("animal_n", 0)
        out.append(
            f"| {split} | {st} | {en} | {_pct(c.get('empty_alarm_before', 0), en)} "
            f"({c.get('empty_alarm_before', 0)}) | {_pct(c.get('empty_alarm_after', 0), en)} "
            f"({c.get('empty_alarm_after', 0)}) | {c.get('person_on_empty', 0)} | {an} | "
            f"{_pct(c.get('animal_found_before', 0), an)} ({c.get('animal_found_before', 0)}) | "
            f"{_pct(c.get('animal_found_after', 0), an)} ({c.get('animal_found_after', 0)}) |")
    out.append("")
    return out


def summary_line(rows: Sequence[dict[str, str]]) -> dict[str, int]:
    a = [r for r in rows if r["truth"] != "empty"]
    c = Counter(r["outcome"] for r in a)
    return {"n": len(a), "exact": c["exact"], "rolled_up": c["rolled_up"]}


def build_report(rows: Sequence[dict[str, str]], meta: dict, species: dict[str, Species]) -> str:
    out: list[str] = []
    w = out.append
    variant = meta.get("variant", "?")
    w(f"# Vanam evaluation report: variant `{variant}`")
    w("")
    n_all = len(rows)
    src = Counter(f"{r['source']} ({r['source_type']}, {r['country']})" for r in rows)
    lic = Counter(r["licence"] for r in rows)
    ct_countries = sorted({r["country"] for r in rows if r["source_type"] == "camera_trap"})
    w("## What this is (read first)")
    w("")
    ex = meta.get("exclusions")
    if ex:
        by_reason = ", ".join(f"{k} {v}" for k, v in sorted(ex.get("by_reason", {}).items()))
        w(f"- Exclusions: APPLIED from `{ex.get('file')}`: {ex.get('removed', 0)} of "
          f"{ex.get('before', n_all + ex.get('removed', 0))} rows removed ({by_reason or 'none'}). "
          "The exclusions were judged by one reviewer looking at thumbnails; labels were not "
          "otherwise verified. Removing rows can make numbers look better: compare with the "
          "unexcluded run.")
    else:
        w("- Exclusions: NOT applied (every manifest row that was run is counted).")
    w(f"- Data: {n_all} labelled photos, {len({r['truth'] for r in rows if r['truth'] != 'empty'})}"
      f" species classes plus {sum(r['truth'] == 'empty' for r in rows)} empty frames.")
    w("- Sources: " + "; ".join(f"{k}: {v}" for k, v in sorted(src.items())) + ".")
    mix = "; ".join(f"{k or 'unstated'}: {v}" for k, v in sorted(lic.items()))
    w(f"- Licence mix: {mix}.")
    w(f"- Camera-trap rows come from outside India (country codes: {', '.join(ct_countries)}; "
      "Indonesia, Laos, Kenya, Madagascar). Field photos are daytime iNaturalist photos, usually "
      "a single well-framed animal, not camera-trap frames.")
    w("- This is NOT validation for any other site, including the owner's cameras. It is an "
      "observation on a public proxy set. There is no single headline accuracy number here on "
      "purpose: read the per-species tables with their counts n.")
    w(f"- Run: variant `{variant}`, country `{meta.get('country')}`, detector "
      f"`{meta.get('detector')}`, classifier `{meta.get('classifier')}`, device "
      f"`{meta.get('device')}`, classify floor {meta.get('classify_min_conf')}, empty-frame "
      f"false alarm = animal box >= {ALARM_CONF}.")
    w("- Outcomes: exact = top-1 is the true species (for grey langur, muntjac and wild water "
      "buffalo SpeciesNet splits the taxon, so either of its labels counts); rolled-up = top-1 "
      "is a genus/family/order/class that contains the true species; wrong; blank = model said "
      "blank; no detection = no animal box at or above the floor.")
    w("- Species the SpeciesNet label list does not have as a class (Indian hare, blackbuck, "
      "Indian fox, chinkara) can only ever score rolled-up or wrong.")
    secs = [float(r["seconds"]) for r in rows if r["seconds"]]
    total = sum(secs)
    w(f"- Speed: {total / max(1, len(secs)):.2f} s per photo on average (chunk wall time shared "
      f"equally within a chunk), {total / 60:.1f} min in total, excluding model load.")
    w("")
    for split in ("tune", "test"):
        for st in ("camera_trap", "field_photo"):
            sel = [r for r in rows if r["split"] == split and r["source_type"] == st]
            if not sel:
                continue
            s = summary_line(sel)
            w(f"## Split `{split}`, {st.replace('_', ' ')}s")
            w("")
            if split == "test":
                w("The test split is locked: it is reported, never used to choose settings.")
                w("")
            w(f"Animal photos {s['n']}: exact {_pct(s['exact'], s['n'])} "
              f"({s['exact']}/{s['n']}), exact or rolled-up "
              f"{_pct(s['exact'] + s['rolled_up'], s['n'])} "
              f"({s['exact'] + s['rolled_up']}/{s['n']}). Pooled over an unequal species mix; "
              "use the per-species rows.")
            w("")
            w("\n".join(recall_table(sel, species)))
            w("")
            if st == "camera_trap":
                e = empty_stats(sel)
                if e["n"]:
                    na, nn = e["animal"], e["animal_named"]
                    w(f"Empty frames: {e['n']}. Animal false alarms (>= {ALARM_CONF}): "
                      f"{na} ({_pct(na, e['n'])}); in {nn} of those the classifier then "
                      "named an animal rather than blank. "
                      f"Person >= {ALARM_CONF}: {e['person']} ({_pct(e['person'], e['n'])}). "
                      f"Vehicle >= {ALARM_CONF}: {e['vehicle']} "
                      f"({_pct(e['vehicle'], e['n'])}). Errors: {e['error']}.")
                    w("")
            pairs = confusion_pairs(sel, species)
            if pairs:
                w("Top confusions (true species -> model top-1, wrong only):")
                w("")
                w("| true | model said | n |")
                w("|---|---|---|")
                for t, p, n in pairs:
                    w(f"| {t} | {p} | {n} |")
                w("")
            w("Calibration (top-1 score vs how often top-1 was exact; photos with a "
              "classification):")
            w("")
            w("\n".join(calibration_table(sel)))
            w("")
    rule = rule_from_meta(meta.get("empty_rule"))
    if rule is not None:
        w("\n".join(empty_rule_section(rows, rule)))
    out.extend(routing_section(rows))
    return "\n".join(out) + "\n"


def write_report(out_dir: Path, species: dict[str, Species] | None = None,
                 exclude: Path | None = None) -> Path:
    """Write out_dir/report.md from out_dir/results.csv, optionally dropping excluded rows."""
    species = species or load_species_map()
    rows = read_results(out_dir / "results.csv")
    meta_path = out_dir / "run_meta.json"
    meta = json.loads(meta_path.read_text("utf-8")) if meta_path.is_file() else {}
    meta.pop("exclusions", None)
    if exclude is not None:
        before = len(rows)
        rows, removed = apply_exclusions(rows, read_exclusions(exclude))
        meta["exclusions"] = {"file": exclude.as_posix(), "before": before,
                              "removed": sum(removed.values()), "by_reason": dict(removed)}
    path = out_dir / "report.md"
    path.write_text(build_report(rows, meta, species), encoding="ascii", errors="replace")
    return path


def rescore(results_csv: Path, out_dir: Path, exclude: Path | None = None,
            species: dict[str, Species] | None = None) -> Path:
    """Rebuild a report from an existing results.csv without running any model.

    Copies the results (and the run_meta.json next to them, if any) into out_dir, which must not
    be the folder the results came from, then writes out_dir/report.md. The copied results are
    left whole; exclusions only change the report, so the same folder can be re-reported with or
    without them."""
    if not results_csv.is_file():
        raise EvalError(f"results file not found: {results_csv}")
    if out_dir.resolve() == results_csv.resolve().parent:
        raise EvalError("--out must be a different folder from the one holding --rescore")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.csv").write_bytes(results_csv.read_bytes())
    meta = results_csv.parent / "run_meta.json"
    if meta.is_file():
        (out_dir / "run_meta.json").write_bytes(meta.read_bytes())
    return write_report(out_dir, species, exclude)


def summarize_for(rows: Iterable[dict[str, str]]) -> dict[tuple[str, str], dict[str, int]]:
    """(split, source_type) -> exact / rolled_up / n for animal photos (used by docs tooling)."""
    out: dict[tuple[str, str], dict[str, int]] = {}
    groups: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        groups[(r["split"], r["source_type"])].append(r)
    for k, g in groups.items():
        out[k] = summary_line(g)
    return out


# ---- local species suggestions (D-200) -------------------------------------------------------
# An added, separate section: `vanam eval --local-species suggest` classifies each animal photo
# once more with the suggestion layer on and writes suggestions.csv next to results.csv; the
# numbers above (results.csv, report sections) are not touched.

SUGGEST_FIELDS = ["file", "truth", "split", "source_type", "top1_label", "top1_score",
                  "suggestions", "error"]
SUGGEST_CAPS = (3, 5)


def encode_suggestions(sugg: Sequence) -> str:
    return "|".join(f"{s.slug}:{s.kind}:{s.score:.4f}" for s in sugg)


def decode_suggestions(text: str) -> list[tuple[str, str, float]]:
    out = []
    for part in text.split("|"):
        if part:
            slug, kind, score = part.split(":")
            out.append((slug, kind, float(score)))
    return out


def run_suggestion_pass(rows: Sequence[dict[str, str]], *, images_root: Path, det: Detector,
                        cls: Classifier, out_dir: Path, country: str = "IND",
                        floor: float = 0.1, chunk: int = CHUNK,
                        progress: Callable[[str], None] | None = None) -> Path:
    """Classify every animal-truth photo that has an animal box at or above the floor as the
    whole frame, with the classifier's suggestions on, and append (top-1, suggestions) to
    out_dir/suggestions.csv. Resumable. Empty-truth photos are skipped."""
    mode = getattr(cls, "local_species", "off")
    if mode != "suggest":
        raise EvalError("the suggestion pass needs a classifier built with local_species=suggest")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "suggestions.csv"
    existing = {r["file"] for r in read_results(path)}
    todo = [r for r in rows if r["species_slug"] != "empty" and r["file"] not in existing]
    new_file = not path.is_file()
    with open(path, "a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SUGGEST_FIELDS, lineterminator="\n")
        if new_file:
            writer.writeheader()
        for start in range(0, len(todo), chunk):
            batch = [r for r in todo[start:start + chunk] if (images_root / r["file"]).is_file()]
            paths = [str(images_root / r["file"]) for r in batch]
            detected = det.detect(paths) if paths else []
            picked = [(r, p) for r, p, d in zip(batch, paths, detected, strict=True)
                      if not d.error and any(b.category == "animal" and b.conf >= floor
                                             for b in d.detections)]
            results = cls.classify([ClassInput(p, None) for _, p in picked], country=country) \
                if picked else []
            for (r, _), res in zip(picked, results, strict=True):
                top = res.top_k[0] if res.top_k else None
                writer.writerow({
                    "file": r["file"], "truth": r["species_slug"], "split": r["split"],
                    "source_type": r["source_type"], "top1_label": top.label if top else "",
                    "top1_score": f"{top.score:.4f}" if top else "",
                    "suggestions": encode_suggestions(res.suggestions or ()),
                    "error": res.error or ""})
            f.flush()
            if progress:
                progress(f"suggestions {min(len(todo), start + chunk)}/{len(todo)}")
    return path


def suggestion_stats(rows: Sequence[dict[str, str]], species: dict[str, Species]
                     ) -> dict[str, dict[str, float]]:
    """Per true species (and "ALL"): photos whose top-1 is a rolled-up taxon containing the true
    species (n), how many have the true species among the suggestions, among the first 3 and
    first 5, and the summed list lengths (full, capped at 3, capped at 5)."""
    out: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for r in rows:
        truth = r["truth"]
        if truth == "empty" or r.get("error") or not r["top1_label"] or truth not in species:
            continue
        if score_label(species[truth], r["top1_label"]) != "rolled_up":
            continue
        slugs = [s for s, _, _ in decode_suggestions(r["suggestions"])]
        for key in (truth, "ALL"):
            d = out[key]
            d["n"] += 1
            d["len"] += len(slugs)
            d["hit"] += truth in slugs
            d["no_list"] += not slugs
            for cap in SUGGEST_CAPS:
                d[f"len{cap}"] += min(len(slugs), cap)
                d[f"hit{cap}"] += truth in slugs[:cap]
    return {k: dict(v) for k, v in out.items()}


def suggestion_section(rows: Sequence[dict[str, str]], species: dict[str, Species],
                       meta: dict) -> list[str]:
    out = ["## Local species suggestions", "",
           "Photos where the model's top-1 is a rolled-up taxon (genus, family, order or class) "
           "that contains the true species, and whether the true species is in the suggestion "
           "list the local species layer offers (D-200). The model's own label and score are "
           "unchanged. The list is ordered by SpeciesNet's raw top-5 from before the country "
           "filter, then by the list's priority. Hit = true species in the list; 'first 3' and "
           "'first 5' keep only that many from the top of the list. Lengths are means over the "
           "n photos. The list file is hand-written and not reviewed by a wildlife expert; this "
           "is a public proxy set, not a measure for any particular camera or site; no "
           "accuracy claim is made.", "",
           f"Run: local_species `{meta.get('local_species', 'suggest')}`, country "
           f"`{meta.get('country')}`.", ""]
    for split in ("tune", "test"):
        sel = [r for r in rows if r["split"] == split]
        if not sel:
            continue
        stats = suggestion_stats(sel, species)
        out += [f"### Split `{split}`", "",
                "| true species | n rolled-up | hit | hit rate | mean list length | hit, first 3 "
                "| hit rate | hit, first 5 | hit rate | mean length, first 5 | empty list |",
                "|---|---|---|---|---|---|---|---|---|---|---|"]
        keys = sorted((k for k in stats if k != "ALL"), key=lambda k: (-stats[k]["n"], k))
        for k in [*keys, "ALL"]:
            d = stats.get(k)
            if not d:
                continue
            n = int(d["n"])
            name = "all rolled-up photos (pooled; mix depends on the set)" if k == "ALL" \
                else species[k].common
            out.append(
                f"| {name} | {n} | {int(d['hit'])} | {_pct(int(d['hit']), n)} | "
                f"{d['len'] / n:.1f} | {int(d['hit3'])} | {_pct(int(d['hit3']), n)} | "
                f"{int(d['hit5'])} | {_pct(int(d['hit5']), n)} | {d['len5'] / n:.1f} | "
                f"{int(d['no_list'])} |")
        out.append("")
    return out


def write_suggestion_section(out_dir: Path, species: dict[str, Species] | None = None,
                             exclude: Path | None = None) -> Path:
    """Append the suggestion section to out_dir/report.md (replacing an earlier copy) from
    out_dir/suggestions.csv, optionally dropping excluded rows, and record the mode in
    run_meta.json."""
    species = species or load_species_map()
    rows = read_results(out_dir / "suggestions.csv")
    if exclude is not None:
        rows, _ = apply_exclusions(rows, read_exclusions(exclude))
    meta_path = out_dir / "run_meta.json"
    meta = json.loads(meta_path.read_text("utf-8")) if meta_path.is_file() else {}
    meta["local_species"] = "suggest"
    meta_path.write_text(json.dumps(meta, indent=2, sort_keys=True), "utf-8")
    report = out_dir / "report.md"
    text = report.read_text("utf-8") if report.is_file() else ""
    head = text.split("## Local species suggestions")[0].rstrip("\n")
    body = "\n".join(suggestion_section(rows, species, meta))
    report.write_text((head + "\n\n" if head else "") + body + "\n", encoding="ascii",
                      errors="replace")
    return report
