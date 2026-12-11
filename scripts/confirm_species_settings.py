"""Confirm the D-060 species settings through Vanam's own classifier adapter and fusion rule.

species_errors.py measured the fixes on saved logits. This script checks the same settings
the way the app runs them: Vanam's StockClassifier (model folder, stock_classifier_input,
species_list) on each animal box, then the app's fuse_v1 rule (sum of detector score x
classifier score over the burst's boxes, highest total wins), on the same 300 Caltech bursts
as research_eval.py. It does not run the full `vanam analyze` command (no project, no
database); the classifier and fusion code are the app's.

    .venv\\Scripts\\python scripts\\confirm_species_settings.py --device cuda

Needs research_out\\sample.json and research_out\\detections.json from research_eval.py, and
both SpeciesNet folders (v4.0.3b and v4.0.3a; kagglehub cache by default, or --b-dir and
--a-dir). About 15 to 20 minutes on an RTX 3050. Results are cached per box in
research_out\\confirm\\, so a stopped run carries on. Writes research_out\\confirm_species.md.

The species list here is the 17 Caltech classes (built from SpeciesNet's own labels and the
scoring table in measure_vanam.py), written to research_out\\confirm\\caltech_list.txt. It
fits this test, not an Indian site: a real list comes from the reserve's checklist.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent / "src"))

import measure_vanam as mv  # noqa: E402
import species_errors as se  # noqa: E402

V403A = "google/speciesnet/pyTorch/v4.0.3a/1"


def caltech_list(labels: list[str]) -> tuple[list[str], list[str]]:
    """One SpeciesNet label per Caltech class (two for fox), at the rank it is scored."""
    from vanam.models.species_list import taxon_path  # noqa: PLC0415
    lines, missing = [], []
    for cls, (rank, ok) in mv.CCT_TAXON.items():
        depth = mv.FIELD[rank]
        for value in sorted(ok):
            hit = sorted(lab for lab in labels
                         if len(taxon_path(lab)) == depth and taxon_path(lab)[-1] == value)
            if not hit:   # no label at that rank: list every deeper label under it
                hit = sorted(lab for lab in labels if len(taxon_path(lab)) > depth
                             and taxon_path(lab)[depth - 1] == value)
                if hit:
                    missing.append(f"{cls} ({rank} {value}: {len(hit)} deeper labels used)")
                else:
                    missing.append(f"{cls} ({rank} {value}: no label)")
                lines += hit
            else:
                lines.append(hit[0])
    return lines, missing


def classify_arm(name, classifier, crops, cache_dir: Path) -> list[list[tuple[str, float]]]:
    """Top-k per crop through StockClassifier.classify, cached as JSON lines."""
    from vanam.models.api import ClassInput  # noqa: PLC0415
    cache = cache_dir / f"{name}.jsonl"
    done: dict[int, list] = {}
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            done[row["i"]] = row["top_k"]
    todo = [i for i in range(len(crops)) if i not in done]
    mv.log(f"{name}: {len(done)} boxes cached, {len(todo)} to classify")
    with open(cache, "a", encoding="utf-8") as f:
        for n, i in enumerate(todo):
            c = crops[i]
            res = classifier.classify([ClassInput(c["frame"], tuple(c["box"]))],
                                      country="USA")[0]
            top = [] if res.error else [[t.label, t.score] for t in res.top_k]
            done[i] = top
            f.write(json.dumps({"i": i, "top_k": top, "error": res.error}) + "\n")
            if n % 200 == 0:
                f.flush()
                mv.log(f"  {name}: {n}/{len(todo)}")
    return [done[i] for i in range(len(crops))]


def fuse_v1(burst_crops: list[int], crops, tops) -> str | None:
    """Same sum as vanam.events.fusion.fuse_events with fusion_rule = fuse_v1."""
    s: dict[str, float] = defaultdict(float)
    for i in burst_crops:
        for label, score in tops[i]:
            s[label] += crops[i]["conf"] * score
    if not s:
        return None
    return sorted(s.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="research_out")
    ap.add_argument("--b-dir", default=None, help="SpeciesNet v4.0.3b folder")
    ap.add_argument("--a-dir", default=None, help="SpeciesNet v4.0.3a folder")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--max-crops", type=int, default=5)
    args = ap.parse_args()
    import research_eval as re_  # noqa: PLC0415

    from vanam.models.stock import StockClassifier  # noqa: PLC0415

    out = Path(args.out)
    cdir = out / "confirm"
    cdir.mkdir(parents=True, exist_ok=True)
    sample = json.loads((out / "sample.json").read_text(encoding="utf-8"))
    dets = mv.load_json(out / "detections.json", {})
    bursts = sample["bursts"]
    crops = re_.crop_list(sample, dets, args.max_crops)
    by_burst: dict[int, list[int]] = defaultdict(list)
    for i, c in enumerate(crops):
        by_burst[c["burst"]].append(i)
    best1 = {bi: sorted(cl, key=lambda i: (-crops[i]["conf"], i))[:1]
             for bi, cl in by_burst.items()}
    b_dir = Path(args.b_dir) if args.b_dir else se.find_model_dir(None)
    a_dir = Path(args.a_dir) if args.a_dir else se.find_model_dir(None, V403A)

    a_crop = StockClassifier(a_dir, device=args.device)
    labels = [a_crop._model.labels[i] for i in range(len(a_crop._model.labels))]
    lines, missing = caltech_list(labels)
    list_file = cdir / "caltech_list.txt"
    list_file.write_text("# 17 Caltech test classes (D-060 confirm run)\n" + "\n".join(lines)
                         + "\n", encoding="utf-8")

    tops: dict[str, list] = {}
    tops["b_crop"] = classify_arm("b_crop", StockClassifier(b_dir, device=args.device),
                                  crops, cdir)
    tops["a_crop"] = classify_arm("a_crop", a_crop, crops, cdir)
    tops["a_crop_list"] = classify_arm(
        "a_crop_list", StockClassifier(a_dir, device=args.device, species_list=list_file),
        crops, cdir)
    best_crops = [i for cl in best1.values() for i in cl]
    b_frame = StockClassifier(b_dir, device=args.device, input_mode="frame")
    frame_tops = classify_arm("b_frame_best1", b_frame, [crops[i] for i in best_crops], cdir)
    tops["b_frame"] = [[] for _ in crops]
    for k, i in enumerate(best_crops):
        tops["b_frame"][i] = frame_tops[k]

    arms = [
        ("Today: v4.0.3b, crops, all boxes", "b_crop", "all"),
        ("v4.0.3b, crops, best box per burst", "b_crop", "best1"),
        ("v4.0.3a, crops, all boxes", "a_crop", "all"),
        ("v4.0.3a, crops, best box per burst", "a_crop", "best1"),
        ("v4.0.3a + species list, all boxes", "a_crop_list", "all"),
        ("v4.0.3a + species list, best box per burst", "a_crop_list", "best1"),
        ("v4.0.3b, whole frame, best box per burst", "b_frame", "best1"),
    ]
    flags = {}
    for name, key, how in arms:
        f = []
        for bi, b in enumerate(bursts):
            cl = by_burst.get(bi, []) if how == "all" else best1.get(bi, [])
            f.append(int(mv.species_ok(fuse_v1(cl, crops, tops[key]), b["label"])))
        flags[name] = f
    base = arms[0][0]
    L = ["# D-060 confirm run: Vanam's classifier adapter + fuse_v1", "",
         f"- Bursts: {len(bursts)} ({len({b['location'] for b in bursts})} locations), "
         f"boxes: {len(crops)}; Caltech US data, not Indian.",
         f"- v4.0.3b: {b_dir}", f"- v4.0.3a: {a_dir}",
         f"- Species list: {len(lines)} lines in {list_file}"
         + (f"; notes: {', '.join(missing)}" if missing else ""), "",
         "| Setting | Burst accuracy | vs today |", "|---|---|---|"]
    for name, _, _ in arms:
        L.append(f"| {name} | {se.ci(se.boot_ci(flags[name]))} | "
                 f"{se.pts(se.paired(flags[base], flags[name]))} |")
    (out / "confirm_species.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    mv.save_json(out / "confirm_species.json", {k: v for k, v in flags.items()})
    mv.log(f"Wrote {out / 'confirm_species.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
