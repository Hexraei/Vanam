"""Check which chip Vanam's stock models run on, and time them per photo and per crop.

Run on the laptop (Windows PowerShell, from the repo folder):

    .venv\\Scripts\\python scripts\\device_check.py

It reuses the weights and photos that scripts/measure_vanam.py and scripts/research_eval.py
already downloaded (weights/ and research_out/images or measure_out*/images). It does not
download photos. What it does:

1. Prints the setup: torch version, CUDA build, GPU name, CPU thread count.
2. Loads Vanam's own StockDetector and StockClassifier on --device (auto: GPU if usable)
   and reports the device each model's weights really sit on.
3. Detector: times StockDetector.detect() on --photos photos, one call per photo and one
   batched call, after one warm-up photo.
4. Classifier on the animal boxes from step 3 (score >= 0.10), three ways:
   a. today's path (one decode + one model call per box),
   b. the new batched path (model.classify_batch = --batch: one decode per photo),
   c. b plus float16 (model.classifier_fp16), GPU only.
   It compares b and c with a: same top-1 label share and the largest top-1 score change.
5. CPU detector check (why 24.6 s per photo?): times the detector on the CPU on 3 photos
   with torch's default thread count and with all logical CPUs.
6. Writes device_check_out/results.json and device_check_out/results.md (send these back).

Every number is measured here. Nothing is estimated.
Options: --device auto|cuda|cpu, --photos N (20), --batch N (16), --weights DIR (weights),
--classifier-dir DIR (default: SpeciesNet from the kagglehub cache, as measure_vanam.py),
--images DIR (repeatable), --out DIR (device_check_out), --skip-cpu.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(1, str(HERE))


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def find_photos(dirs: list[Path], n: int) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for d in dirs:
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            if p.suffix.lower() in (".jpg", ".jpeg", ".png") and p.name not in seen:
                seen.add(p.name)
                out.append(str(p))
                if len(out) >= n:
                    return out
    return out


SPECIESNET_HANDLE = "google/speciesnet/pyTorch/v4.0.3b/1"   # same as measure_vanam.py


def speciesnet_dir() -> Path:
    """SpeciesNet v4.0.3b from the kagglehub cache (no download if it is already there)."""
    cached = (Path.home() / ".cache" / "kagglehub" / "models" /
              Path(*SPECIESNET_HANDLE.split("/")))
    if cached.is_dir():
        return cached
    try:
        import kagglehub  # noqa: PLC0415
    except ImportError:
        sys.exit(f"STOP: SpeciesNet not found at {cached}. Pass --classifier-dir DIR.")
    return Path(kagglehub.model_download(SPECIESNET_HANDLE))


def sync(device: str) -> None:
    import torch  # noqa: PLC0415
    if device == "cuda":
        torch.cuda.synchronize()


def timed(fn, device: str):
    sync(device)
    t = time.perf_counter()
    res = fn()
    sync(device)
    return res, time.perf_counter() - t


def weights_device(module) -> str:
    try:
        return str(next(module.parameters()).device)
    except Exception as e:  # noqa: BLE001
        return f"unknown ({e})"


def env_info() -> dict:
    import torch  # noqa: PLC0415
    info = {
        "python": sys.version.split()[0], "platform": platform.platform(),
        "torch": torch.__version__, "torch_cuda_build": torch.version.cuda,
        "cuda_available": torch.cuda.is_available(),
        "torch_threads": torch.get_num_threads(), "logical_cpus": os.cpu_count(),
        "mkldnn": bool(torch.backends.mkldnn.is_available()),
    }
    if torch.cuda.is_available():
        info["gpu"] = torch.cuda.get_device_name(0)
        info["gpu_memory_gb"] = round(torch.cuda.get_device_properties(0).total_memory / 1e9, 1)
    return info


def compare(base: list, other: list) -> dict:
    same, diffs, n = 0, [], 0
    for a, b in zip(base, other, strict=True):
        if a.error or b.error or not a.top_k or not b.top_k:
            continue
        n += 1
        same += a.top_k[0].label == b.top_k[0].label
        diffs.append(abs(a.top_k[0].score - b.top_k[0].score))
    return {"crops_compared": n, "same_top1_share": round(same / n, 4) if n else None,
            "max_top1_score_change": round(max(diffs), 6) if diffs else None}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    ap.add_argument("--photos", type=int, default=20)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--weights", default="weights")
    ap.add_argument("--classifier-dir")
    ap.add_argument("--images", action="append")
    ap.add_argument("--out", default="device_check_out")
    ap.add_argument("--skip-cpu", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    import torch  # noqa: PLC0415

    from vanam.models.api import ClassInput  # noqa: PLC0415
    from vanam.models.stock import StockClassifier, StockDetector  # noqa: PLC0415

    res: dict = {"setup": env_info()}
    log(f"Setup: {json.dumps(res['setup'])}")

    det_w = Path(args.weights) / "MDV6-apa-rtdetr-e.pth"
    if not det_w.is_file():
        sys.exit(f"STOP: {det_w} not found. Run from the repo folder, or pass --weights DIR.")
    if args.classifier_dir:
        cls_dir = Path(args.classifier_dir)
    else:
        cls_dir = speciesnet_dir()
    img_dirs = [Path(p) for p in (args.images or [
        "research_out/images", "measure_out_cuda_full/images", "measure_out/images"])]
    photos = find_photos(img_dirs, args.photos + 1)
    if len(photos) < 2:
        sys.exit("STOP: no photos found. Pass --images DIR (a folder of camera-trap JPEGs).")
    warm, photos = photos[0], photos[1:]
    res["photos"] = len(photos)

    # --- detector -------------------------------------------------------------------
    det = StockDetector(det_w, device=args.device)
    dev = det.device
    res["detector"] = {"device_asked": args.device, "device_used": dev,
                       "weights_on": weights_device(det._model)}
    log(f"Detector on {dev}; weights on {res['detector']['weights_on']}")
    det.detect([warm])
    per = []
    dets = {}
    for p in photos:
        [r], s = timed(lambda p=p: det.detect([p]), dev)
        per.append(s)
        dets[p] = r
    _, s_all = timed(lambda: det.detect(photos), dev)
    res["detector"].update({
        "s_per_photo_one_by_one_median": round(statistics.median(per), 4),
        "s_per_photo_batched": round(s_all / len(photos), 4)})
    log(f"Detector: {res['detector']}")

    items = [ClassInput(p, (d.x, d.y, d.w, d.h)) for p, r in dets.items()
             for d in r.detections if d.category == "animal" and d.conf >= 0.10]
    if not items:
        log("No animal boxes at 0.10 in these photos; using the whole photo as one crop each")
        items = [ClassInput(p, None) for p in photos]
    res["crops"] = len(items)
    del det
    if dev == "cuda":
        torch.cuda.empty_cache()

    # --- classifier -----------------------------------------------------------------
    runs = [("a_one_by_one", None, False), ("b_batched", args.batch, False)]
    if dev == "cuda":
        runs.append(("c_batched_fp16", args.batch, True))
    results: dict = {}
    res["classifier"] = {}
    for name, batch, fp16 in runs:
        sc = StockClassifier(cls_dir, device=args.device, batch_size=batch, fp16=fp16)
        row = {"device_used": sc.device, "weights_on": weights_device(sc._model.model),
               "model_type": sc._model.model_info.type_, "batch": batch, "fp16": sc.fp16,
               "version": sc.info().version}
        sc.classify(items[:2])                                    # warm-up
        r, s = timed(lambda sc=sc: sc.classify(items), sc.device)
        row["s_per_crop"] = round(s / len(items), 4)
        row["errors"] = sum(1 for x in r if x.error)
        results[name] = r
        if name != "a_one_by_one":
            row.update(compare(results["a_one_by_one"], r))
        res["classifier"][name] = row
        log(f"Classifier {name}: {row}")
        del sc
        if dev == "cuda":
            torch.cuda.empty_cache()
    a = res["classifier"]["a_one_by_one"]["s_per_crop"]
    for row in res["classifier"].values():
        row["speedup_vs_a"] = round(a / row["s_per_crop"], 2) if row["s_per_crop"] else None

    # --- CPU detector check -----------------------------------------------------------
    if not args.skip_cpu:
        cpu = {}
        det = StockDetector(det_w, device="cpu")
        default_threads = torch.get_num_threads()
        for threads in sorted({default_threads, os.cpu_count() or default_threads}):
            torch.set_num_threads(threads)
            det.detect([warm])
            times = [timed(lambda p=p: det.detect([p]), "cpu")[1] for p in photos[:3]]
            cpu[f"threads_{threads}"] = round(statistics.median(times), 3)
            log(f"CPU detector, {threads} threads: {cpu[f'threads_{threads}']} s per photo")
        torch.set_num_threads(default_threads)
        res["cpu_detector_s_per_photo"] = cpu

    (out / "results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    md = ["# Vanam device check", "", "Every number is measured on this machine.", "",
          "## Setup", "", *[f"- {k}: {v}" for k, v in res["setup"].items()], "",
          f"Photos: {res['photos']}. Animal crops: {res['crops']}.", "",
          "## Detector", "", *[f"- {k}: {v}" for k, v in res["detector"].items()], "",
          "## Classifier", "",
          "| path | device | weights on | batch | fp16 | s per crop | speed-up | same top-1 "
          "| max top-1 change | errors |", "|---|---|---|---|---|---|---|---|---|---|"]
    for name, r in res["classifier"].items():
        md.append(f"| {name} | {r['device_used']} | {r['weights_on']} | {r['batch']} | "
                  f"{r['fp16']} | {r['s_per_crop']} | {r['speedup_vs_a']}x | "
                  f"{r.get('same_top1_share', '-')} | {r.get('max_top1_score_change', '-')} "
                  f"| {r['errors']} |")
    if "cpu_detector_s_per_photo" in res:
        md += ["", "## CPU detector (s per photo, median of 3)", "",
               *[f"- {k}: {v}" for k, v in res["cpu_detector_s_per_photo"].items()]]
    (out / "results.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
