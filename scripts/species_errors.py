"""Why is SpeciesNet's burst species accuracy low, and which fixes help? (D-060)

Reads what scripts/research_eval.py already saved (research_out/sample.json, detections.json,
features/crops.json and features/logits.npy: the FULL logits of every crop, all ~2,500
SpeciesNet labels) and needs no GPU and no new model run for parts 1 to 3:

    .venv\\Scripts\\python scripts\\species_errors.py

1. Sanity: re-scores fuse_v1 exactly as research_eval did (must give the same accuracy) and
   checks every Caltech class has SpeciesNet labels that can match it.
2. Error breakdown: each wrong burst gets ONE cause, checked in this order:
   no animal box / blank-human-vehicle-"animal" label / right animal but too coarse a rank /
   near miss (right at the next rank up) / a species that does not live in the USA
   (SpeciesNet's own geofence says so) / other wrong animal. Plus slices: per class,
   night (grey) photos, small boxes, low detector scores, and "could a better crop or
   re-ranking have fixed it".
3. Fixes, each measured on the same bursts with paired 95% bootstrap intervals:
   - geofence: drop labels SpeciesNet's geofence blocks for the USA, then fuse_v1
   - SpeciesNet's own ensemble rules (geofence + roll-up + blank rules) per crop or on the
     burst's fused scores (the publisher's recipe that Vanam skips today, D-040)
   - a box-score floor of 0.5 (Vanam's STOP_CONF) before fusion
   - a local species list (closed set: sum SpeciesNet's scores into the Caltech classes);
     in the field this is the reserve's own checklist
   - the small head from research_eval, alone and averaged with the closed set (needs torch)
4. Optional, needs the GPU and a download of SpeciesNet v4.0.3a (always_crop):
       .venv\\Scripts\\python scripts\\species_errors.py --classify-variants --device cuda
   re-classifies the SAME crops with v4.0.3a (the publisher's crop model) and runs v4.0.3b on
   whole frames (the publisher's full-image recipe), then repeats parts 1 to 3 for each.
   Vanam today feeds tight crops to v4.0.3b, a full-image model (D-051), which is a
   different input from what it was trained on.

Writes research_out/species_errors.md (send this back) and research_out/species_errors.json.

Honesty rules: every number comes from the saved run; nothing is estimated. Fixed settings
come from SpeciesNet or Vanam (0.65, 0.5, USA); nothing is tuned on the test bursts. The
sample is US wildlife, not Indian. Blank rules are only half-tested here: every burst in this
sample has an animal, so a rule that hides "blank" cannot be wrong on these bursts.

Options: --out DIR (research_out), --weights DIR (weights), --model-dir DIR (SpeciesNet
v4.0.3b folder; default: kagglehub cache), --country USA, --admin1 XX (off),
--classify-variants, --device auto|cpu|cuda, --selftest (synthetic data, no weights).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
import types
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent / "src"))

import measure_vanam as mv  # noqa: E402

RANKS = ["class", "order", "family", "genus", "species"]     # label fields 1..5
FIELD = {r: i + 1 for i, r in enumerate(RANKS)}
NON_ANIMAL = {"blank", "animal", "vehicle", "human", "no cv result"}
BOX_FLOOR = 0.5            # Vanam's STOP_CONF: "an animal this sure"; fixed, not tuned
SPECIESNET_V403A = "google/speciesnet/pyTorch/v4.0.3a/1"
BOOT = 2000


# --------------------------------------------------------------------------- speciesnet

def speciesnet_ensemble():
    """SpeciesNet's own combine/geofence/roll-up code, without torch if need be.

    The package __init__ imports the classifier (torch, absl). The three ensemble modules
    only need each other, so if the normal import fails they are loaded from the installed
    files under a bare package stub. Either way it is the upstream code, not a copy.
    """
    try:
        from speciesnet import ensemble_prediction_combiner as epc  # noqa: PLC0415
        from speciesnet import geofence_utils as gu  # noqa: PLC0415
        return epc.combine_predictions, gu, "speciesnet (normal import)"
    except Exception:  # noqa: BLE001
        pass
    spec = importlib.util.find_spec("speciesnet")
    if spec is None or not spec.submodule_search_locations:
        sys.exit("STOP: speciesnet is not installed (uv sync --extra stock).")
    for k in [k for k in sys.modules if k == "speciesnet" or k.startswith("speciesnet.")]:
        del sys.modules[k]
    pkg = types.ModuleType("speciesnet")
    pkg.__path__ = list(spec.submodule_search_locations)
    sys.modules["speciesnet"] = pkg
    mods = {}
    for name in ("constants", "taxonomy_utils", "geofence_utils",
                 "ensemble_prediction_combiner"):
        s = importlib.util.spec_from_file_location(
            f"speciesnet.{name}", Path(pkg.__path__[0]) / f"{name}.py")
        m = importlib.util.module_from_spec(s)
        sys.modules[f"speciesnet.{name}"] = m
        s.loader.exec_module(m)
        mods[name] = m
    return (mods["ensemble_prediction_combiner"].combine_predictions, mods["geofence_utils"],
            "speciesnet (ensemble modules only)")


def load_taxonomy(path: Path) -> dict:
    """Same as speciesnet.ensemble._load_taxonomy_from_file (5.0.6)."""
    from speciesnet.constants import Classification  # noqa: PLC0415

    def taxa(label: str) -> str:
        return ";".join(label.split(";")[1:6])

    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    tmap = {taxa(lab): lab for lab in lines}
    for lab in (Classification.BLANK, Classification.VEHICLE, Classification.UNKNOWN):
        tmap.pop(taxa(lab), None)
    for lab in (Classification.HUMAN, Classification.ANIMAL):
        tmap[taxa(lab)] = lab
    return tmap


def model_files(model_dir: Path) -> tuple[Path, Path]:
    info = json.loads((model_dir / "info.json").read_text(encoding="utf-8"))
    return model_dir / info["taxonomy"], model_dir / info["geofence"]


# --------------------------------------------------------------------------- label logic

def parts(label: str | None) -> list[str]:
    p = [x.strip().lower() for x in (label or "").split(";")]
    return p + [""] * (7 - len(p)) if len(p) < 7 else p


def common_name(label: str | None) -> str:
    return parts(label)[6]


def deepest_rank(label: str | None) -> int:
    """Index 1..5 of the deepest filled taxonomy field, 0 if none."""
    p = parts(label)
    return max((i for i in range(1, 6) if p[i]), default=0)


def truth_lineages(truth: str, labels: list[str]) -> list[list[str]]:
    """Every distinct (class..required rank) path among labels that match the truth."""
    rank, ok = mv.CCT_TAXON[truth]
    f = FIELD[rank]
    seen = set()
    for lab in labels:
        p = parts(lab)
        if len(p) > f and p[f] in ok:
            seen.add(tuple(p[1:f + 1]))
    return [list(x) for x in sorted(seen)]


def is_non_animal(label: str | None) -> bool:
    p = parts(label)
    return not any(p[1:6]) or p[6] in NON_ANIMAL or (p[4] == "homo")


def cause_of(label: str | None, truth: str, lineages: list[list[str]], geofenced: bool) -> str:
    """One cause per burst, first match wins (order is the report's order)."""
    if label is None:
        return "no animal box"
    if mv.species_ok(label, truth):
        return "right"
    if is_non_animal(label):
        return "blank / human / vehicle / 'animal' label"
    rank, _ = mv.CCT_TAXON[truth]
    f = FIELD[rank]
    p = parts(label)
    d = deepest_rank(label)
    if d < f and any(all(p[i] == lin[i - 1] for i in range(1, d + 1)) for lin in lineages):
        return "right animal, too coarse a rank"
    if f > 1 and any(all(p[i] == lin[i - 1] for i in range(1, f)) for lin in lineages):
        return "near miss (right at the next rank up)"
    if geofenced:
        return "species not found in the USA (geofence)"
    return "other wrong animal"


CAUSES = ["no animal box", "blank / human / vehicle / 'animal' label",
          "right animal, too coarse a rank", "near miss (right at the next rank up)",
          "species not found in the USA (geofence)", "other wrong animal"]


# --------------------------------------------------------------------------- statistics

def boot_ci(flags, seed: int = 0) -> tuple[float, float, float]:
    import numpy as np  # noqa: PLC0415
    a = np.asarray(flags, dtype=float)
    if a.size == 0:
        return (float("nan"),) * 3
    idx = np.random.default_rng(seed).integers(0, a.size, size=(BOOT, a.size))
    m = a[idx].mean(axis=1)
    return float(a.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def paired(a, b) -> dict:
    import numpy as np  # noqa: PLC0415
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    d, lo, hi = boot_ci(b - a)
    return {"diff": d, "lo": lo, "hi": hi, "fixed": int(((b == 1) & (a == 0)).sum()),
            "broken": int(((a == 1) & (b == 0)).sum())}


# --------------------------------------------------------------------------- analysis

class Run:
    """One classifier run: crops + logits, plus everything derived from them."""

    def __init__(self, name, bursts, crops, labels, logits, sn, tmap, gmap, country, admin1):
        import numpy as np  # noqa: PLC0415
        self.name, self.bursts, self.crops, self.labels = name, bursts, crops, labels
        self.combine, gu, _ = sn
        self.gu, self.tmap, self.gmap = gu, tmap, gmap
        self.country, self.admin1 = country, admin1
        valid = ~np.isnan(logits[:, 0])
        z = np.nan_to_num(logits.astype(np.float64))
        z = z - z.max(axis=1, keepdims=True)
        p = np.exp(z)
        self.probs = p / p.sum(axis=1, keepdims=True)
        self.by_burst: dict[int, list[int]] = defaultdict(list)
        for ci, c in enumerate(crops):
            if valid[ci]:
                self.by_burst[c["burst"]].append(ci)
        self.geofenced = np.array([self._fenced(lab) for lab in labels], dtype=bool)
        q = self.probs * ~self.geofenced
        self.probs_geo = q / np.maximum(q.sum(axis=1, keepdims=True), 1e-12)

    def _fenced(self, label: str) -> bool:
        if len(label.split(";")) != 7 or is_non_animal(label):
            return False
        return bool(self.gu.should_geofence_animal_classification(
            label, self.country, self.admin1, self.gmap, True))

    def fenced_label(self, label: str | None) -> bool:
        return bool(label) and len(label.split(";")) == 7 and self._fenced(label)

    # crop choice -----------------------------------------------------------------------
    def pick(self, bi: int, how: str) -> list[int]:
        cl = self.by_burst.get(bi, [])
        order = sorted(cl, key=lambda ci: (-self.crops[ci]["conf"], ci))
        if how == "all":
            return cl
        if how == "best1":
            return order[:1]
        if how == "floor":                         # boxes >= BOX_FLOOR, else the best one
            kept = [ci for ci in order if self.crops[ci]["conf"] >= BOX_FLOOR]
            return kept or order[:1]
        raise ValueError(how)

    # burst rules -----------------------------------------------------------------------
    def v1(self, bi, how, geo=False):
        """fuse_v1: sum over crops of det score x top-5 score (research_eval's rule)."""
        import numpy as np  # noqa: PLC0415
        cl = self.pick(bi, how)
        if not cl:
            return None
        P = self.probs_geo if geo else self.probs
        s: dict[int, float] = defaultdict(float)
        for ci in cl:
            for j in np.argsort(-P[ci])[:5]:
                s[int(j)] += self.crops[ci]["conf"] * float(P[ci, j])
        return self.labels[max(s, key=lambda j: (s[j], -j))]

    def _ensemble(self, prob_row, det_conf):
        import numpy as np  # noqa: PLC0415
        top = np.argsort(-prob_row)[:5]
        out = self.combine(
            classifications_list=[{"classes": [self.labels[j] for j in top],
                                   "scores": [float(prob_row[j]) for j in top]}],
            detections=[{"label": "animal", "conf": float(det_conf)}],
            country=self.country, admin1_region=self.admin1, taxonomy_map=self.tmap,
            geofence_map=self.gmap, enable_geofence=True,
            geofence_fn=self.gu.geofence_animal_classification,
            roll_up_fn=self.gu.roll_up_labels_to_first_matching_level)
        return out[0]["class"], float(out[0]["score"])

    def ens_crop_vote(self, bi, how):
        """SpeciesNet ensemble per crop, then fuse_v1-style vote on the processed labels."""
        cl = self.pick(bi, how)
        if not cl:
            return None
        s: dict[str, float] = defaultdict(float)
        for ci in cl:
            lab, sc = self._ensemble(self.probs[ci], self.crops[ci]["conf"])
            s[lab] += self.crops[ci]["conf"] * sc
        return max(sorted(s), key=lambda k: s[k])

    def ens_burst(self, bi, how):
        """Det-score-weighted mean of the crops' scores, then SpeciesNet's ensemble once."""
        import numpy as np  # noqa: PLC0415
        cl = self.pick(bi, how)
        if not cl:
            return None
        w = np.array([self.crops[ci]["conf"] for ci in cl])
        row = (self.probs[cl] * w[:, None]).sum(0) / w.sum()
        return self._ensemble(row, max(w))[0]

    # closed set ------------------------------------------------------------------------
    def class_matrix(self, classes):
        import numpy as np  # noqa: PLC0415
        M = np.zeros((len(self.labels), len(classes)))
        for j, lab in enumerate(self.labels):
            for k, c in enumerate(classes):
                if mv.species_ok(lab, c):
                    M[j, k] = 1.0
        return M

    def closed(self, bi, how, M, classes):
        import numpy as np  # noqa: PLC0415
        cl = self.pick(bi, how)
        if not cl:
            return None, None
        w = np.array([self.crops[ci]["conf"] for ci in cl])
        mass = (self.probs[cl] @ M * w[:, None]).sum(0) / w.sum()
        dist = mass / max(mass.sum(), 1e-12)
        return classes[int(np.argmax(dist))], dist


def grey_share(path: str) -> float | None:
    """Mean colour spread of a 64 px thumbnail; near 0 for IR / night photos."""
    try:
        from PIL import Image  # noqa: PLC0415
        with Image.open(path) as im:
            im.draft("RGB", (128, 128))
            t = im.convert("RGB").resize((64, 64))
        px = list(t.getdata())
        return sum(max(p) - min(p) for p in px) / len(px)
    except Exception:  # noqa: BLE001
        return None


def head_probs(bursts, run: Run, feats, classes, folds, seed):
    """research_eval's head (same features, same location folds), returning class probs."""
    try:
        import torch  # noqa: PLC0415
    except ImportError:
        return None
    import numpy as np  # noqa: PLC0415
    import research_eval as re_  # noqa: PLC0415
    cidx = {c: i for i, c in enumerate(classes)}
    truths = [b["label"] for b in bursts]
    locs = [b["location"] for b in bursts]
    fold = re_.location_folds(locs, folds, seed)
    X = np.nan_to_num(feats.astype(np.float32))
    X = X / np.maximum(np.linalg.norm(X, axis=1, keepdims=True), 1e-8)
    fvalid = ~np.isnan(feats).any(axis=1)

    def crops_of(bis):
        return [ci for bi in bis for ci in run.by_burst.get(bi, []) if fvalid[ci]]

    def fit(ci_train, wd):
        Xt = torch.from_numpy(X[ci_train])
        y = torch.tensor([cidx[truths[run.crops[ci]["burst"]]] for ci in ci_train])
        mu, sd = Xt.mean(0), Xt.std(0) + 1e-6
        Xs = (Xt - mu) / sd
        W = torch.zeros(X.shape[1], len(classes), requires_grad=True)
        b = torch.zeros(len(classes), requires_grad=True)
        opt = torch.optim.LBFGS([W, b], lr=1, max_iter=200, line_search_fn="strong_wolfe")

        def closure():
            opt.zero_grad()
            loss = torch.nn.functional.cross_entropy(Xs @ W + b, y) + wd * (W ** 2).sum()
            loss.backward()
            return loss
        opt.step(closure)
        return mu, sd, W.detach(), b.detach()

    def pred(mdl, bi):
        mu, sd, W, b = mdl
        cl = [ci for ci in run.by_burst.get(bi, []) if fvalid[ci]]
        if not cl:
            return None
        lp = torch.log_softmax(((torch.from_numpy(X[cl]) - mu) / sd) @ W + b, -1).mean(0)
        return torch.softmax(lp, -1).numpy()

    out = {}
    for f in range(max(fold) + 1):
        tr = [bi for bi in range(len(bursts)) if fold[bi] != f]
        te = [bi for bi in range(len(bursts)) if fold[bi] == f]
        if not crops_of(tr) or not te:
            continue
        inner = re_.location_folds([locs[bi] for bi in tr], 4, seed + f)
        tr_in = [bi for bi, g in zip(tr, inner, strict=True) if g != 0]
        va_in = [bi for bi, g in zip(tr, inner, strict=True) if g == 0]
        best, best_acc = 1e-3, -1.0
        if crops_of(tr_in) and va_in:
            for wd in (1e-4, 1e-3, 1e-2):
                m = fit(crops_of(tr_in), wd)
                acc = sum((p := pred(m, bi)) is not None and classes[int(p.argmax())] == truths[bi]
                          for bi in va_in) / len(va_in)
                if acc > best_acc:
                    best, best_acc = wd, acc
        m = fit(crops_of(tr), best)
        for bi in te:
            out[bi] = pred(m, bi)
    return out


def analyse(run: Run, feats=None, folds: int = 5, seed: int = 0, images: bool = True) -> dict:
    import numpy as np  # noqa: PLC0415
    bursts = run.bursts
    nb = len(bursts)
    truths = [b["label"] for b in bursts]
    classes = sorted(set(truths))
    lineages = {t: truth_lineages(t, run.labels) for t in classes}

    # ---- 1. sanity: can each class be matched at all?
    match_counts = {t: int(sum(mv.species_ok(lab, t) for lab in run.labels)) for t in classes}

    # ---- rules
    M = run.class_matrix(classes)
    rules: dict[str, list] = {}
    rules["A0 fuse_v1, all crops (Vanam today)"] = [run.v1(bi, "all") for bi in range(nb)]
    rules["A1 fuse_v1, best 1 crop (D-059 pick)"] = [run.v1(bi, "best1") for bi in range(nb)]
    rules["B1 geofence USA + fuse_v1, all crops"] = [run.v1(bi, "all", True) for bi in range(nb)]
    rules["B2 geofence USA + fuse_v1, best 1 crop"] = [run.v1(bi, "best1", True)
                                                      for bi in range(nb)]
    rules["C1 box floor 0.5 + fuse_v1"] = [run.v1(bi, "floor") for bi in range(nb)]
    rules["C2 box floor 0.5 + geofence + fuse_v1"] = [run.v1(bi, "floor", True)
                                                     for bi in range(nb)]
    rules["D1 SpeciesNet ensemble, best 1 crop"] = [run.ens_crop_vote(bi, "best1")
                                                   for bi in range(nb)]
    rules["D2 SpeciesNet ensemble per crop, vote, all crops"] = [run.ens_crop_vote(bi, "all")
                                                                for bi in range(nb)]
    rules["D3 SpeciesNet ensemble on fused burst scores, all crops"] = [
        run.ens_burst(bi, "all") for bi in range(nb)]
    rules["D4 SpeciesNet ensemble on fused burst scores, box floor 0.5"] = [
        run.ens_burst(bi, "floor") for bi in range(nb)]
    closed_all, closed_dist = [], {}
    for bi in range(nb):
        lab, dist = run.closed(bi, "all", M, classes)
        closed_all.append(lab)
        if dist is not None:
            closed_dist[bi] = dist
    rules["E1 local species list (closed set), all crops"] = closed_all
    rules["E2 local species list (closed set), best 1 crop"] = [run.closed(bi, "best1", M,
                                                                            classes)[0]
                                                               for bi in range(nb)]
    rules["E3 local species list, box floor 0.5"] = [run.closed(bi, "floor", M, classes)[0]
                                                    for bi in range(nb)]

    def right(lab, t):
        if lab is None:
            return 0
        return int(lab == t) if lab in classes else int(mv.species_ok(lab, t))

    correct = {k: [right(v[bi], truths[bi]) for bi in range(nb)] for k, v in rules.items()}
    head_note = "skipped (torch not installed or no features)"
    if feats is not None:
        hp = head_probs(bursts, run, feats, classes, folds, seed)
        if hp:
            order = sorted(hp)
            head_note = f"{len(order)} bursts with a held-out prediction"
            hr, cr = [0] * nb, [0] * nb
            for bi in order:
                if hp[bi] is not None:
                    hr[bi] = int(classes[int(np.argmax(hp[bi]))] == truths[bi])
                    if bi in closed_dist:
                        mix = 0.5 * np.log(hp[bi] + 1e-9) + 0.5 * np.log(closed_dist[bi] + 1e-9)
                        cr[bi] = int(classes[int(np.argmax(mix))] == truths[bi])
            correct["F1 small head on features (research_eval C)"] = hr
            correct["F2 head + local species list, mean of log-probs (fixed 0.5)"] = cr
            for k in ("F1 small head on features (research_eval C)",
                      "F2 head + local species list, mean of log-probs (fixed 0.5)"):
                rules[k] = [None] * nb
    base = "A0 fuse_v1, all crops (Vanam today)"
    best1 = "A1 fuse_v1, best 1 crop (D-059 pick)"
    table = []
    for k in correct:
        table.append({"rule": k, "acc": boot_ci(correct[k]), "vs_today": paired(correct[base],
                                                                               correct[k]),
                      "vs_best1": paired(correct[best1], correct[k])})

    # ---- 2. error breakdown for today's rule, the D-059 pick and the best fix
    best_rule = max((r for r in table if not r["rule"].startswith(("E", "F"))),
                    key=lambda r: r["acc"][0])["rule"]

    def breakdown(rule):
        cnt = Counter()
        per = []
        for bi in range(nb):
            lab = rules[rule][bi]
            if lab in classes:                     # closed-set rules return a class name
                c = "right" if lab == truths[bi] else "other wrong animal"
            else:
                c = cause_of(lab, truths[bi], lineages[truths[bi]], run.fenced_label(lab))
            cnt[c] += 1
            per.append(c)
        return per, {c: cnt.get(c, 0) for c in ["right"] + CAUSES}

    causes_today, bd_today = breakdown(base)
    _, bd_best1 = breakdown(best1)
    _, bd_best = breakdown(best_rule)

    # what wrong answers look like (top predicted common names on wrong bursts, today's rule)
    wrong_names = Counter(f"{truths[bi]} -> {common_name(rules[base][bi]) or 'none'}"
                          for bi in range(nb) if not correct[base][bi])

    # ---- oracles: could crop choice or re-ranking fix it?
    any_crop, in_top5 = [], []
    for bi in range(nb):
        cl = run.by_burst.get(bi, [])
        any_crop.append(int(any(mv.species_ok(run.labels[int(np.argmax(run.probs[ci]))],
                                              truths[bi]) for ci in cl)))
        if cl:
            mean = run.probs[cl].mean(0)
            in_top5.append(int(any(mv.species_ok(run.labels[j], truths[bi])
                                   for j in np.argsort(-mean)[:5])))
        else:
            in_top5.append(0)

    # ---- slices
    slices = defaultdict(lambda: defaultdict(list))
    for bi, b in enumerate(bursts):
        cl = run.by_burst.get(bi, [])
        top = max((run.crops[ci]["conf"] for ci in cl), default=0.0)
        area = max((run.crops[ci]["area"] for ci in cl), default=0.0)
        keys = {"class": truths[bi],
                "best box score": "no box" if not cl else ("< 0.5" if top < 0.5 else ">= 0.5"),
                "largest box (share of frame)": ("no box" if not cl else "< 1%" if area < 0.01
                                                 else "1-5%" if area < 0.05 else ">= 5%"),
                "crops in burst": "0" if not cl else "1" if len(cl) == 1 else
                "2-5" if len(cl) <= 5 else "6+"}
        if images:
            g = grey_share(b["frames"][0]) if b["frames"] else None
            keys["photo"] = ("unknown" if g is None else "night / grey (IR)" if g < 6
                             else "colour (day)")
        for dim, val in keys.items():
            slices[dim][val].append(bi)
    slice_rows = {}
    for dim, groups in slices.items():
        slice_rows[dim] = [{"group": g, "n": len(bis),
                            "today": sum(correct[base][bi] for bi in bis) / len(bis),
                            "best1": sum(correct[best1][bi] for bi in bis) / len(bis),
                            "best_fix": sum(correct[best_rule][bi] for bi in bis) / len(bis)}
                           for g, bis in sorted(groups.items(), key=lambda x: -len(x[1]))]
    return {"run": run.name, "bursts": nb, "classes": classes, "match_counts": match_counts,
            "table": table, "best_rule": best_rule, "head_note": head_note,
            "breakdown": {"today": bd_today, "best1": bd_best1, "best_fix": bd_best},
            "wrong_examples": wrong_names.most_common(15),
            "oracle": {"any_crop_top1_right": boot_ci(any_crop),
                       "truth_in_fused_top5": boot_ci(in_top5)},
            "slices": slice_rows, "causes_today": causes_today}


# --------------------------------------------------------------------------- report

def pct(x) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{100 * x:.1f}%"


def ci(t) -> str:
    return f"{pct(t[0])} ({pct(t[1])} to {pct(t[2])})"


def pts(d) -> str:
    return (f"{100 * d['diff']:+.1f} pts ({100 * d['lo']:+.1f} to {100 * d['hi']:+.1f}), "
            f"{d['fixed']} fixed / {d['broken']} broken")


def section(res: dict) -> list[str]:
    nb = res["bursts"]
    L = [f"## Run: {res['run']} ({nb} bursts)", "",
         "### 1. Can each Caltech class be matched? (SpeciesNet labels that count as right)", "",
         ", ".join(f"{k}: {v}" for k, v in res["match_counts"].items()), ""]
    zero = [k for k, v in res["match_counts"].items() if v == 0]
    if zero:
        L += [f"**Classes that can never be right (scoring or label gap): {', '.join(zero)}**", ""]
    L += ["### 2. Where the wrong answers come from", "",
          "| Cause | Today (fuse_v1, all crops) | Best 1 crop | Best fix "
          f"({res['best_rule'][:2]}) |", "|---|---|---|---|"]
    for c in ["right"] + CAUSES:
        row = [res["breakdown"][k][c] for k in ("today", "best1", "best_fix")]
        L.append(f"| {c} | " + " | ".join(f"{n} ({pct(n / nb)})" for n in row) + " |")
    o = res["oracle"]
    L += ["", f"- Some crop's own top-1 was right: {ci(o['any_crop_top1_right'])} of bursts "
          "(a ceiling for better crop choice)",
          f"- The right answer was in the fused top 5: {ci(o['truth_in_fused_top5'])} "
          "(a ceiling for re-ranking)", "",
          "Most common wrong answers today (truth -> SpeciesNet's answer):", ""]
    L += [f"- {k}: {v}" for k, v in res["wrong_examples"]]
    L += ["", "### 3. Fixes (same bursts, paired 95% bootstrap intervals)", "",
          "| Rule | Accuracy | vs today | vs best 1 crop |", "|---|---|---|---|"]
    for r in res["table"]:
        L.append(f"| {r['rule']} | {ci(r['acc'])} | {pts(r['vs_today'])} | "
                 f"{pts(r['vs_best1'])} |")
    L += ["", f"- Head: {res['head_note']}. E and F rules answer only among the "
          f"{len(res['classes'])} Caltech classes (a local species list), so they are not "
          "like-for-like with SpeciesNet's open label list.", "",
          "### 4. Slices (accuracy: today / best 1 crop / best fix)", ""]
    for dim, rows in res["slices"].items():
        L += [f"**{dim}**", "", "| Group | Bursts | Today | Best 1 | Best fix |",
              "|---|---|---|---|---|"]
        L += [f"| {r['group']} | {r['n']} | {pct(r['today'])} | {pct(r['best1'])} | "
              f"{pct(r['best_fix'])} |" for r in rows]
        L.append("")
    return L


def write_report(out: Path, results: list[dict], setup: dict) -> None:
    L = ["# Vanam species errors: causes and fixes (species_errors.py)", "",
         "Every number comes from the saved research_eval run; intervals are 95% bootstrap "
         "over bursts. US wildlife (Caltech), not Indian data. Fixed settings only "
         "(SpeciesNet's 0.65 / 0.8 rules, Vanam's 0.5 box limit, country USA); nothing was "
         "tuned on these bursts.", "", "## Setup", ""]
    L += [f"- {k}: {v}" for k, v in setup.items()]
    L.append("")
    for res in results:
        L += section(res)
    if len(results) > 1:
        L += ["## Model variants side by side (same bursts)", "",
              "| Rule | " + " | ".join(r["run"] for r in results) + " |",
              "|---|" + "---|" * len(results)]
        names = [r["rule"] for r in results[0]["table"]]
        for n in names:
            cells = []
            for res in results:
                row = next((r for r in res["table"] if r["rule"] == n), None)
                cells.append(ci(row["acc"]) if row else "-")
            L.append(f"| {n} | " + " | ".join(cells) + " |")
        L.append("")
    (out / "species_errors.md").write_text("\n".join(L) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- inputs

def load_saved(out: Path, sub: str = "features"):
    import numpy as np  # noqa: PLC0415
    fdir = out / sub
    meta = json.loads((fdir / "crops.json").read_text(encoding="utf-8"))
    logits = np.load(fdir / "logits.npy")
    feats = np.load(fdir / "feats.npy") if (fdir / "feats.npy").exists() else None
    if feats is not None and feats.shape[1] == logits.shape[1]:
        feats = None                               # first laptop run saved logits as feats
    return meta, logits, feats


def find_model_dir(arg: str | None, handle: str = mv.SPECIESNET_HANDLE) -> Path:
    if arg:
        return Path(arg)
    import kagglehub  # noqa: PLC0415
    return Path(kagglehub.model_download(handle))


def classify_variants(out: Path, sample: dict, meta: dict, device: str) -> list[str]:
    """v4.0.3a on the same crops; v4.0.3b on whole frames. Both reuse research_eval code."""
    import research_eval as re_  # noqa: PLC0415
    done = []
    a_dir = find_model_dir(None, SPECIESNET_V403A)
    re_.classify_all(meta["crops"], a_dir, device, out / "v403a")
    done.append("v403a")
    dets = mv.load_json(out / "detections.json", {})
    frames = []
    for bi, b in enumerate(sample["bursts"]):
        for f in b["frames"]:
            conf = max((d[1] for d in dets.get(f, {}).get("dets", [])
                        if d[0] == "animal" and d[1] >= mv.CLASSIFY_MIN_CONF), default=None)
            if conf is not None:      # same bursts lose out as in the crop path (no box)
                frames.append({"burst": bi, "frame": f, "conf": conf, "box": [0, 0, 1, 1],
                               "area": 1.0})
    re_.classify_all(frames, find_model_dir(None), device, out / "v403b_fullframe")
    done.append("v403b_fullframe")
    return done


# --------------------------------------------------------------------------- self test

def selftest(out: Path) -> int:
    """Synthetic labels, taxonomy and geofence in SpeciesNet's real formats (no weights)."""
    import numpy as np  # noqa: PLC0415
    rng = np.random.default_rng(1)
    labels = [
        "u1;mammalia;carnivora;canidae;canis;latrans;coyote",
        "u2;mammalia;carnivora;canidae;canis;lupus;gray wolf",
        "u3;mammalia;carnivora;canidae;canis;;canis species",
        "u4;mammalia;carnivora;felidae;lynx;rufus;bobcat",
        "u5;mammalia;carnivora;felidae;panthera;leo;lion",
        "u6;mammalia;carnivora;procyonidae;procyon;lotor;raccoon",
        "u7;mammalia;rodentia;sciuridae;;;squirrel family",
        "u8;mammalia;rodentia;muridae;rattus;rattus;black rat",
        "f1856211-cfb7-4a5b-9158-c0f72fd09ee6;;;;;;blank",
        "1f689929-883d-4dae-958c-3d57ab5b6c16;;;;;;animal",
        "u9;mammalia;;;;;mammal",
        "u10;mammalia;carnivora;;;;carnivorous mammal",
        "u11;mammalia;carnivora;felidae;;;cat family",
    ]
    tax = out / "selftest_model" / "taxonomy.txt"
    tax.parent.mkdir(parents=True, exist_ok=True)
    tax.write_text("\n".join(labels) + "\n", encoding="utf-8")
    geo = {"mammalia;carnivora;felidae;panthera;leo": {"allow": {"KEN": [], "TZA": []}}}
    (tax.parent / "geofence.json").write_text(json.dumps(geo), encoding="utf-8")
    (tax.parent / "info.json").write_text(json.dumps({"taxonomy": "taxonomy.txt",
                                                      "geofence": "geofence.json"}))
    truths = ["coyote", "bobcat", "raccoon", "squirrel", "rodent"]
    truth_j = {"coyote": 0, "bobcat": 3, "raccoon": 5, "squirrel": 6, "rodent": 7}
    bursts, crops = [], []
    for bi in range(150):
        t = truths[bi % len(truths)]
        bursts.append({"seq": str(bi), "label": t, "location": f"L{bi % 11}", "frames": []})
        for _ in range(1 + bi % 3):
            crops.append({"burst": bi, "frame": f"f{bi}", "conf": float(rng.uniform(0.1, 1)),
                          "box": [0, 0, 0.1, 0.1], "area": 0.01})
    logits = rng.normal(scale=1.0, size=(len(crops), len(labels))).astype(np.float32)
    for i, c in enumerate(crops):
        logits[i, truth_j[bursts[c["burst"]]["label"]]] += float(rng.uniform(0, 3))
        logits[i, 4] += float(rng.uniform(0, 2.5))            # the out-of-range lion
    feats = rng.normal(size=(len(crops), 16)).astype(np.float32)
    sn = speciesnet_ensemble()
    tpath, gpath = model_files(tax.parent)
    run = Run("selftest", bursts, crops, labels, logits, sn, load_taxonomy(tpath),
              json.loads(gpath.read_text(encoding="utf-8")), "USA", None)
    res = analyse(run, feats, 5, 0, images=False)
    write_report(out, [res], {"mode": "selftest (synthetic data, numbers mean nothing)",
                              "speciesnet": sn[2]})
    print((out / "species_errors.md").read_text(encoding="utf-8"))
    return 0


# --------------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="research_out")
    ap.add_argument("--model-dir", default=None)
    ap.add_argument("--country", default="USA")
    ap.add_argument("--admin1", default=None)
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--device", default="auto")
    ap.add_argument("--classify-variants", action="store_true")
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    if args.selftest:
        return selftest(out)
    sample = json.loads((out / "sample.json").read_text(encoding="utf-8"))
    meta, logits, feats = load_saved(out)
    if len(meta["crops"]) != logits.shape[0]:
        sys.exit("STOP: crops.json and logits.npy disagree; rerun research_eval.py.")
    sn = speciesnet_ensemble()
    mdir = find_model_dir(args.model_dir)
    if args.classify_variants:
        from vanam.models.stock import resolve_device  # noqa: PLC0415
        classify_variants(out, sample, meta, resolve_device(args.device))
    runs = [("v4.0.3b crops (Vanam today)", "features", mdir)]
    if (out / "v403a" / "features" / "logits.npy").exists():
        runs.append(("v4.0.3a crops (publisher crop model)", "v403a/features",
                     find_model_dir(None, SPECIESNET_V403A)))
    if (out / "v403b_fullframe" / "features" / "logits.npy").exists():
        runs.append(("v4.0.3b whole frames (publisher full-image recipe)",
                     "v403b_fullframe/features", mdir))
    results = []
    for name, sub, rdir in runs:
        m, lg, ft = (meta, logits, feats) if sub == "features" else load_saved(out, sub)
        mv.log(f"Analyse: {name} ({len(m['crops'])} crops)")
        tpath, gpath = model_files(rdir)
        run = Run(name, sample["bursts"], m["crops"], m["labels"], lg, sn, load_taxonomy(tpath),
                  json.loads(gpath.read_text(encoding="utf-8")), args.country, args.admin1)
        results.append(analyse(run, ft, args.folds, args.seed, images=not args.no_images))
    # sanity: A0 must equal research_eval's fuse_v1 number if results.json is there
    setup = {"model_dir": str(mdir), "country / admin1": f"{args.country} / {args.admin1}",
             "speciesnet": sn[2], "bursts": len(sample["bursts"]),
             "locations": len({b["location"] for b in sample["bursts"]})}
    rj = out / "results.json"
    if rj.exists():
        old = json.loads(rj.read_text(encoding="utf-8"))
        a0 = next((r["acc"][0] for r in old.get("A", []) if r["rule"].startswith("fuse_v1, all")),
                  None)
        setup["research_eval fuse_v1 (must match A0)"] = pct(a0)
    write_report(out, results, setup)
    mv.save_json(out / "species_errors.json", results)
    mv.log(f"Wrote {out / 'species_errors.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
