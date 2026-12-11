"""Which ideas lift Vanam's species accuracy past the best single crop (82.3%)? (D-061)

Reads what scripts/species_errors.py --classify-variants already saved and needs NO GPU and no
new model run (numpy only):

    research_out/sample.json                      the 300 bursts and their true class
    research_out/v403a/features/                  SpeciesNet v4.0.3a on every detector crop
    research_out/v403b_fullframe/features/        SpeciesNet v4.0.3b on every whole frame
    (each: crops.json + logits.npy with ALL ~2,500 labels; feats.npy if it was saved)

    .venv\\Scripts\\python scripts\\accuracy_ideas.py

Ideas come from the research of 11 Dec 2026 (sources in docs/DECISIONS.md D-061):

  H  hard errors, one model (v4.0.3a crops):
     H1 "the detector already saw an animal": drop blank / human / vehicle / "animal" labels
        and renormalise (SpeciesNet's own rules only allow blank under box score 0.2)
     H2 best box per frame (box score >= 0.2), pooled over the burst (mean of log-probs):
        a cheap "track" of the animal across the burst
     H3 top 3 boxes with score >= 0.2, box-score-weighted mean
     H4 H1 + taxonomy roll-up at 0.65 (SpeciesNet's own non-blank limit)
  F  fuse v4.0.3a best crop with v4.0.3b whole frames (both with H1's mask):
     F0 ceiling: crop right OR frame right (not a rule, shows what any fusion can reach)
     F1 sum rule 0.7 crop + 0.3 frame (iWildCam 2020/2021 winners' fixed weights)
     F2 sum rule 0.5 / 0.5
     F3 sum rule with temperatures and weight picked by cross-validation over LOCATIONS
        (5 folds, by log-loss on the training folds only, never on the scored bursts)
     F4 F1 with H2's per-frame crops
     F5 log-linear pool 0.7 / 0.3 (product rule)
     F6 F1 + roll-up at 0.65
     plus: agreement gate and the accuracy-vs-coverage curve of F1 ("send the rest to a human")
  L  local species list WITHOUT a hand-made list (no labels used):
     L1 list = labels that F1 predicts with score >= 0.5 in >= 2 bursts of the whole sample
        (a reserve's own unlabelled season), then F1 restricted to that list
     L2 same, but each burst's list comes only from OTHER camera locations
     L3/L4 the same at taxonomy-node level (roll-up outputs counted, roll-up decode)
     L5 A-only versions (no whole-frame model) of L1
     U  upper bounds with the hand-made 17-class list (uses the true classes: NOT a field result)
  K  few-shot list + head (needs feats.npy; numpy only): K verified bursts per class from OTHER
     locations; (a) closed list = the classes those labels name, (b) a logistic head on
     SpeciesNet's features, (c) both averaged
  IND  how many species SpeciesNet allows in India (geofence) and a check of 22 Indian mammals

Every setting is fixed in advance or chosen by location cross-validation; rules marked
"upper bound" or "ceiling" use the true classes and are not field results. Intervals are 95%
bootstrap over bursts; "vs best crop" is paired against v4.0.3a best-1-crop fuse_v1.

Writes research_out/accuracy_ideas.md (send this back) and research_out/accuracy_ideas.json.
Options: --out DIR, --no-images, --shots 5,10,25, --selftest (synthetic data, no weights).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent / "src"))

import measure_vanam as mv  # noqa: E402
import species_errors as se  # noqa: E402

MIN_BOX = 0.2        # SpeciesNet ensemble: an animal box above this rules out "blank"
ROLL = 0.65          # SpeciesNet ensemble: non_blank_threshold for roll-up
W_CROP = 0.7         # iWildCam 2020/2021 winners: 0.7 crop + 0.3 full image
LIST_CONF, LIST_MIN = 0.5, 2   # auto list: top-1 score >= 0.5 in >= 2 bursts (fixed)
EPS = 1e-6
T_GRID = (0.5, 0.75, 1.0, 1.5, 2.0, 3.0)
W_GRID = tuple(i / 10 for i in range(11))

INDIAN = [  # (common name, genus, species) to look up in SpeciesNet's taxonomy
    ("tiger", "panthera", "tigris"), ("leopard", "panthera", "pardus"),
    ("dhole", "cuon", "alpinus"), ("sloth bear", "melursus", "ursinus"),
    ("asian elephant", "elephas", "maximus"), ("gaur", "bos", "gaurus"),
    ("sambar", "rusa", "unicolor"), ("chital", "axis", "axis"),
    ("nilgai", "boselaphus", "tragocamelus"), ("wild boar", "sus", "scrofa"),
    ("indian muntjac", "muntiacus", "vaginalis"), ("indian fox", "vulpes", "bengalensis"),
    ("golden jackal", "canis", "aureus"), ("striped hyena", "hyaena", "hyaena"),
    ("jungle cat", "felis", "chaus"), ("rusty-spotted cat", "prionailurus", "rubiginosus"),
    ("honey badger", "mellivora", "capensis"), ("small indian civet", "viverricula", "indica"),
    ("indian crested porcupine", "hystrix", "indica"), ("four-horned antelope", "tetracerus",
                                                       "quadricornis"),
    ("indian hare", "lepus", "nigricollis"), ("grey mongoose", "urva", "edwardsii"),
]


# --------------------------------------------------------------------------- data

class Model:
    """One saved classifier run, with probabilities in a shared label space."""

    def __init__(self, name, meta, logits, feats, uidx, n_union):
        import numpy as np  # noqa: PLC0415
        self.name, self.crops, self.feats = name, meta["crops"], feats
        self.cols = np.array([uidx[lab] for lab in meta["labels"]])
        self.n = n_union
        valid = ~np.isnan(logits[:, 0])
        self.z = np.nan_to_num(logits.astype(np.float64))
        self.by_burst: dict[int, list[int]] = defaultdict(list)
        for ci, c in enumerate(self.crops):
            if valid[ci]:
                self.by_burst[c["burst"]].append(ci)

    def p(self, idx, T=1.0):
        import numpy as np  # noqa: PLC0415
        z = self.z[list(idx)] / T
        z = z - z.max(axis=1, keepdims=True)
        e = np.exp(z)
        e /= e.sum(axis=1, keepdims=True)
        out = np.zeros((len(idx), self.n))
        out[:, self.cols] = e
        return out

    def conf(self, ci):
        return float(self.crops[ci]["conf"])

    def best1(self, bi):
        cl = self.by_burst.get(bi, [])
        return sorted(cl, key=lambda ci: (-self.conf(ci), ci))[:1]

    def per_frame(self, bi):
        best = {}
        for ci in self.by_burst.get(bi, []):
            f = self.crops[ci]["frame"]
            if self.conf(ci) >= MIN_BOX and (f not in best or self.conf(ci) > self.conf(best[f])):
                best[f] = ci
        return sorted(best.values()) or self.best1(bi)

    def top3(self, bi):
        cl = sorted(self.by_burst.get(bi, []), key=lambda ci: (-self.conf(ci), ci))
        return [ci for ci in cl if self.conf(ci) >= MIN_BOX][:3] or cl[:1]


class Space:
    """Shared label space: masks, taxonomy nodes, truth matching."""

    def __init__(self, labels, classes):
        import numpy as np  # noqa: PLC0415
        self.labels, self.classes = labels, classes
        self.animal = np.array([not se.is_non_animal(lab) for lab in labels], dtype=float)
        paths = []
        for lab in labels:
            p, path = se.parts(lab), []
            for r in range(1, 6):
                if not p[r]:
                    break
                path.append(p[r])
            paths.append(tuple(path) if not se.is_non_animal(lab) else ())
        nodes = sorted({pa[:k] for pa in paths for k in range(1, len(pa) + 1)})
        self.nodes = nodes
        self.nidx = {n: i for i, n in enumerate(nodes)}
        self.depth = np.array([len(n) for n in nodes])
        A = np.zeros((len(labels), len(nodes)), dtype=np.float32)
        for j, pa in enumerate(paths):
            for k in range(1, len(pa) + 1):
                A[j, self.nidx[pa[:k]]] = 1.0
        self.A = A
        self.leaf_node = [self.nidx[pa] if pa else -1 for pa in paths]
        self.C = np.array([[1.0 if mv.species_ok(lab, c) else 0.0 for c in classes]
                           for lab in labels])                  # label -> true class matrix
        self.node_label = [";".join(["node", *n, *[""] * (5 - len(n)), "node"]) for n in nodes]

    def mask(self, P):
        import numpy as np  # noqa: PLC0415
        q = P * self.animal
        s = q.sum(axis=-1, keepdims=True)
        return np.where(s > 0, q / np.maximum(s, 1e-12), P)

    def argmax(self, P):
        return None if P is None else self.labels[int(P.argmax())]

    def rollup(self, P, tau=ROLL, allowed=None):
        """Deepest taxonomy node whose summed score >= tau (else the best allowed node)."""
        import numpy as np  # noqa: PLC0415
        if P is None:
            return None
        s = self.mask(P) @ self.A
        ok = np.ones(len(s), dtype=bool) if allowed is None else allowed
        cand = np.where(ok & (s >= tau))[0]
        if len(cand) == 0:
            cand = np.where(ok)[0]
            return self.node_label[int(cand[np.argmax(s[cand])])] if len(cand) else None
        d = self.depth[cand].max()
        cand = cand[self.depth[cand] == d]
        return self.node_label[int(cand[np.argmax(s[cand])])]

    def closed(self, P):
        if P is None:
            return None
        return self.classes[int((P @ self.C).argmax())]


def right(lab, truth, classes) -> int:
    if lab is None:
        return 0
    if lab in classes:
        return int(lab == truth)
    return int(mv.species_ok(lab, truth))


# --------------------------------------------------------------------------- burst scores

def pool(sp, P, w=None, how="wmean"):
    import numpy as np  # noqa: PLC0415
    if P is None or len(P) == 0:
        return None
    Pm = sp.mask(P)
    if how == "log":
        lp = np.log(Pm + EPS).mean(axis=0)
        e = np.exp(lp - lp.max())
        return e / e.sum()
    w = np.ones(len(P)) if w is None else np.asarray(w)
    return (Pm * w[:, None]).sum(0) / w.sum()


def fuse_v1(m: Model, cl):
    """research_eval's fuse_v1: sum over crops of box score x top-5 score, no mask."""
    import numpy as np  # noqa: PLC0415
    if not cl:
        return None
    P = m.p(cl)
    s: dict[int, float] = defaultdict(float)
    for r, ci in enumerate(cl):
        for j in np.argsort(-P[r])[:5]:
            s[int(j)] += m.conf(ci) * float(P[r, j])
    return int(max(s, key=lambda j: (s[j], -j)))


class Burst:
    def __init__(self, sp, a: Model, b: Model):
        self.sp, self.a, self.b = sp, a, b

    def A(self, bi, which="best1", T=1.0, how="wmean"):
        cl = getattr(self.a, which)(bi) if which != "all" else self.a.by_burst.get(bi, [])
        if not cl:
            return None
        return pool(self.sp, self.a.p(cl, T), [self.a.conf(ci) for ci in cl],
                    "log" if which == "per_frame" else how)

    def B(self, bi, T=1.0):
        cl = self.b.by_burst.get(bi, []) if self.b else []
        if not cl:
            return None
        return pool(self.sp, self.b.p(cl, T), [self.b.conf(ci) for ci in cl])


def mix(Pa, Pb, w, how="sum"):
    import numpy as np  # noqa: PLC0415
    if Pa is None:
        return Pb
    if Pb is None:
        return Pa
    if how == "sum":
        return w * Pa + (1 - w) * Pb
    lp = w * np.log(Pa + EPS) + (1 - w) * np.log(Pb + EPS)
    e = np.exp(lp - lp.max())
    return e / e.sum()


def cv_fusion(bs: Burst, truths, locs, folds=5, seed=0):
    """F3: T_a, T_b, then w, each by log-loss of the truth's mass on the TRAINING folds."""
    import numpy as np  # noqa: PLC0415
    import research_eval as re_  # noqa: PLC0415
    sp = bs.sp
    cidx = {c: k for k, c in enumerate(sp.classes)}
    nb = len(truths)
    fold = re_.location_folds(locs, folds, seed)
    cacheA = {T: [bs.A(bi, "best1", T) for bi in range(nb)] for T in T_GRID}
    cacheB = {T: [bs.B(bi, T) for bi in range(nb)] for T in T_GRID}

    def nll(Ps, bis):
        v = [float(Ps[bi] @ sp.C[:, cidx[truths[bi]]]) for bi in bis if Ps[bi] is not None]
        return -float(np.mean(np.log(np.maximum(v, 1e-9)))) if v else float("inf")

    preds, chosen = [None] * nb, []
    for f in range(max(fold) + 1):
        tr = [bi for bi in range(nb) if fold[bi] != f]
        te = [bi for bi in range(nb) if fold[bi] == f]
        Ta = min(T_GRID, key=lambda T: nll(cacheA[T], tr))
        Tb = min(T_GRID, key=lambda T: nll(cacheB[T], tr))
        fused = {w: [mix(cacheA[Ta][bi], cacheB[Tb][bi], w) for bi in range(nb)] for w in W_GRID}
        w = min(W_GRID, key=lambda w: nll(fused[w], tr))
        chosen.append({"fold": f, "T_crop": Ta, "T_frame": Tb, "w_crop": w})
        for bi in te:
            preds[bi] = fused[w][bi]
    return preds, chosen


# --------------------------------------------------------------------------- auto lists

def build_list(sp, P_list, bis, node_level=False):
    """Labels (or roll-up nodes) predicted top-1 with score >= LIST_CONF in >= LIST_MIN bursts."""
    import numpy as np  # noqa: PLC0415
    cnt = Counter()
    for bi in bis:
        P = P_list[bi]
        if P is None:
            continue
        if node_level:
            s = sp.mask(P) @ sp.A
            lab = sp.rollup(P)
            if lab is not None:
                n = sp.node_label.index(lab)
                if s[n] >= LIST_CONF:
                    cnt[n] += 1
        else:
            j = int(P.argmax())
            if P[j] >= LIST_CONF and sp.animal[j]:
                cnt[j] += 1
    keep = [k for k, v in cnt.items() if v >= LIST_MIN]
    size = len(sp.nodes) if node_level else len(sp.labels)
    out = np.zeros(size, dtype=bool)
    out[keep] = True
    return out


def restrict(sp, P, lst, node_level=False):
    """Leaf list: renormalise over listed labels. Node list: labels under a listed node."""
    if P is None:
        return None
    if node_level:
        inside = (sp.A[:, lst].sum(axis=1) > 0).astype(float)
    else:
        inside = lst.astype(float)
    q = sp.mask(P) * inside
    return q / q.sum() if q.sum() > 0 else sp.mask(P)


def list_quality(sp, lst, node_level, present):
    """Share of true classes covered, share of list entries that match a true class."""
    names = ([sp.node_label[i] for i in range(len(lst)) if lst[i]] if node_level
             else [sp.labels[j] for j in range(len(lst)) if lst[j]])
    cov = {c for c in present if any(mv.species_ok(n, c) for n in names)}
    good = sum(any(mv.species_ok(n, c) for c in present) for n in names)
    return {"entries": len(names), "classes_covered": f"{len(cov)}/{len(present)}",
            "entries_matching_a_class": f"{good}/{len(names)}",
            "missed": sorted(set(present) - cov)}


# --------------------------------------------------------------------------- few-shot

def softmax_reg(X, y, k, wd=1e-3, iters=300, lr=0.5):
    """Plain multinomial logistic regression (numpy, full-batch gradient descent)."""
    import numpy as np  # noqa: PLC0415
    n, d = X.shape
    W, b = np.zeros((d, k)), np.zeros(k)
    Y = np.eye(k)[y]
    for _ in range(iters):
        z = X @ W + b
        z -= z.max(axis=1, keepdims=True)
        P = np.exp(z)
        P /= P.sum(axis=1, keepdims=True)
        G = (P - Y) / n
        W -= lr * (X.T @ G + 2 * wd * W)
        b -= lr * G.sum(0)
    return W, b


def few_shot(bs: Burst, truths, locs, shots, seed=0):
    """K verified bursts per class from OTHER locations: closed list, head, and both."""
    import numpy as np  # noqa: PLC0415
    import research_eval as re_  # noqa: PLC0415
    a, sp = bs.a, bs.sp
    if a.feats is None:
        return None, "skipped: no feats.npy for v4.0.3a"
    X = np.nan_to_num(a.feats.astype(np.float64))
    X = X / np.maximum(np.linalg.norm(X, axis=1, keepdims=True), 1e-8)
    nb = len(truths)
    fold = re_.location_folds(locs, 5, seed)
    rng = np.random.default_rng(seed)
    out = {}
    for K in shots:
        res = {"list": [0] * nb, "head": [0] * nb, "both": [0] * nb}
        for f in range(max(fold) + 1):
            tr = [bi for bi in range(nb) if fold[bi] != f and a.by_burst.get(bi)]
            te = [bi for bi in range(nb) if fold[bi] == f]
            by_c = defaultdict(list)
            for bi in tr:
                by_c[truths[bi]].append(bi)
            picked = {c: list(rng.permutation(v)[:K]) for c, v in by_c.items()}
            seen = sorted(picked)
            ci_tr = [ci for c in seen for bi in picked[c] for ci in a.best1(bi)]
            y = np.array([seen.index(truths[a.crops[ci]["burst"]]) for ci in ci_tr])
            mu, sd = X[ci_tr].mean(0), X[ci_tr].std(0) + 1e-6
            W, b = softmax_reg((X[ci_tr] - mu) / sd, y, len(seen))
            Cs = sp.C[:, [sp.classes.index(c) for c in seen]]
            for bi in te:
                cl = a.best1(bi)
                if not cl:
                    continue
                lm = bs.A(bi) @ Cs
                lm = lm / max(lm.sum(), 1e-12)
                z = ((X[cl] - mu) / sd) @ W + b
                hp = np.exp(z - z.max(axis=1, keepdims=True))
                hp = (hp / hp.sum(axis=1, keepdims=True)).mean(0)
                both = 0.5 * np.log(hp + EPS) + 0.5 * np.log(lm + EPS)
                t = truths[bi]
                res["list"][bi] = int(seen[int(lm.argmax())] == t)
                res["head"][bi] = int(seen[int(hp.argmax())] == t)
                res["both"][bi] = int(seen[int(both.argmax())] == t)
        out[K] = res
    return out, "ok (best crop per verified burst; numpy logistic regression, weight decay 1e-3)"


# --------------------------------------------------------------------------- India

def india_check(model_dir: Path):
    try:
        _, gu, _ = se.speciesnet_ensemble()
        tpath, gpath = se.model_files(model_dir)
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}
    gmap = json.loads(gpath.read_text(encoding="utf-8"))
    labels = [ln.strip() for ln in tpath.read_text(encoding="utf-8").splitlines() if ln.strip()]
    sp_labels = [lab for lab in labels if se.parts(lab)[5] and not se.is_non_animal(lab)]
    allowed = [lab for lab in sp_labels
               if not gu.should_geofence_animal_classification(lab, "IND", None, gmap, True)]
    explicit = [lab for lab in sp_labels
                if "IND" in (gmap.get(";".join(se.parts(lab)[1:6]), {}).get("allow") or {})]
    by_class = Counter(se.parts(lab)[1] for lab in allowed)
    found = []
    for name, g, s in INDIAN:
        hit = [lab for lab in labels if se.parts(lab)[4] == g and se.parts(lab)[5] == s]
        found.append({"animal": name, "in_speciesnet": bool(hit),
                      "label": se.common_name(hit[0]) if hit else ""})
    return {"species_labels": len(sp_labels), "allowed_in_IND": len(allowed),
            "listed_with_IND_allow": len(explicit),
            "allowed_mammals": by_class.get("mammalia", 0),
            "allowed_birds": by_class.get("aves", 0),
            "indian_check": found}


# --------------------------------------------------------------------------- report

def acc_row(name, flags, base, note):
    return {"rule": name, "how": note, "acc": se.boot_ci(flags), "vs_base": se.paired(base, flags)}


def analyse(sample, a: Model, b: Model | None, labels, images=True, shots=(5, 10, 25),
            model_dir=None):
    import numpy as np  # noqa: PLC0415
    bursts = sample["bursts"]
    nb = len(bursts)
    truths = [x["label"] for x in bursts]
    locs = [x["location"] for x in bursts]
    classes = sorted(set(truths))
    sp = Space(labels, classes)
    bs = Burst(sp, a, b)

    def score(preds):
        return [right(p, truths[bi], classes) for bi, p in enumerate(preds)]

    L = sp.labels
    pick = {
        "R0": [None if (j := fuse_v1(a, a.best1(bi))) is None else L[j] for bi in range(nb)],
        "R1": [None if (j := fuse_v1(a, a.by_burst.get(bi, []))) is None else L[j]
               for bi in range(nb)],
    }
    if b:
        pick["R2"] = [None if (j := fuse_v1(b, b.by_burst.get(bi, []))) is None else L[j]
                      for bi in range(nb)]
    PA = [bs.A(bi) for bi in range(nb)]
    PB = [bs.B(bi) for bi in range(nb)] if b else [None] * nb
    PAf = [bs.A(bi, "per_frame") for bi in range(nb)]
    pick["H1"] = [sp.argmax(P) for P in PA]
    pick["H2"] = [sp.argmax(P) for P in PAf]
    pick["H3"] = [sp.argmax(bs.A(bi, "top3")) for bi in range(nb)]
    pick["H4"] = [sp.rollup(P) for P in PA]
    F1 = [mix(PA[bi], PB[bi], W_CROP) for bi in range(nb)]
    cv_note = []
    if b:
        pick["F1"] = [sp.argmax(P) for P in F1]
        pick["F2"] = [sp.argmax(mix(PA[bi], PB[bi], 0.5)) for bi in range(nb)]
        F3, cv_note = cv_fusion(bs, truths, locs)
        pick["F3"] = [sp.argmax(P) for P in F3]
        pick["F4"] = [sp.argmax(mix(PAf[bi], PB[bi], W_CROP)) for bi in range(nb)]
        pick["F5"] = [sp.argmax(mix(PA[bi], PB[bi], W_CROP, "log")) for bi in range(nb)]
        pick["F6"] = [sp.rollup(P) for P in F1]

    # auto lists (no labels): F1 (or A only) distributions
    lists = {}
    base_list = F1 if b else PA
    uniq_locs = sorted(set(locs))
    for tag, node in (("L1", False), ("L3", True)):
        lst = build_list(sp, base_list, range(nb), node)
        lists[tag] = list_quality(sp, lst, node, classes)
        def dec(P, lst=lst, node=node):
            return (sp.rollup(restrict(sp, P, lst, node), ROLL, lst)
                       if node else sp.argmax(restrict(sp, P, lst, node)))
        pick[tag] = [dec(P) for P in base_list]
    for tag, node in (("L2", False), ("L4", True)):
        per_loc = {lc: build_list(sp, base_list, [bi for bi in range(nb) if locs[bi] != lc], node)
                   for lc in uniq_locs}
        pick[tag] = [(sp.rollup(restrict(sp, P, per_loc[locs[bi]], True), ROLL, per_loc[locs[bi]])
                      if node else sp.argmax(restrict(sp, P, per_loc[locs[bi]])))
                     for bi, P in enumerate(base_list)]
    if b:
        lst = build_list(sp, PA, range(nb))
        lists["L5"] = list_quality(sp, lst, False, classes)
        pick["L5"] = [sp.argmax(restrict(sp, P, lst)) for P in PA]

    # upper bounds with the hand-made list (true classes)
    PAall = [bs.A(bi, "all") for bi in range(nb)]
    pick["U1"] = [sp.closed(P) for P in PA]
    pick["U2"] = [sp.closed(P) for P in PAall]
    if b:
        pick["U3"] = [sp.closed(P) for P in PB]
        pick["U4"] = [sp.closed(P) for P in F1]

    names = {
        "R0": ("v4.0.3a best crop, fuse_v1 (baseline, laptop 82.3%)", "as measured"),
        "R1": ("v4.0.3a all crops, fuse_v1 (laptop 74.0%)", "as measured"),
        "R2": ("v4.0.3b whole frames, fuse_v1 (laptop 76.0%)", "as measured"),
        "H1": ("H1 best crop, drop blank/human/vehicle/'animal' labels", "fixed"),
        "H2": ("H2 best box per frame (score >= 0.2), log-pool over burst + H1", "fixed"),
        "H3": ("H3 top 3 boxes (score >= 0.2), weighted mean + H1", "fixed"),
        "H4": ("H4 H1 + taxonomy roll-up 0.65", "fixed (SpeciesNet's 0.65)"),
        "F1": ("F1 fuse crop 0.7 + whole frame 0.3 (sum), + H1", "fixed (iWildCam winners)"),
        "F2": ("F2 fuse 0.5 + 0.5 (sum), + H1", "fixed"),
        "F3": ("F3 fuse with temperatures + weight by location CV", "CV by location"),
        "F4": ("F4 F1 with per-frame crops (H2)", "fixed"),
        "F5": ("F5 fuse 0.7/0.3 product rule (log pool)", "fixed"),
        "F6": ("F6 F1 + taxonomy roll-up 0.65", "fixed"),
        "L1": ("L1 auto list from the season's own F1 predictions (labels)", "no labels"),
        "L2": ("L2 auto list from OTHER locations only (labels)", "no labels"),
        "L3": ("L3 auto list, taxonomy nodes, roll-up decode", "no labels"),
        "L4": ("L4 auto node list from OTHER locations only", "no labels"),
        "L5": ("L5 auto list on v4.0.3a crops only (no whole frames)", "no labels"),
        "U1": ("U1 hand-made 17-class list, best crop", "UPPER BOUND (true classes)"),
        "U2": ("U2 hand-made list, all crops", "UPPER BOUND (true classes)"),
        "U3": ("U3 hand-made list, whole frames", "UPPER BOUND (true classes)"),
        "U4": ("U4 hand-made list, F1 fusion", "UPPER BOUND (true classes)"),
    }
    correct = {k: score(v) for k, v in pick.items()}
    base = correct["R0"]
    table = [acc_row(names[k][0], correct[k], base, names[k][1]) for k in names if k in correct]

    extra = {}
    if b:
        ora = [int(base[bi] or right(pick["R2"][bi], truths[bi], classes)) for bi in range(nb)]
        ora_h = [int(correct["H1"][bi] or right(sp.argmax(PB[bi]), truths[bi], classes))
                 for bi in range(nb)]
        extra["ceiling"] = {"R0 or R2 right": se.boot_ci(ora), "H1 or masked frame right":
                            se.boot_ci(ora_h)}
        # agreement gate and coverage curve on F1
        pa_lab = pick["H1"]
        pb_lab = [sp.argmax(P) for P in PB]
        agree = [bi for bi in range(nb) if pa_lab[bi] is not None and pa_lab[bi] == pb_lab[bi]]
        rest = [bi for bi in range(nb) if bi not in set(agree)]
        extra["agreement"] = {
            "agree_share": len(agree) / nb,
            "acc_when_agree": se.boot_ci([correct["F1"][bi] for bi in agree]),
            "acc_when_not": se.boot_ci([correct["F1"][bi] for bi in rest])}
        conf = np.array([(P.max() if P is not None else -1.0) for P in F1])
        order = np.argsort(-conf, kind="stable")
        curve = []
        for cov in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
            keep = order[:max(1, int(round(cov * nb)))]
            curve.append({"coverage": cov, "acc": se.boot_ci([correct["F1"][bi] for bi in keep]),
                          "score_limit": float(conf[keep[-1]])})
        extra["coverage_F1"] = curve
        extra["cv_choices"] = cv_note

    fs, fs_note = few_shot(bs, truths, locs, shots) if shots else (None, "skipped")
    if fs:
        for K, res in fs.items():
            for part, label in (("list", "closed list of the verified classes"),
                                ("head", "logistic head on SpeciesNet features"),
                                ("both", "list + head, mean of log-probs")):
                table.append(acc_row(f"K{K} {K} verified bursts/class, {label}", res[part], base,
                                     "labels from OTHER locations"))
    extra["few_shot"] = fs_note

    # slices
    slices = defaultdict(lambda: defaultdict(list))
    for bi, x in enumerate(bursts):
        cl = a.by_burst.get(bi, [])
        area = max((a.crops[ci].get("area", 0.0) for ci in cl), default=0.0)
        keys = {"class": truths[bi],
                "largest box (share of frame)": ("no box" if not cl else "< 1%" if area < 0.01
                                                 else "1-5%" if area < 0.05 else ">= 5%"),
                "crops in burst": "0" if not cl else "1" if len(cl) == 1 else
                "2-5" if len(cl) <= 5 else "6+"}
        if images and x.get("frames"):
            g = se.grey_share(x["frames"][0])
            keys["photo"] = ("unknown" if g is None else "night / grey (IR)" if g < 6
                             else "colour (day)")
        for dim, val in keys.items():
            slices[dim][val].append(bi)
    show = [k for k in ("R0", "H1", "H2", "F1", "F3", "L2", "U4") if k in correct]
    slice_rows = {dim: [{"group": g, "n": len(bis),
                         **{k: sum(correct[k][bi] for bi in bis) / len(bis) for k in show}}
                        for g, bis in sorted(groups.items(), key=lambda t: -len(t[1]))]
                  for dim, groups in slices.items()}
    wrong = Counter(f"{truths[bi]} -> {se.common_name(pick[k][bi]) or (pick[k][bi] or 'none')}"
                    for k in (["F1"] if b else ["H1"]) for bi in range(nb)
                    if not correct[k][bi])
    return {"bursts": nb, "locations": len(uniq_locs), "classes": classes, "table": table,
            "lists": lists, "extra": extra, "slices": slice_rows, "slice_rules": show,
            "wrong_top": wrong.most_common(12),
            "india": india_check(model_dir) if model_dir else {"note": "skipped"}}


def write_report(out: Path, res: dict, setup: dict) -> None:
    pct, ci = se.pct, se.ci
    L = ["# Vanam species accuracy ideas (D-061)", "",
         "Every number below is MEASURED on the saved laptop run (no estimates). "
         "\"vs best crop\" = paired difference against v4.0.3a best-1-crop fuse_v1, 95% bootstrap "
         "interval; fixed/broken = bursts the rule fixes / breaks. A difference whose interval "
         "includes 0 is NOT proven. Rows marked UPPER BOUND or ceiling use the true classes.", ""]
    L += [f"- {k}: {v}" for k, v in setup.items()]
    L += [f"- bursts: {res['bursts']}, locations: {res['locations']}, classes: "
          f"{len(res['classes'])}", "", "## Results", "",
          "| rule | settings | accuracy [95%] | vs best crop [95%], fixed / broken |",
          "|---|---|---|---|"]
    for r in res["table"]:
        v = r["vs_base"]
        L.append(f"| {r['rule']} | {r['how']} | {ci(r['acc'])} | {se.pts(v)} |")
    ex = res["extra"]
    if "ceiling" in ex:
        L += ["", "## What any crop + frame fusion could reach (ceiling, not a rule)", ""]
        L += [f"- {k}: {ci(v)}" for k, v in ex["ceiling"].items()]
        ag = ex["agreement"]
        L += ["", "## Agreement gate (H1 crop label == masked whole-frame label)", "",
              f"- models agree on {pct(ag['agree_share'])} of bursts; F1 accuracy there "
              f"{ci(ag['acc_when_agree'])}; on the rest {ci(ag['acc_when_not'])}", "",
              "## F1 accuracy if only the most confident share is auto-labelled", "",
              "| auto-labelled share | accuracy [95%] | F1 score limit |", "|---|---|---|"]
        L += [f"| {pct(c['coverage'])} | {ci(c['acc'])} | "
              f"{c['score_limit']:.3f} |" for c in ex["coverage_F1"]]
        L += ["", f"F3 cross-validation choices: {json.dumps(ex['cv_choices'])}"]
    L += ["", f"Few-shot part: {ex.get('few_shot')}", "", "## Auto species lists (no labels)", ""]
    for k, q in res["lists"].items():
        L.append(f"- {k}: {q['entries']} entries, true classes covered {q['classes_covered']}, "
                 f"entries matching a true class {q['entries_matching_a_class']}, missed: "
                 f"{', '.join(q['missed']) or 'none'}")
    L += ["", "## Slices (accuracy per group)", ""]
    show = res["slice_rules"]
    for dim, rows in res["slices"].items():
        L += [f"### {dim}", "", "| group | n | " + " | ".join(show) + " |",
              "|---|---|" + "---|" * len(show)]
        L += [f"| {r['group']} | {r['n']} | " + " | ".join(pct(r[k]) for k in show) + " |"
              for r in rows]
        L.append("")
    L += ["## Most common wrong answers (best fused rule)", ""]
    L += [f"- {k}: {v}" for k, v in res["wrong_top"]]
    ind = res["india"]
    L += ["", "## SpeciesNet in India (v4.0.3a geofence and taxonomy)", ""]
    if "error" in ind or "note" in ind:
        L.append(f"- {ind}")
    else:
        L += [f"- species-level labels: {ind['species_labels']}; allowed in India (not "
              f"geofenced for IND): {ind['allowed_in_IND']} (mammals {ind['allowed_mammals']}, "
              f"birds {ind['allowed_birds']}); with an explicit IND allow rule: "
              f"{ind['listed_with_IND_allow']}",
              "- 22 Indian mammals: " + ", ".join(
                  f"{x['animal']} {'yes' if x['in_speciesnet'] else 'NO'}"
                  for x in ind["indian_check"])]
    (out / "accuracy_ideas.md").write_text("\n".join(L) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- main

def load_union(*metas):
    labels, uidx = [], {}
    for m in metas:
        for lab in m["labels"]:
            if lab not in uidx:
                uidx[lab] = len(labels)
                labels.append(lab)
    return labels, uidx


def selftest(out: Path) -> int:
    import numpy as np  # noqa: PLC0415
    rng = np.random.default_rng(3)
    labels = ["u1;mammalia;carnivora;canidae;canis;latrans;coyote",
              "u2;mammalia;carnivora;canidae;urocyon;cinereoargenteus;gray fox",
              "u3;mammalia;carnivora;canidae;;;canine family",
              "u4;mammalia;carnivora;felidae;lynx;rufus;bobcat",
              "u5;aves;passeriformes;corvidae;corvus;corax;common raven",
              "u6;aves;;;;;bird",
              "u7;mammalia;carnivora;procyonidae;procyon;lotor;raccoon",
              "f1856211-cfb7-4a5b-9158-c0f72fd09ee6;;;;;;blank",
              "1f689929-883d-4dae-958c-3d57ab5b6c16;;;;;;animal"]
    truths = ["coyote", "fox", "bobcat", "bird", "raccoon"]
    tj = {"coyote": 0, "fox": 1, "bobcat": 3, "bird": 4, "raccoon": 6}
    bursts, ca, cb = [], [], []
    for bi in range(200):
        t = truths[bi % 5]
        bursts.append({"seq": str(bi), "label": t, "location": f"L{bi % 23}", "frames": []})
        for fr in range(1 + bi % 3):
            for k in range(1 + bi % 2):
                ca.append({"burst": bi, "frame": f"f{bi}_{fr}", "conf": float(rng.uniform(0.05, 1)),
                           "box": [0, 0, .1, .1], "area": float(rng.uniform(0.005, 0.2)) + k})
            cb.append({"burst": bi, "frame": f"f{bi}_{fr}", "conf": 0.9, "box": [0, 0, 1, 1],
                       "area": 1.0})

    def logits(crops, strength):
        z = rng.normal(size=(len(crops), len(labels))).astype(np.float32)
        for i, c in enumerate(crops):
            z[i, tj[bursts[c["burst"]]["label"]]] += float(rng.uniform(0, strength))
            z[i, 7] += float(rng.uniform(0, 2.5))                 # blank pull
        return z
    lb = list(reversed(labels))                                   # different order on purpose
    za, zb = logits(ca, 3.0), logits(cb, 2.5)
    zb = zb[:, [labels.index(x) for x in lb]]
    uni, uidx = load_union({"labels": labels}, {"labels": lb})
    feats = rng.normal(size=(len(ca), 8)).astype(np.float32)
    for i, c in enumerate(ca):
        feats[i, truths.index(bursts[c["burst"]]["label"])] += 2.0
    a = Model("a", {"crops": ca, "labels": labels}, za, feats, uidx, len(uni))
    b = Model("b", {"crops": cb, "labels": lb}, zb, None, uidx, len(uni))
    res = analyse({"bursts": bursts}, a, b, uni, images=False, shots=(5,))
    out.mkdir(parents=True, exist_ok=True)
    write_report(out, res, {"mode": "SELFTEST (synthetic data, numbers mean nothing)"})
    print((out / "accuracy_ideas.md").read_text(encoding="utf-8"))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="research_out")
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--shots", default="5,10,25", help="few-shot sizes; empty to skip")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    if args.selftest:
        return selftest(out)
    sample = json.loads((out / "sample.json").read_text(encoding="utf-8"))
    if not (out / "v403a" / "features" / "logits.npy").exists():
        sys.exit("STOP: research_out/v403a is missing; run species_errors.py "
                 "--classify-variants first.")
    ma, la, fa = se.load_saved(out, "v403a/features")
    has_b = (out / "v403b_fullframe" / "features" / "logits.npy").exists()
    mb, lb, _ = se.load_saved(out, "v403b_fullframe/features") if has_b else (None, None, None)
    labels, uidx = load_union(ma, *([mb] if mb else []))
    a = Model("v4.0.3a crops", ma, la, fa, uidx, len(labels))
    b = Model("v4.0.3b whole frames", mb, lb, None, uidx, len(labels)) if mb else None
    try:
        mdir = se.find_model_dir(None, se.SPECIESNET_V403A)
    except Exception as e:  # noqa: BLE001
        mv.log(f"No v4.0.3a model folder ({e}); India check skipped")
        mdir = None
    shots = tuple(int(s) for s in args.shots.split(",") if s.strip())
    mv.log(f"Analyse {len(sample['bursts'])} bursts; {len(ma['crops'])} crops; "
           f"{len(mb['crops']) if mb else 0} whole frames")
    res = analyse(sample, a, b, labels, images=not args.no_images, shots=shots, model_dir=mdir)
    setup = {"crop run": "research_out/v403a (SpeciesNet v4.0.3a, always_crop)",
             "frame run": ("research_out/v403b_fullframe (SpeciesNet v4.0.3b)" if b
                           else "missing: fusion rules skipped"),
             "fixed settings": f"box >= {MIN_BOX}, roll-up {ROLL}, crop weight {W_CROP}, "
                               f"auto list score >= {LIST_CONF} in >= {LIST_MIN} bursts",
             "sample": "US Caltech Camera Traps (not Indian); SpeciesNet may have seen CCT in "
                       "training, so absolute numbers may be optimistic"}
    write_report(out, res, setup)
    mv.save_json(out / "accuracy_ideas.json", res)
    mv.log(f"Wrote {out / 'accuracy_ideas.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
