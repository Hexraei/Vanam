"""Test burst fusion, the abstain step and a small head on SpeciesNet's own features.

One command, on the laptop with the GPU (it also runs on CPU, slowly):

    uv run --extra stock --with kagglehub python scripts/research_eval.py

What it does (every step resumes if you stop it and run it again):

1. Weights: the same MDV6-apa-rtdetr-e and SpeciesNet v4.0.3b as scripts/measure_vanam.py
   (already downloaded if you ran that script with the default --weights folder).
2. Sample: about 300 labelled animal bursts (whole Caltech Camera Traps sequences, one
   species each), spread over as many camera locations as possible. Images already
   downloaded by measure_vanam.py are copied from its folders instead of downloaded again.
3. Detection: Vanam's own StockDetector (MDV6-apa-rtdetr-e, 640 px) on every frame. Animal
   boxes at or above classify_min_conf (0.10) are kept, at most --max-crops per frame.
4. Classification: SpeciesNet on every kept crop, with Vanam's own crop rule (D-051). For each
   crop it saves the full logits (all classes, not only the top 5) and the feature vector the
   last layer reads (research_out/features/). A few crops are also run through SpeciesNet's
   own batch_predict to check this path gives the same top-5 as the app.
5. Analysis, all at burst level and with camera locations kept apart between fitting and
   testing (location-grouped folds, so a test camera is never seen in fitting):
   A. Fusion rules: fuse_v1 (Vanam today), fuse_v2 (Vanam's new logmean_fuse, the exact app
      code, on top-5 scores), fuse_v2 on full probabilities, and the best-2-crops variants.
   B. Temperature and abstain: fit the fuse_v2 temperature on training folds, then measure
      calibration error (ECE) and accuracy when unsure bursts go to a person (risk-coverage).
   C. A small head (logistic regression, written in torch, no new packages) trained on the
      saved features, against SpeciesNet's own label, on the same held-out bursts.
   D. Label budget: the head's accuracy with 10%, 25%, 50% and 100% of the training bursts.
6. Writes research_out/results.md (send this back) and research_out/results.json.

Honesty rules built in:
- Every number comes from this run. Nothing is estimated or rounded up.
- Confidence intervals are 95% bootstrap intervals over bursts (2000 resamples, seed 0).
- The truth is the dataset's sequence label, so a burst counts as right only when the fused
  label matches the species at the rank the Caltech label gives (same rule as
  measure_vanam.py). A burst where the detector keeps no animal box counts as wrong for every
  rule, so all rules share one denominator.
- The sample is US wildlife (Caltech, south-west USA), not Indian forest data. Use the
  numbers as relative changes between rules, not as accuracy on Indian cameras.
- The head predicts the 20 Caltech classes, SpeciesNet predicts about 2,500 labels. The head
  number shows what Vanam's own labels could reach, not a like-for-like model comparison.

Options: --bursts N (300), --out DIR (research_out), --weights DIR (weights),
--device auto|cpu|cuda (auto), --max-crops N (5), --folds N (5), --labels-zip PATH,
--image-base URL, --image-cache DIR (repeatable), --analyse-only, --selftest (no weights,
synthetic data, checks the analysis code runs).
"""

from __future__ import annotations

import argparse
import io
import json
import math
import platform
import random
import shutil
import sys
import time
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent / "src"))

import measure_vanam as mv  # noqa: E402

from vanam.events.fusion import logmean_fuse  # noqa: E402

CLASSIFY_MIN_CONF = mv.CLASSIFY_MIN_CONF
BOOT = 2000
TEMPS = [round(0.25 * (16 ** (i / 59)), 4) for i in range(60)]   # 0.25 .. 4.0, log-spaced
LIMITS = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95]
COVERAGES = [1.0, 0.9, 0.8, 0.7]


# --------------------------------------------------------------------------- sample

def build_animal_sample(out: Path, n: int, labels_zip: str | None, image_base: str | None,
                        caches: list[Path], seed: int) -> dict:
    sample_file = out / "sample.json"
    if sample_file.exists():
        sample = json.loads(sample_file.read_text(encoding="utf-8"))
        if sample["n_requested"] == n:
            return sample
    zpath = Path(labels_zip) if labels_zip else None
    if zpath is None:
        for c in caches:
            cand = c.parent / "caltech_camera_traps.json.zip"
            if cand.exists():
                zpath = cand
                break
    if zpath is None:
        zpath = out / "caltech_camera_traps.json.zip"
        mv.log("Sample: downloading Caltech Camera Traps labels from LILA")
        if not any(mv.fetch(u, zpath) for u in mv.LABEL_URLS):
            sys.exit("STOP: could not download the LILA labels. Pass --labels-zip PATH.")
    mv.log(f"Sample: reading labels from {zpath}")
    with zipfile.ZipFile(zpath) as z:
        name = max((i for i in z.infolist() if i.filename.endswith(".json")),
                   key=lambda i: i.file_size).filename
        meta = json.load(io.TextIOWrapper(z.open(name), encoding="utf-8"))
    cats = {c["id"]: c["name"] for c in meta["categories"]}
    labels: dict[str, set] = defaultdict(set)
    for a in meta["annotations"]:
        labels[a["image_id"]].add(cats[a["category_id"]])
    seqs: dict[str, list] = defaultdict(list)
    for im in meta["images"]:
        if "seq_id" in im:
            seqs[im["seq_id"]].append(im)
    by_loc: dict[str, list] = defaultdict(list)
    for sid, ims in seqs.items():
        if len(ims) != ims[0].get("seq_num_frames", len(ims)) or len(ims) > 10:
            continue
        names = set().union(*(labels.get(i["id"], set()) for i in ims))
        if len(names) == 1 and next(iter(names)) in mv.CCT_TAXON:
            by_loc[str(ims[0].get("location"))].append((sid, next(iter(names))))
    rng = random.Random(seed)
    locs = sorted(by_loc)
    rng.shuffle(locs)
    for loc in locs:
        rng.shuffle(by_loc[loc])
    chosen: list[tuple[str, str, str]] = []
    depth = 0
    while len(chosen) < n and any(len(by_loc[loc]) > depth for loc in locs):
        for loc in locs:      # round robin: spread the sample over locations
            if depth < len(by_loc[loc]) and len(chosen) < n:
                sid, lab = by_loc[loc][depth]
                chosen.append((sid, lab, loc))
        depth += 1
    bursts = []
    for sid, lab, loc in chosen:
        ims = sorted(seqs[sid], key=lambda i: i.get("frame_num", 0))
        bursts.append({"seq": sid, "label": lab, "location": loc,
                       "frames": [i["file_name"] for i in ims]})
    img_dir = out / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    bases = [image_base] if image_base else mv.IMAGE_BASES
    files = [f for b in bursts for f in b["frames"]]
    copied = 0

    def get(fname: str) -> bool:
        nonlocal copied
        flat = fname.replace("/", "_")
        dest = img_dir / flat
        if dest.exists() and dest.stat().st_size > 0:
            return True
        for c in caches:
            src = c / flat
            if src.exists() and src.stat().st_size > 0:
                shutil.copyfile(src, dest)
                copied += 1
                return True
        return any(mv.fetch(b + fname, dest, quiet=True) for b in bases)

    mv.log(f"Sample: {len(files)} images in {len(bursts)} bursts from "
           f"{len({b['location'] for b in bursts})} locations")
    with ThreadPoolExecutor(8) as pool:
        ok = list(pool.map(get, files))
    mv.log(f"  {copied} copied from earlier runs, {sum(ok) - copied} downloaded or present")
    if sum(ok) < 0.9 * len(files):
        sys.exit(f"STOP: only {sum(ok)} of {len(files)} images are available. "
                 "Check the network or pass --image-base URL.")
    for b in bursts:
        b["frames"] = [str(img_dir / f.replace("/", "_")) for f in b["frames"]
                       if (img_dir / f.replace("/", "_")).exists()]
    bursts = [b for b in bursts if b["frames"]]
    sample = {"n_requested": n, "seed": seed, "bursts": bursts}
    mv.save_json(sample_file, sample)
    return sample


# --------------------------------------------------------------------------- models

def detect_all(sample: dict, wdir: Path, device: str, out: Path) -> dict:
    cache_file = out / "detections.json"
    cache = mv.load_json(cache_file, {})
    paths = [f for b in sample["bursts"] for f in b["frames"] if f not in cache]
    if not paths:
        return cache
    from vanam.models.stock import StockDetector  # noqa: PLC0415
    det = StockDetector(wdir / "MDV6-apa-rtdetr-e.pth", device=device)
    mv.log(f"Detect: {len(paths)} frames on {det.device}")
    t0 = time.perf_counter()
    for i in range(0, len(paths), 32):
        for r in det.detect(paths[i:i + 32]):
            cache[r.path] = {"error": r.error, "dets": [
                [d.category, d.conf, [d.x, d.y, d.w, d.h]] for d in r.detections]}
        mv.save_json(cache_file, cache)
        mv.log(f"  {min(i + 32, len(paths))}/{len(paths)} frames")
    cache["_seconds_per_frame"] = (time.perf_counter() - t0) / len(paths)
    mv.save_json(cache_file, cache)
    return cache


def crop_list(sample: dict, dets: dict, max_crops: int) -> list[dict]:
    crops = []
    for bi, b in enumerate(sample["bursts"]):
        for f in b["frames"]:
            animal = [d for d in dets.get(f, {}).get("dets", [])
                      if d[0] == "animal" and d[1] >= CLASSIFY_MIN_CONF]
            animal.sort(key=lambda d: -d[1])
            for d in animal[:max_crops]:
                x, y, w, h = d[2]
                crops.append({"burst": bi, "frame": f, "conf": d[1], "box": [x, y, w, h],
                              "area": w * h})
    return crops


def _pooled_layer(model, n_labels: int, device: str, torch):
    """The last layer whose output is one feature vector per crop and is not the logits.

    SpeciesNet's classifier is a converted ONNX graph that ends in MatMul + Add, not an
    nn.Linear, so the features are found by shape: one probe pass records every leaf
    module's output, and the last one shaped (N, D) or (N, D, 1, 1) with D != n_labels
    (the global average pool, 1280 values for SpeciesNet v4) is used.
    """
    size = 480
    try:
        from speciesnet.classifier import SpeciesNetClassifier  # noqa: PLC0415
        size = SpeciesNetClassifier.IMG_SIZE
    except Exception:  # noqa: BLE001
        pass
    seen: list = []
    handles = []
    for name, mod in model.named_modules():
        if next(mod.children(), None) is not None:
            continue

        def rec(_mod, _inp, outp, name=name, mod=mod):
            if isinstance(outp, torch.Tensor):
                seen.append((name, mod, tuple(outp.shape)))
        handles.append(mod.register_forward_hook(rec))
    try:
        with torch.no_grad():
            model(torch.zeros(2, size, size, 3, dtype=torch.float32, device=device))
    finally:
        for h in handles:
            h.remove()
    for name, mod, shape in reversed(seen):
        if len(shape) == 2 or (len(shape) == 4 and shape[2:] == (1, 1)):
            dim = shape[1]
            if shape[0] == 2 and dim != n_labels and 16 <= dim <= 8192:
                return name, mod, dim
    return None


def classify_all(crops: list[dict], model_dir: Path, device: str, out: Path) -> dict:
    """Full logits and pre-logit features for every crop, through Vanam's crop rule."""
    import numpy as np  # noqa: PLC0415
    import torch  # noqa: PLC0415
    from PIL import Image  # noqa: PLC0415
    from speciesnet.utils import BBox  # noqa: PLC0415

    from vanam.models.stock import StockClassifier  # noqa: PLC0415

    fdir = out / "features"
    fdir.mkdir(parents=True, exist_ok=True)
    meta_file = fdir / "crops.json"
    if (meta_file.exists() and (fdir / "logits.npy").exists()
            and len(json.loads(meta_file.read_text(encoding="utf-8"))["crops"]) == len(crops)):
        return json.loads(meta_file.read_text(encoding="utf-8"))
    sc = StockClassifier(model_dir, device=device)
    m = sc._model                                    # speciesnet.SpeciesNetClassifier
    # m.labels is {index: label}; keep it in index order so labels[j] matches logit j.
    labels = [m.labels[i] for i in range(len(m.labels))]
    captured: dict = {}
    feature_source = "logits (no pooled layer found)"
    feat_mod = _pooled_layer(m.model, len(labels), sc.device, torch)
    if feat_mod is not None:
        name, mod, dim = feat_mod
        mod.register_forward_hook(
            lambda _mod, _inp, outp: captured.__setitem__("f", outp.detach().flatten(1)))
        feature_source = f"output of the pooled layer {name!r} ({dim} values per crop)"
    mv.log(f"Classify: {len(crops)} crops on {sc.device}; features = {feature_source}")

    def prep(c: dict):
        with Image.open(c["frame"]) as im:
            img = im.convert("RGB")
        x, y, w, h = c["box"]
        if m.model_info.type_ == "full_image":     # Vanam D-051: crop first
            W, H = img.size
            left, top = int(x * W), int(y * H)
            img = img.crop((left, top, max(left + 1, min(W, int((x + w) * W))),
                            max(top + 1, min(H, int((y + h) * H)))))
            return m.preprocess(img, None)[0]   # preprocess returns a list of crops
        return m.preprocess(img, [BBox(xmin=x, ymin=y, width=w, height=h)])[0]

    all_logits, all_feats, failed = [], [], []
    t0 = time.perf_counter()
    batch = 8
    for i in range(0, len(crops), batch):
        chunk = crops[i:i + batch]
        arrs = []
        for j, c in enumerate(chunk):
            try:
                p = prep(c)
                arrs.append(p.arr / 255.0)
            except Exception as e:  # noqa: BLE001
                failed.append([i + j, str(e)])
                arrs.append(None)
        good = [a for a in arrs if a is not None]
        if good:
            with torch.no_grad():
                t = torch.from_numpy(np.stack(good, axis=0).astype(np.float32)).to(sc.device)
                logits = m.model(t).float().cpu()
            feats = captured.get("f", logits).float().cpu()
        k = 0
        for a in arrs:
            if a is None:
                all_logits.append(np.full(len(labels), np.nan, dtype=np.float32))
                all_feats.append(None)
            else:
                all_logits.append(logits[k].numpy())
                all_feats.append(feats[k].numpy())
                k += 1
        if (i // batch) % 25 == 0:
            mv.log(f"  {min(i + batch, len(crops))}/{len(crops)} crops")
    sec_per_crop = (time.perf_counter() - t0) / max(1, len(crops))
    dim = next(f.shape[0] for f in all_feats if f is not None)
    feats_arr = np.stack([f if f is not None else np.full(dim, np.nan, dtype=np.float32)
                          for f in all_feats]).astype(np.float32)
    logits_arr = np.stack(all_logits).astype(np.float32)

    # Same answer as the app path? Run a few crops through speciesnet's own batch_predict.
    check = []
    for i in range(min(16, len(crops))):
        if math.isnan(float(logits_arr[i][0])):
            continue
        entry = m.batch_predict([crops[i]["frame"]], [[prep(crops[i])]], num_classes=5)[0]
        app = entry.get("classifications_list", [{}])[0]
        probs = torch.softmax(torch.from_numpy(logits_arr[i]), -1)
        top = torch.topk(probs, 5)
        check.append({"same_top1": app.get("classes", [None])[0] == labels[int(top.indices[0])],
                      "max_score_diff": max(abs(a - float(b)) for a, b in zip(
                          app.get("scores", []), top.values, strict=False))})
    np.save(fdir / "logits.npy", logits_arr)
    np.save(fdir / "feats.npy", feats_arr)
    meta = {"crops": crops, "labels": labels, "feature_source": feature_source,
            "seconds_per_crop": sec_per_crop, "failed": failed, "app_path_check": check,
            "device": sc.device, "model_type": m.model_info.type_,
            "model_version": m.model_info.version}
    mv.save_json(meta_file, meta)
    return meta


# --------------------------------------------------------------------------- statistics

def boot_ci(flags, rng_seed: int = 0) -> tuple[float, float, float]:
    import numpy as np  # noqa: PLC0415
    a = np.asarray(flags, dtype=float)
    if a.size == 0:
        return (float("nan"),) * 3
    rng = np.random.default_rng(rng_seed)
    idx = rng.integers(0, a.size, size=(BOOT, a.size))
    means = a[idx].mean(axis=1)
    return float(a.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def paired_diff(a, b) -> dict:
    """b minus a, with a paired bootstrap interval and the discordant counts."""
    import numpy as np  # noqa: PLC0415
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    d, lo, hi = boot_ci(b - a)
    return {"diff": d, "lo": lo, "hi": hi, "b_right_a_wrong": int(((b == 1) & (a == 0)).sum()),
            "a_right_b_wrong": int(((a == 1) & (b == 0)).sum())}


def ece(conf, correct, bins: int = 15) -> float:
    import numpy as np  # noqa: PLC0415
    conf, correct = np.asarray(conf, dtype=float), np.asarray(correct, dtype=float)
    if conf.size == 0:
        return float("nan")
    edges = np.linspace(0, 1, bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        m = (conf > lo) & (conf <= hi) if lo > 0 else (conf >= lo) & (conf <= hi)
        if m.any():
            total += m.mean() * abs(conf[m].mean() - correct[m].mean())
    return float(total)


def location_folds(locations: list[str], k: int, seed: int) -> list[int]:
    """Fold index per burst; whole locations go to one fold, folds balanced by size."""
    counts: dict[str, int] = defaultdict(int)
    for loc in locations:
        counts[loc] += 1
    order = sorted(counts, key=lambda loc: (-counts[loc], loc))
    random.Random(seed).shuffle(order)
    order.sort(key=lambda loc: -counts[loc])
    k = max(2, min(k, len(order)))
    size = [0] * k
    fold_of = {}
    for loc in order:
        f = min(range(k), key=lambda i: size[i])
        fold_of[loc] = f
        size[f] += counts[loc]
    return [fold_of[loc] for loc in locations]


# --------------------------------------------------------------------------- analysis

def analyse(bursts: list[dict], meta: dict, logits, feats, folds_k: int, seed: int) -> dict:
    import numpy as np  # noqa: PLC0415
    import torch  # noqa: PLC0415

    labels = meta["labels"]
    crops = meta["crops"]
    nb = len(bursts)
    truths = [b["label"] for b in bursts]
    ok_cache: dict[tuple[int, str], bool] = {}

    def ok(j: int, truth: str) -> bool:
        key = (j, truth)
        if key not in ok_cache:
            ok_cache[key] = mv.species_ok(labels[j], truth)
        return ok_cache[key]

    valid = ~np.isnan(logits[:, 0])
    logp = torch.log_softmax(torch.from_numpy(np.nan_to_num(logits)), -1).numpy()
    probs = np.exp(logp)
    top5 = np.argsort(-probs, axis=1)[:, :5]
    by_burst: dict[int, list[int]] = defaultdict(list)
    for ci, c in enumerate(crops):
        if valid[ci]:
            by_burst[c["burst"]].append(ci)

    def pick(ci_list, how):
        if how == "all":
            return ci_list
        n = int(how.split("_")[1])
        return sorted(ci_list, key=lambda ci: (-crops[ci]["conf"], ci))[:n]

    def t5(ci):
        return [(int(j), float(probs[ci, j])) for j in top5[ci]]

    def rule_label(bi: int, rule: str, how: str):
        cl = pick(by_burst.get(bi, []), how)
        if not cl:
            return None, {}
        if rule == "v1":
            s: dict[int, float] = defaultdict(float)
            for ci in cl:
                for j, p in t5(ci):
                    s[j] += crops[ci]["conf"] * p
            return max(s, key=lambda j: (s[j], -j)), s
        if rule == "v2_top5":
            q = logmean_fuse([t5(ci) for ci in cl])
            return max(q, key=lambda j: (q[j], -j)), q
        if rule == "v2_top5_detw":
            q = logmean_fuse([t5(ci) for ci in cl], weights=[crops[ci]["conf"] for ci in cl])
            return max(q, key=lambda j: (q[j], -j)), q
        if rule == "v2_full":
            z = logp[cl].mean(axis=0)
            return int(np.argmax(z)), None
        raise ValueError(rule)

    rules = [("fuse_v1, all crops (Vanam today)", "v1", "all"),
             ("fuse_v1, best 2 crops (max_crops_per_burst = 2)", "v1", "best_2"),
             ("fuse_v1, best 1 crop", "v1", "best_1"),
             ("fuse_v2 (app code, top-5), all crops", "v2_top5", "all"),
             ("fuse_v2 (app code, top-5), best 2 crops", "v2_top5", "best_2"),
             ("fuse_v2 top-5, weighted by detector score", "v2_top5_detw", "all"),
             ("fuse_v2 on full probabilities, all crops", "v2_full", "all")]
    correct: dict[str, list[int]] = {}
    for name, rule, how in rules:
        flags = []
        for bi in range(nb):
            j, _ = rule_label(bi, rule, how)
            flags.append(int(j is not None and ok(j, truths[bi])))
        correct[name] = flags
    base = rules[0][0]
    multi = [bi for bi in range(nb) if len(by_burst.get(bi, [])) >= 2]
    part_a = []
    for name, _, _ in rules:
        acc = boot_ci(correct[name])
        accm = boot_ci([correct[name][bi] for bi in multi])
        diff = paired_diff(correct[base], correct[name])
        part_a.append({"rule": name, "acc": acc, "acc_multi": accm, "vs_v1": diff})

    # ---- B: temperature + abstain on fuse_v2 (app code, all crops), location-grouped folds
    locs = [b["location"] for b in bursts]
    fold = location_folds(locs, folds_k, seed)
    k = max(fold) + 1
    have = [bi for bi in range(nb) if by_burst.get(bi)]

    def v2_dist(bi, T):
        return logmean_fuse([t5(ci) for ci in by_burst[bi]], temperature=T)

    base_q = {bi: v2_dist(bi, 1.0) for bi in have}
    top_j = {bi: max(base_q[bi], key=lambda j: (base_q[bi][j], -j)) for bi in have}
    right = {bi: int(ok(top_j[bi], truths[bi])) for bi in have}
    # The top label never changes with T; only its confidence does. So compute the
    # (weighted mean log p) once and rescale.
    zs = {}
    for bi in have:
        q = base_q[bi]
        zs[bi] = (np.array(list(q.keys())), np.log(np.array(list(q.values()))))

    def conf_at(bi, T):
        keys, z = zs[bi]
        z = z / T
        z = z - z.max()
        e = np.exp(z)
        return float(e.max() / e.sum())

    def bce(bis, T):
        tot = 0.0
        for bi in bis:
            c = min(max(conf_at(bi, T), 1e-6), 1 - 1e-6)
            tot -= math.log(c) if right[bi] else math.log(1 - c)
        return tot / max(1, len(bis))

    held_conf_t1, held_conf_fit, held_right, fold_rows = [], [], [], []
    limit_rows = {lim: [0, 0, 0] for lim in LIMITS}     # kept, kept_right, total
    cov_rows = {cov: [0, 0, 0] for cov in COVERAGES}
    for f in range(k):
        train = [bi for bi in have if fold[bi] != f]
        test = [bi for bi in have if fold[bi] == f]
        if not train or not test:
            continue
        T = min(TEMPS, key=lambda t: bce(train, t))
        train_conf = sorted((conf_at(bi, T) for bi in train), reverse=True)
        for bi in test:
            c = conf_at(bi, T)
            held_conf_fit.append(c)
            held_conf_t1.append(conf_at(bi, 1.0))
            held_right.append(right[bi])
            for lim in LIMITS:
                limit_rows[lim][2] += 1
                if c >= lim:
                    limit_rows[lim][0] += 1
                    limit_rows[lim][1] += right[bi]
        cov_limits = {}
        for cov in COVERAGES:
            idx = max(0, min(len(train_conf) - 1, int(math.ceil(cov * len(train_conf))) - 1))
            lim = 0.0 if cov >= 1.0 else train_conf[idx]
            cov_limits[cov] = lim
            for bi in test:
                cov_rows[cov][2] += 1
                if conf_at(bi, T) >= lim:
                    cov_rows[cov][0] += 1
                    cov_rows[cov][1] += right[bi]
        fold_rows.append({"fold": f, "train_bursts": len(train), "test_bursts": len(test),
                          "test_locations": len({locs[bi] for bi in test}), "temperature": T,
                          "limit_for_80pct": cov_limits[0.8]})
    temps = sorted(r["temperature"] for r in fold_rows)
    lims80 = sorted(r["limit_for_80pct"] for r in fold_rows)
    part_b = {
        "bursts_with_crops": len(have), "folds": fold_rows,
        "temperature_median": temps[len(temps) // 2] if temps else None,
        "limit80_median": lims80[len(lims80) // 2] if lims80 else None,
        "ece_t1": ece(held_conf_t1, held_right), "ece_fitted": ece(held_conf_fit, held_right),
        "acc_all": boot_ci(held_right),
        "by_limit": [{"limit": lim, "coverage": r[0] / r[2] if r[2] else float("nan"),
                      "acc_kept": r[1] / r[0] if r[0] else float("nan"),
                      "errors_kept": r[0] - r[1], "kept": r[0], "total": r[2]}
                     for lim, r in limit_rows.items()],
        "by_coverage": [{"target": cov, "coverage": r[0] / r[2] if r[2] else float("nan"),
                         "acc_kept": r[1] / r[0] if r[0] else float("nan"),
                         "errors_kept": r[0] - r[1], "kept": r[0], "total": r[2]}
                        for cov, r in cov_rows.items()],
    }

    # ---- C + D: small head on the saved features, same location folds
    classes = sorted(set(truths))
    cidx = {c: i for i, c in enumerate(classes)}
    fvalid = valid & ~np.isnan(feats).any(axis=1)
    X_all = feats.astype(np.float32)
    norms = np.linalg.norm(np.nan_to_num(X_all), axis=1, keepdims=True)
    X_all = np.nan_to_num(X_all) / np.maximum(norms, 1e-8)

    def fit_head(ci_train, wd):
        X = torch.from_numpy(X_all[ci_train])
        y = torch.tensor([cidx[truths[crops[ci]["burst"]]] for ci in ci_train])
        mu, sd = X.mean(0), X.std(0) + 1e-6
        Xs = (X - mu) / sd
        W = torch.zeros(X.shape[1], len(classes), requires_grad=True)
        bvec = torch.zeros(len(classes), requires_grad=True)
        opt = torch.optim.LBFGS([W, bvec], lr=1, max_iter=200, line_search_fn="strong_wolfe")

        def closure():
            opt.zero_grad()
            loss = torch.nn.functional.cross_entropy(Xs @ W + bvec, y) + wd * (W ** 2).sum()
            loss.backward()
            return loss

        opt.step(closure)
        return mu, sd, W.detach(), bvec.detach()

    def head_burst_pred(model, bi):
        mu, sd, W, bvec = model
        cl = [ci for ci in by_burst.get(bi, []) if fvalid[ci]]
        if not cl:
            return None
        Xs = (torch.from_numpy(X_all[cl]) - mu) / sd
        lp = torch.log_softmax(Xs @ W + bvec, -1).mean(0)
        return classes[int(lp.argmax())]

    def burst_crops(bis):
        return [ci for bi in bis for ci in by_burst.get(bi, []) if fvalid[ci]]

    wds = [1e-4, 1e-3, 1e-2]
    head_right, zs_right, budget = {}, {}, defaultdict(list)
    rng = random.Random(seed)
    for f in range(k):
        train_b = [bi for bi in range(nb) if fold[bi] != f]
        test_b = [bi for bi in range(nb) if fold[bi] == f]
        if not train_b or not test_b:
            continue
        # pick weight decay on an inner location split of the training bursts
        inner = location_folds([locs[bi] for bi in train_b], 4, seed + f)
        tr_in = [bi for bi, g in zip(train_b, inner, strict=True) if g != 0]
        va_in = [bi for bi, g in zip(train_b, inner, strict=True) if g == 0]
        best_wd, best_acc = wds[0], -1.0
        if burst_crops(tr_in) and va_in:
            for wd in wds:
                mdl = fit_head(burst_crops(tr_in), wd)
                acc = sum(head_burst_pred(mdl, bi) == truths[bi] for bi in va_in) / len(va_in)
                if acc > best_acc:
                    best_wd, best_acc = wd, acc
        if not burst_crops(train_b):
            continue
        mdl = fit_head(burst_crops(train_b), best_wd)
        for bi in test_b:
            head_right[bi] = int(head_burst_pred(mdl, bi) == truths[bi])
            zs_right[bi] = correct["fuse_v2 (app code, top-5), all crops"][bi]
        for frac in (0.1, 0.25, 0.5):
            for rep in range(3):
                sub = rng.sample(train_b, max(1, int(round(frac * len(train_b)))))
                if not burst_crops(sub):
                    continue
                mdl_s = fit_head(burst_crops(sub), best_wd)
                for bi in test_b:
                    budget[(frac, rep)].append(int(head_burst_pred(mdl_s, bi) == truths[bi]))
    order = sorted(head_right)
    part_c = {
        "feature_source": meta["feature_source"], "classes": classes,
        "head": boot_ci([head_right[bi] for bi in order]),
        "speciesnet_v2": boot_ci([zs_right[bi] for bi in order]),
        "head_vs_speciesnet": paired_diff([zs_right[bi] for bi in order],
                                          [head_right[bi] for bi in order]),
        "train_classes_note": "a test burst whose species is absent from its training folds "
                              "counts as wrong for the head",
    }
    part_d = []
    for frac in (0.1, 0.25, 0.5):
        accs = [sum(v) / len(v) for (fr, _), v in budget.items() if fr == frac and v]
        if accs:
            part_d.append({"fraction": frac, "acc_mean": sum(accs) / len(accs),
                           "acc_min": min(accs), "acc_max": max(accs), "repeats": len(accs)})
    part_d.append({"fraction": 1.0, "acc_mean": part_c["head"][0], "acc_min": None,
                   "acc_max": None, "repeats": 1})
    return {"bursts": nb, "multi_crop_bursts": len(multi), "locations": len(set(locs)),
            "folds": k, "A": part_a, "B": part_b, "C": part_c, "D": part_d}


# --------------------------------------------------------------------------- report

def pct(x) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{100 * x:.1f}%"


def ci(t) -> str:
    return f"{pct(t[0])} ({pct(t[1])} to {pct(t[2])})"


def write_report(out: Path, res: dict, setup: dict) -> None:
    lines = ["# Vanam research_eval results", "",
             "Every number below was measured in this run. Intervals are 95% bootstrap "
             "intervals over bursts. Sample: US wildlife (Caltech), not Indian data.", "",
             "## Setup", ""]
    lines += [f"- {k}: {v}" for k, v in setup.items()]
    lines += ["", f"- Bursts: {res['bursts']} ({res['multi_crop_bursts']} with 2 or more "
              f"crops), {res['locations']} camera locations, {res['folds']} location folds", ""]
    lines += ["## A. Fusion rules (burst species accuracy)", "",
              "| Rule | All bursts | Bursts with 2+ crops | Change vs fuse_v1 (paired) "
              "| Fixed / broken |", "|---|---|---|---|---|"]
    for r in res["A"]:
        d = r["vs_v1"]
        lines.append(f"| {r['rule']} | {ci(r['acc'])} | {ci(r['acc_multi'])} | "
                     f"{100 * d['diff']:+.1f} pts ({100 * d['lo']:+.1f} to {100 * d['hi']:+.1f})"
                     f" | {d['b_right_a_wrong']} / {d['a_right_b_wrong']} |")
    b = res["B"]
    lines += ["", "## B. Temperature and abstain (fuse_v2, held-out locations)", "",
              f"- Bursts with at least one crop: {b['bursts_with_crops']}",
              "- Fitted temperature per fold: "
              + ", ".join(f"{r['temperature']:.2f}" for r in b["folds"])
              + f" (median {b['temperature_median']})",
              f"- Calibration error (ECE): {pct(b['ece_t1'])} at T = 1, "
              f"{pct(b['ece_fitted'])} with the fitted T",
              f"- Accuracy with no abstain: {ci(b['acc_all'])}", "",
              "| Coverage target (set on training folds) | Coverage held out | Accuracy of kept "
              "| Errors kept |", "|---|---|---|---|"]
    for r in b["by_coverage"]:
        lines.append(f"| {pct(r['target'])} | {pct(r['coverage'])} | {pct(r['acc_kept'])} | "
                     f"{r['errors_kept']} of {r['kept']} |")
    lines += ["", "| abstain_below | Coverage | Accuracy of kept | Errors kept |",
              "|---|---|---|---|"]
    for r in b["by_limit"]:
        lines.append(f"| {r['limit']} | {pct(r['coverage'])} | {pct(r['acc_kept'])} | "
                     f"{r['errors_kept']} of {r['kept']} |")
    c = res["C"]
    d = c["head_vs_speciesnet"]
    lines += ["", "## C. Small head on SpeciesNet's features (held-out locations)", "",
              f"- Features: {c['feature_source']}",
              f"- Head ({len(c['classes'])} Caltech classes): {ci(c['head'])}",
              f"- SpeciesNet with fuse_v2 on the same bursts: {ci(c['speciesnet_v2'])}",
              f"- Head minus SpeciesNet: {100 * d['diff']:+.1f} pts ({100 * d['lo']:+.1f} to "
              f"{100 * d['hi']:+.1f}); head right and SpeciesNet wrong on "
              f"{d['b_right_a_wrong']}, the reverse on {d['a_right_b_wrong']}",
              f"- Note: {c['train_classes_note']}", "",
              "## D. Label budget for the head", "",
              "| Share of training bursts | Accuracy (mean, min to max over 3 draws) |",
              "|---|---|"]
    for r in res["D"]:
        rng_txt = "" if r["acc_min"] is None else f" ({pct(r['acc_min'])} to {pct(r['acc_max'])})"
        lines.append(f"| {pct(r['fraction'])} | {pct(r['acc_mean'])}{rng_txt} |")
    a = {r["rule"]: r for r in res["A"]}
    v2d = a["fuse_v2 (app code, top-5), all crops"]["vs_v1"]
    lines += ["", "## What to set in vanam.toml", ""]
    if v2d["hi"] >= 0 and b["temperature_median"] is not None:
        lines += ["fuse_v2 was not clearly worse than fuse_v1 here (its paired interval "
                  "reaches 0 or above), and it enables the abstain limit. To try it:", "",
                  "```toml", "[fusion]", 'rule = "fuse_v2"',
                  f"temperature = {round(b['temperature_median'], 2)}",
                  f"abstain_below = {round(b['limit80_median'], 2)}  # about 80% coverage here",
                  "```", "", "These values come from US data; refit them on labelled Indian "
                  "bursts before relying on them."]
    else:
        lines += ["fuse_v2 was clearly worse than fuse_v1 on this sample. Keep fuse_v1 (the "
                  "default)."]
    for how, n in (("best 1 crop", 1), ("best 2 crops", 2)):
        key = next((k for k in a if k.startswith("fuse_v1") and how in k), None)
        if key and a[key]["vs_v1"]["lo"] > 0:
            lines += ["", f"fuse_v1 on the {how} of each burst beat fuse_v1 on all crops "
                      f"({100 * a[key]['vs_v1']['diff']:+.1f} pts, interval above 0). It also "
                      "classifies fewer crops. To use it:", "", "```toml", "[model]",
                      f"max_crops_per_burst = {n}", "```"]
            break
    (out / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- self test

def selftest(out: Path) -> int:
    """Synthetic data through the full analysis, to check the code runs (no weights)."""
    import numpy as np  # noqa: PLC0415
    rng = np.random.default_rng(0)
    taxa = list(mv.CCT_TAXON)[:6]
    labels = []
    for t in taxa:
        rank, vals = mv.CCT_TAXON[t]
        parts = ["x", "c", "o", "f", "g", "s", t]
        parts[mv.FIELD[rank]] = next(iter(vals))
        labels.append(";".join(parts))
    labels += [f"y{i};c;o;f;g;s;other{i}" for i in range(14)]
    bursts, crops = [], []
    for bi in range(120):
        t = bi % len(taxa)
        bursts.append({"seq": str(bi), "label": taxa[t], "location": f"L{bi % 9}",
                       "frames": [f"f{bi}"]})
        for _ in range(1 + bi % 3):
            crops.append({"burst": bi, "frame": f"f{bi}", "conf": float(rng.uniform(0.1, 1)),
                          "box": [0, 0, 0.5, 0.5], "area": 0.25})
    centers = rng.normal(size=(len(taxa), 32))
    feats = np.stack([centers[taxa.index(bursts[c["burst"]]["label"])]
                      + rng.normal(scale=1.0, size=32) for c in crops]).astype(np.float32)
    logits = rng.normal(scale=1.5, size=(len(crops), len(labels))).astype(np.float32)
    for i, c in enumerate(crops):       # the true label gets a noisy boost
        logits[i, taxa.index(bursts[c["burst"]]["label"])] += float(rng.uniform(0, 4))
    meta = {"crops": crops, "labels": labels, "feature_source": "synthetic"}
    res = analyse(bursts, meta, logits, feats, 5, 0)
    out.mkdir(parents=True, exist_ok=True)
    write_report(out, res, {"mode": "selftest (synthetic data, numbers mean nothing)"})
    mv.save_json(out / "results.json", res)
    print((out / "results.md").read_text(encoding="utf-8"))
    return 0


# --------------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bursts", type=int, default=300)
    ap.add_argument("--out", default="research_out")
    ap.add_argument("--weights", default="weights")
    ap.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    ap.add_argument("--max-crops", type=int, default=5)
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--labels-zip")
    ap.add_argument("--image-base")
    ap.add_argument("--image-cache", action="append", default=None)
    ap.add_argument("--analyse-only", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    if args.selftest:
        return selftest(out)
    out.mkdir(parents=True, exist_ok=True)
    caches = [Path(p) for p in (args.image_cache or [
        "measure_out_cuda_full/images", "measure_out/images"])]
    caches = [c for c in caches if c.is_dir()]

    import numpy as np  # noqa: PLC0415
    t_start = time.perf_counter()
    sample = build_animal_sample(out, args.bursts, args.labels_zip, args.image_base, caches,
                                 args.seed)
    if args.analyse_only:
        meta = json.loads((out / "features" / "crops.json").read_text(encoding="utf-8"))
        dets = mv.load_json(out / "detections.json", {})
    else:
        weights = mv.get_weights(Path(args.weights), skip_small=True)
        dets = detect_all(sample, Path(args.weights), args.device, out)
        crops = crop_list(sample, dets, args.max_crops)
        meta = classify_all(crops, weights["S"], args.device, out)
    logits = np.load(out / "features" / "logits.npy")
    feats = np.load(out / "features" / "feats.npy")
    mv.log("Analyse: fusion rules, temperature + abstain, small head")
    res = analyse(sample["bursts"], meta, logits, feats, args.folds, args.seed)
    check = meta.get("app_path_check", [])
    import torch  # noqa: PLC0415
    setup = {
        "Machine": f"{platform.platform()}, Python {platform.python_version()}, "
                   f"torch {torch.__version__}",
        "Device": meta.get("device"),
        "SpeciesNet": f"{meta.get('model_version')} ({meta.get('model_type')})",
        "Crops": f"{len(meta['crops'])} (animal boxes >= {CLASSIFY_MIN_CONF}, at most "
                 f"{args.max_crops} per frame), {len(meta.get('failed', []))} failed",
        "Detector seconds per frame": f"{dets.get('_seconds_per_frame', float('nan')):.3f}",
        "Classifier seconds per crop": f"{meta.get('seconds_per_crop', float('nan')):.3f}",
        "App path check": (f"{sum(c['same_top1'] for c in check)} of {len(check)} crops gave "
                           f"the same top-1 as speciesnet's batch_predict; largest top-5 score "
                           f"gap {max((c['max_score_diff'] for c in check), default=0):.2e}"),
        "Wall time (this run)": f"{time.perf_counter() - t_start:.0f} s",
    }
    write_report(out, res, setup)
    mv.save_json(out / "results.json", {"setup": setup, **res})
    mv.log(f"Done. Send back {out / 'results.md'} (raw numbers in {out / 'results.json'}).")
    print((out / "results.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
