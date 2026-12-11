"""Measure Vanam's stock pipeline and candidate speedups on a public labelled sample.

One command, run on a laptop (CPU by default, which is what field laptops have):

    uv run --extra stock --with kagglehub python scripts/measure_vanam.py

It does five things, and every step resumes if you stop it and run it again:

1. Downloads the weights Vanam uses: MegaDetector MDV6-apa-rtdetr-e (Zenodo, sha256 checked)
   and SpeciesNet v4.0.3b (Kaggle). It also tries the smaller MDV6-apa-rtdetr-c from the
   same Zenodo record; if that file is not there, the small-detector tests are skipped.
2. Downloads a labelled public sample from LILA Caltech Camera Traps: whole camera-trap
   sequences (bursts), half empty and half with one animal species.
3. Runs each detector setting on every frame and each species crop once, timing every item.
4. Scores pipeline policies at the event (sequence) level, which is how Vanam reviews:
   empty-event recall, animal-event misses, species accuracy, and total seconds.
5. Writes measure_out/results.md (send this back) plus raw caches.

Honesty rules built in:
- Every time is measured on this machine. Policy times are sums of measured per-image and
  per-crop times; the batching factors are measured on a 64-item subset and say so.
- The sample is US wildlife (Caltech, south-west USA), not Indian forest data. Use the
  numbers as relative speed and accuracy changes, not as accuracy on Indian cameras.
- The event species label uses summed (detector score x classifier score) across crops,
  an approximation of Vanam's fusion step, applied the same way to every policy.
- Crops whose box overlaps a crop already classified on the same frame (IoU >= 0.9) reuse
  that classification instead of running SpeciesNet again (saves an hour); their time is
  still counted at the measured mean seconds per crop.

Options: --seqs N (default 150), --quick (40 sequences, for a first check),
--out DIR, --weights DIR, --threads N, --skip-small, --labels-zip PATH, --image-base URL.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import platform
import random
import statistics
import sys
import time
import urllib.request
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ZENODO = "https://zenodo.org/records/15398270/files/{name}?download=1"
MDV6_E_SHA = "8017129225455be75998195453282f1984aa1c46ebb77b05dd7db97f1bf79117"
SPECIESNET_HANDLE = "google/speciesnet/pyTorch/v4.0.3b/1"
LABEL_URLS = [
    "https://storage.googleapis.com/public-datasets-lila/caltechcameratraps/labels/"
    "caltech_camera_traps.json.zip",
    "https://lilablobssc.blob.core.windows.net/caltechcameratraps/labels/"
    "caltech_camera_traps.json.zip",
]
IMAGE_BASES = [
    "https://storage.googleapis.com/public-datasets-lila/caltech-unzipped/cct_images/",
    "https://lilablobssc.blob.core.windows.net/caltech-unzipped/cct_images/",
]

# Vanam's own development thresholds (src/vanam/config.py defaults), used unchanged.
EMPTY_MAX_CONF = 0.10      # [archive] empty_max_conf
CLASSIFY_MIN_CONF = 0.10   # [model] classify_min_conf
STOP_CONF = 0.50           # early-stop: an animal this sure settles "not empty"
CASCADE_LOW = (0.02, 0.05, 0.10)

# Caltech label -> (SpeciesNet taxonomy field, accepted values). Label string format:
# "uuid;class;order;family;genus;species;common name". Matching is at the rank the
# Caltech label actually gives (for example "rodent" only needs order Rodentia).
FIELD = {"class": 1, "order": 2, "family": 3, "genus": 4, "species": 5}
CCT_TAXON = {
    "bobcat": ("genus", {"lynx"}),
    "opossum": ("family", {"didelphidae"}),
    "coyote": ("species", {"latrans"}),
    "raccoon": ("genus", {"procyon"}),
    "bird": ("class", {"aves"}),
    "dog": ("species", {"familiaris"}),
    "cat": ("species", {"catus"}),
    "squirrel": ("family", {"sciuridae"}),
    "rabbit": ("family", {"leporidae"}),
    "skunk": ("family", {"mephitidae"}),
    "rodent": ("order", {"rodentia"}),
    "deer": ("family", {"cervidae"}),
    "badger": ("genus", {"taxidea"}),
    "fox": ("genus", {"vulpes", "urocyon"}),
    "mountain_lion": ("genus", {"puma"}),
    "pig": ("family", {"suidae"}),
    "cow": ("genus", {"bos"}),
    "insect": ("class", {"insecta"}),
    "lizard": ("order", {"squamata"}),
    "bat": ("order", {"chiroptera"}),
}


# --------------------------------------------------------------------------- utilities

def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def fetch(url: str, dest: Path, *, quiet: bool = False) -> bool:
    """Download url to dest (via a .part file). False on any HTTP or network error."""
    if dest.exists() and dest.stat().st_size > 0:
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "vanam-measure/1"})
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done, last = 0, time.time()
            while chunk := r.read(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if not quiet and total and time.time() - last > 5:
                    log(f"  {dest.name}: {done / total:.0%} of {total / 1e6:.0f} MB")
                    last = time.time()
        part.replace(dest)
        return True
    except Exception as e:  # noqa: BLE001
        if not quiet:
            log(f"  could not download {url}: {e}")
        part.unlink(missing_ok=True)
        return False


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def iou(a, b) -> float:
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw = max(0.0, min(ax2, bx2) - max(a[0], b[0]))
    ih = max(0.0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def load_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(path)


# --------------------------------------------------------------------------- weights

def get_weights(wdir: Path, skip_small: bool) -> dict:
    wdir.mkdir(parents=True, exist_ok=True)
    out: dict = {}
    e = wdir / "MDV6-apa-rtdetr-e.pth"
    log("Weights: MegaDetector MDV6-apa-rtdetr-e (about 1.2 GB, once)")
    if not fetch(ZENODO.format(name=e.name), e):
        sys.exit("STOP: could not download MDV6-apa-rtdetr-e from zenodo.org.")
    got = sha256(e)
    if got != MDV6_E_SHA:
        sys.exit(f"STOP: MDV6-apa-rtdetr-e sha256 is {got}, expected {MDV6_E_SHA}. "
                 "Delete the file and run again.")
    out["E"] = e
    if not skip_small:
        c = wdir / "MDV6-apa-rtdetr-c.pth"
        log("Weights: MegaDetector MDV6-apa-rtdetr-c (small variant, optional)")
        if fetch(ZENODO.format(name=c.name), c):
            out["C"] = c
            out["C_sha"] = sha256(c)
        else:
            log("  small detector not available; small-detector tests will be skipped")
    log("Weights: SpeciesNet v4.0.3b via kagglehub")
    try:
        import kagglehub  # noqa: PLC0415
        out["S"] = Path(kagglehub.model_download(SPECIESNET_HANDLE))
    except Exception as e2:  # noqa: BLE001
        sys.exit(f"STOP: SpeciesNet download failed ({e2}). Run with: "
                 "uv run --extra stock --with kagglehub python scripts/measure_vanam.py")
    return out


# --------------------------------------------------------------------------- sample

def build_sample(out: Path, n_seqs: int, labels_zip: str | None, image_base: str | None):
    """Pick whole sequences: half all-empty, half one animal species. Returns sequences."""
    sample_file = out / "sample.json"
    if sample_file.exists():
        sample = json.loads(sample_file.read_text(encoding="utf-8"))
        if sample["n_seqs_requested"] == n_seqs:
            return sample
    zpath = Path(labels_zip) if labels_zip else out / "caltech_camera_traps.json.zip"
    if not labels_zip:
        log("Sample: downloading Caltech Camera Traps labels from LILA")
        if not any(fetch(u, zpath) for u in LABEL_URLS):
            sys.exit("STOP: could not download the LILA labels. Pass --labels-zip PATH.")
    with zipfile.ZipFile(zpath) as z:
        name = max((i for i in z.infolist() if i.filename.endswith(".json")),
                   key=lambda i: i.file_size).filename  # the full image list, not bboxes
        meta = json.load(io.TextIOWrapper(z.open(name), encoding="utf-8"))
    cats = {c["id"]: c["name"] for c in meta["categories"]}
    labels: dict[str, set] = defaultdict(set)
    for a in meta["annotations"]:
        labels[a["image_id"]].add(cats[a["category_id"]])
    seqs: dict[str, list] = defaultdict(list)
    for im in meta["images"]:
        if "seq_id" in im:
            seqs[im["seq_id"]].append(im)
    empty, animal = [], []
    for sid, ims in seqs.items():
        if len(ims) != ims[0].get("seq_num_frames", len(ims)) or len(ims) > 10:
            continue
        names = set().union(*(labels.get(i["id"], set()) for i in ims))
        if names == {"empty"}:
            empty.append(sid)
        elif len(names) == 1 and next(iter(names)) in CCT_TAXON:
            animal.append(sid)
    rng = random.Random(0)
    rng.shuffle(empty)
    rng.shuffle(animal)
    half = n_seqs // 2
    chosen = [(s, "empty") for s in empty[:half]] + [(s, None) for s in animal[:n_seqs - half]]
    result = []
    for sid, lab in chosen:
        ims = sorted(seqs[sid], key=lambda i: i.get("frame_num", 0))
        label = lab or next(iter(set().union(*(labels[i["id"]] for i in ims))))
        result.append({"seq": sid, "label": label, "location": str(ims[0].get("location")),
                       "frames": [i["file_name"] for i in ims]})
    bases = [image_base] if image_base else IMAGE_BASES
    img_dir = out / "images"
    files = [f for s in result for f in s["frames"]]
    log(f"Sample: downloading {len(files)} images from {len(result)} sequences")

    def get(fname: str) -> bool:
        dest = img_dir / fname.replace("/", "_")
        return any(fetch(b + fname, dest, quiet=True) for b in bases)

    with ThreadPoolExecutor(8) as pool:
        ok = list(pool.map(get, files))
    if sum(ok) < 0.9 * len(files):
        sys.exit(f"STOP: only {sum(ok)} of {len(files)} images downloaded. "
                 "Check the network or pass --image-base URL.")
    for s in result:
        s["frames"] = [str(img_dir / f.replace("/", "_")) for f in s["frames"]
                       if (img_dir / f.replace("/", "_")).exists()]
    result = [s for s in result if s["frames"]]
    sample = {"n_seqs_requested": n_seqs, "sequences": result}
    save_json(sample_file, sample)
    return sample


# --------------------------------------------------------------------------- detector

def load_mdv6(weights: Path, variant: str):
    """Same loader as vanam.models.stock._load_megadetector, with the variant selectable."""
    import importlib.util  # noqa: PLC0415

    import torch  # noqa: PLC0415
    import torch.nn as nn  # noqa: PLC0415

    spec = importlib.util.find_spec("PytorchWildlife")
    if spec is None or spec.origin is None:
        sys.exit("STOP: PytorchWildlife missing. Run: uv sync --extra stock")
    subtree = Path(spec.origin).parent / "models" / "detection" / "rtdetr_apache"
    config = subtree / "rtdetrv2_pytorch" / "configs" / "rtdetrv2" / (
        "rtdetrv2_r101vd_6x_megadetector.yml" if variant == "E"
        else "rtdetrv2_r18vd_120e_megadetector.yml")
    sys.path.insert(0, str(subtree))
    try:
        from rtdetrv2_pytorch.src.core import YAMLConfig  # noqa: PLC0415
    finally:
        sys.path.remove(str(subtree))
    cfg = YAMLConfig(str(config), resume=None, PResNet={"pretrained": False})
    ckpt = torch.load(str(weights), map_location="cpu", mmap=True, weights_only=False)
    state = ckpt["ema"]["module"] if "ema" in ckpt else ckpt["model"]
    cfg.model.load_state_dict(state)
    del ckpt, state

    class _Model(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.model = cfg.model.deploy()
            self.postprocessor = cfg.postprocessor.deploy()

        def forward(self, images, sizes):
            return self.postprocessor(self.model(images), sizes)

    model = _Model().eval().requires_grad_(False)
    # Allow input sizes other than 640: RT-DETRv2 caches position embeddings and anchors
    # for its eval size; with eval_spatial_size None it builds them for the actual input.
    for m in model.modules():
        if hasattr(m, "eval_spatial_size"):
            m.eval_spatial_size = None
    return model


class Det:
    """Vanam StockDetector.detect(), with input size, batch size and int8 as knobs."""

    def __init__(self, weights: Path, variant: str, size: int, int8: bool = False):
        import torch  # noqa: PLC0415
        self.model = load_mdv6(weights, variant)
        if int8:
            self.model = torch.ao.quantization.quantize_dynamic(
                self.model, {torch.nn.Linear}, dtype=torch.qint8)
        self.size = size

    def detect(self, paths: list[str]) -> list[list]:
        import torch  # noqa: PLC0415
        import torchvision.transforms as T  # noqa: PLC0415
        from PIL import Image  # noqa: PLC0415

        tf = T.Compose([T.Resize((self.size, self.size)), T.ToTensor()])
        tensors, sizes = [], []
        for p in paths:
            with Image.open(p) as im:
                sizes.append(im.size)
                tensors.append(tf(im.convert("RGB")))
        with torch.no_grad():
            labels, boxes, scores = self.model(torch.stack(tensors), torch.tensor(sizes))
        out = []
        for i, (w, h) in enumerate(sizes):
            keep = scores[i] > 0.01
            dets = []
            for lab, box, conf in zip(labels[i][keep], boxes[i][keep], scores[i][keep],
                                      strict=True):
                x1, y1, x2, y2 = (float(v) for v in box)
                x1, y1 = min(max(0.0, x1), w), min(max(0.0, y1), h)
                x2, y2 = min(max(x1, x2), w), min(max(y1, y2), h)
                if x2 - x1 <= 0 or y2 - y1 <= 0:
                    continue
                dets.append([("animal", "person", "vehicle")[int(lab)], float(conf),
                             [x1 / w, y1 / h, (x2 - x1) / w, (y2 - y1) / h]])
            out.append(dets)
        return out


def run_detector(name: str, factory, paths: list[str], out: Path) -> dict:
    """Run one detector setting on every image, batch 1, caching per-image time and dets."""
    cache_file = out / f"det_{name}.json"
    cache = load_json(cache_file, {})
    todo = [p for p in paths if p not in cache]
    if not todo:
        return cache
    log(f"Detector {name}: {len(todo)} images to go")
    try:
        det = factory()
    except Exception as e:  # noqa: BLE001
        log(f"  {name} could not load ({e}); skipped")
        return {}
    det.detect(todo[:1])  # warm-up, not timed
    for i, p in enumerate(todo, 1):
        t0 = time.perf_counter()
        try:
            dets = det.detect([p])[0]
        except Exception as e:  # noqa: BLE001
            log(f"  {name} failed on {Path(p).name}: {e}; setting skipped")
            return {}
        cache[p] = {"t": time.perf_counter() - t0, "dets": dets}
        if i % 25 == 0 or i == len(todo):
            save_json(cache_file, cache)
            mean_t = statistics.mean(v["t"] for v in cache.values())
            log(f"  {name}: {i}/{len(todo)}  {mean_t:.2f} s/img")
    del det
    return cache


def batch_speed(factory, paths: list[str], bs: int) -> tuple[float, float]:
    """Seconds per image at batch 1 and at batch bs, on the same 64 images."""
    det = factory()
    sub = paths[:64]
    det.detect(sub[:1])
    t0 = time.perf_counter()
    for p in sub:
        det.detect([p])
    t1 = (time.perf_counter() - t0) / len(sub)
    t0 = time.perf_counter()
    for i in range(0, len(sub), bs):
        det.detect(sub[i:i + bs])
    tb = (time.perf_counter() - t0) / len(sub)
    return t1, tb


# --------------------------------------------------------------------------- classifier

class Species:
    """Vanam StockClassifier.classify() for one crop, plus a batched path for timing."""

    def __init__(self, model_dir: Path):
        from speciesnet import SpeciesNetClassifier  # noqa: PLC0415
        self.m = SpeciesNetClassifier(model_name=str(model_dir), device="cpu")

    def _prep(self, path: str, box):
        from PIL import Image  # noqa: PLC0415
        from speciesnet.utils import BBox  # noqa: PLC0415
        with Image.open(path) as im:
            img = im.convert("RGB")
        if self.m.model_info.type_ == "full_image":  # Vanam D-051: crop before preprocess
            x, y, w, h = box
            W, H = img.size
            left, top = int(x * W), int(y * H)
            img = img.crop((left, top, max(left + 1, min(W, int((x + w) * W))),
                            max(top + 1, min(H, int((y + h) * H)))))
            return self.m.preprocess(img, None)
        return self.m.preprocess(img, [BBox(xmin=box[0], ymin=box[1], width=box[2],
                                            height=box[3])])

    @staticmethod
    def _parse(entry) -> list:
        if "failures" in entry:
            return []
        top = []
        for c in entry.get("classifications_list", []):
            top += list(zip(c.get("classes", []), (float(s) for s in c.get("scores", [])),
                            strict=False))
        return sorted(top, key=lambda t: -t[1])[:5]

    def classify(self, items: list[tuple[str, list]]) -> list[list]:
        crops = [self._prep(p, b) for p, b in items]
        preds = self.m.batch_predict([p for p, _ in items], crops, num_classes=5)
        return [self._parse(e) for e in preds]


# --------------------------------------------------------------------------- policies

def species_ok(label: str | None, truth: str) -> bool:
    if not label or truth not in CCT_TAXON:
        return False
    rank, ok = CCT_TAXON[truth]
    parts = [p.strip().lower() for p in label.split(";")]
    return len(parts) > FIELD[rank] and parts[FIELD[rank]] in ok


def evaluate(name, seqs, det_cache, cls_cache, crop_time, *, early_stop=False, top_k=None,
             cascade=None, det_time_scale=1.0, cls_time_scale=1.0, note=""):
    """Score one policy over all events, frame by frame in capture order.

    cascade=(small_cache, low): the small detector runs first on each frame; the big
    detector runs only where the small one scored >= low. early_stop: stop scanning an
    event once a frame has an animal >= STOP_CONF (the event is then settled as not
    empty, so the empty/not-empty decision is the same as a full scan). top_k: classify
    only the k most confident animal boxes of the event.
    """
    det_s = cls_s = 0.0
    big_runs = small_runs = n_crops = 0
    tp_empty = n_empty = miss = n_animal = sp_ok = 0
    for s in seqs:
        found, crops = [], []
        for f in s["frames"]:
            if f not in det_cache or (cascade and f not in cascade[0]):
                return None  # a setting failed part-way; do not score it
            dets = det_cache[f]["dets"]
            if cascade:
                small, low = cascade
                det_s += small[f]["t"]
                small_runs += 1
                if max((x[1] for x in small[f]["dets"]), default=0.0) < low:
                    continue  # big detector never runs on this frame
            det_s += det_cache[f]["t"] * det_time_scale
            big_runs += 1
            found += dets
            crops += [(f, x) for x in dets if x[0] == "animal" and x[1] >= CLASSIFY_MIN_CONF]
            if early_stop and any(x[0] == "animal" and x[1] >= STOP_CONF for x in dets):
                break
        crops.sort(key=lambda c: -c[1][1])
        if top_k is not None:
            crops = crops[:top_k]
        nonempty = any(x[1] >= EMPTY_MAX_CONF for x in found)
        votes: dict[str, float] = defaultdict(float)
        for f, d in crops:
            for lab, sc in lookup(cls_cache, f, d[2]) or []:
                votes[lab] += d[1] * sc
        n_crops += len(crops)
        cls_s += len(crops) * crop_time * cls_time_scale
        if s["label"] == "empty":
            n_empty += 1
            tp_empty += not nonempty
        else:
            n_animal += 1
            miss += not nonempty
            best = max(votes, key=votes.get) if votes and nonempty else None
            sp_ok += species_ok(best, s["label"])
    return {"policy": name, "det_s": det_s, "cls_s": cls_s, "total_s": det_s + cls_s,
            "big_det_runs": big_runs, "small_det_runs": small_runs, "crops": n_crops,
            "empty_recall": tp_empty / max(1, n_empty), "animal_miss": miss / max(1, n_animal),
            "species_acc": sp_ok / max(1, n_animal), "note": note}


def lookup(cls_cache, frame, box):
    for b, top in cls_cache.get(frame, []):
        if iou(b, box) >= 0.9:
            return top
    return None


def classify_needed(species, seqs, det_caches, cls_cache, cls_file) -> list[float]:
    """Classify every crop any policy needs (deduplicated at IoU >= 0.9). Returns times."""
    need = []
    for cache in det_caches:
        for s in seqs:
            for f in s["frames"]:
                for d in cache.get(f, {}).get("dets", []):
                    if d[0] == "animal" and d[1] >= CLASSIFY_MIN_CONF and \
                            lookup(cls_cache, f, d[2]) is None and \
                            not any(f == g and iou(b, d[2]) >= 0.9 for g, b in need):
                        need.append((f, d[2]))
    times = cls_cache.get("__times__", [])
    if need:
        log(f"Classifier: {len(need)} crops to go")
    for i, (f, b) in enumerate(need, 1):
        t0 = time.perf_counter()
        top = species.classify([(f, b)])[0]
        times.append(time.perf_counter() - t0)
        cls_cache.setdefault(f, []).append([b, top])
        if i % 25 == 0 or i == len(need):
            cls_cache["__times__"] = times
            save_json(cls_file, cls_cache)
            log(f"  classifier: {i}/{len(need)}  {statistics.mean(times):.2f} s/crop")
    return times


# --------------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seqs", type=int, default=150)
    ap.add_argument("--quick", action="store_true", help="40 sequences, for a first check")
    ap.add_argument("--out", default="measure_out")
    ap.add_argument("--weights", default="weights")
    ap.add_argument("--threads", type=int, default=0, help="torch CPU threads (0 = default)")
    ap.add_argument("--skip-small", action="store_true")
    ap.add_argument("--labels-zip")
    ap.add_argument("--image-base")
    a = ap.parse_args()
    n_seqs = 40 if a.quick else a.seqs

    import torch  # noqa: PLC0415
    if a.threads:
        torch.set_num_threads(a.threads)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    w = get_weights(Path(a.weights), a.skip_small)
    seqs = build_sample(out, n_seqs, a.labels_zip, a.image_base)["sequences"]
    paths = [f for s in seqs for f in s["frames"]]
    n_e = sum(s["label"] == "empty" for s in seqs)
    log(f"Sample ready: {len(seqs)} sequences ({n_e} empty), {len(paths)} images")

    det = {}
    det["E640"] = run_detector("E640", lambda: Det(w["E"], "E", 640), paths, out)
    det["E480"] = run_detector("E480", lambda: Det(w["E"], "E", 480), paths, out)
    det["E640-int8"] = run_detector("E640-int8", lambda: Det(w["E"], "E", 640, int8=True),
                                    paths, out)
    if "C" in w:
        det["C640"] = run_detector("C640", lambda: Det(w["C"], "C", 640), paths, out)
        det["C480"] = run_detector("C480", lambda: Det(w["C"], "C", 480), paths, out)
    det = {k: v for k, v in det.items() if v}
    if "E640" not in det:
        sys.exit("STOP: the baseline detector did not run; see the messages above.")

    # Fidelity check: our E640 must match Vanam's own StockDetector on a few images.
    fidelity = "not run"
    try:
        from vanam.models.stock import StockDetector  # noqa: PLC0415
        vd = StockDetector(w["E"])
        diffs = []
        for p in paths[:5]:
            r = vd.detect([p])[0]
            ours = max((x[1] for x in det["E640"][p]["dets"]), default=0.0)
            theirs = max((d.conf for d in r.detections), default=0.0)
            diffs.append(abs(ours - theirs))
        fidelity = f"max top-score difference vs Vanam StockDetector on 5 images: {max(diffs):.5f}"
        del vd
    except Exception as e:  # noqa: BLE001
        fidelity = f"could not run ({e})"
    log(f"Fidelity: {fidelity}")

    bfile = out / "batch_speed.json"
    bspeed = load_json(bfile, {})
    for k, (var, size) in {"E640": ("E", 640), "C640": ("C", 640)}.items():
        if k in det and k not in bspeed:
            log(f"Batch-8 timing for {k} on 64 images")
            try:
                bspeed[k] = batch_speed(lambda v=var, sz=size: Det(w[v], v, sz), paths, 8)
            except Exception as e:  # noqa: BLE001
                log(f"  batch timing failed: {e}")
            save_json(bfile, bspeed)

    cls_file = out / "cls_cache.json"
    cls_cache = load_json(cls_file, {})
    species = Species(w["S"])
    times = classify_needed(species, seqs, list(det.values()), cls_cache, cls_file)
    crop_t = statistics.mean(times) if times else 0.0
    cls_batch = cls_cache.get("__batch__")
    if cls_batch is None and times:
        items = [(f, b) for f, v in cls_cache.items() if f != "__times__"
                 and f != "__batch__" for b, _ in v][:64]
        if len(items) >= 16:
            t0 = time.perf_counter()
            for it in items:
                species.classify([it])
            t1 = (time.perf_counter() - t0) / len(items)
            t0 = time.perf_counter()
            for i in range(0, len(items), 8):
                species.classify(items[i:i + 8])
            tb = (time.perf_counter() - t0) / len(items)
            cls_batch = cls_cache["__batch__"] = [t1, tb]
            save_json(cls_file, cls_cache)

    # ------------------------------------------------------------------ policies
    R = []

    def add(r):
        if r:
            R.append(r)

    add(evaluate("A. Baseline: E640 on every frame, classify every animal box", seqs,
                 det["E640"], cls_cache, crop_t, note="current Vanam path"))
    for k in ("E480", "E640-int8", "C640", "C480"):
        if k in det:
            add(evaluate(f"B. Detector {k}, rest unchanged", seqs, det[k], cls_cache, crop_t))
    add(evaluate("C. E640 + stop scanning an event once an animal is >= 0.5", seqs,
                 det["E640"], cls_cache, crop_t, early_stop=True))
    for k in (1, 2):
        add(evaluate(f"D. E640 + classify only the best {k} crop(s) per event", seqs,
                     det["E640"], cls_cache, crop_t, top_k=k))
    small = det.get("C480") or det.get("C640")
    small_name = "C480" if "C480" in det else "C640"
    if small:
        for low in CASCADE_LOW:
            add(evaluate(f"E. Cascade: {small_name} first, E640 only if {small_name} >= {low}",
                         seqs, det["E640"], cls_cache, crop_t, cascade=(small, low)))
    bE = bspeed.get("E640")
    det_scale = (bE[1] / bE[0]) if bE else 1.0
    cls_scale = (cls_batch[1] / cls_batch[0]) if cls_batch else 1.0
    batch_note = "batch factors measured on a 64-item subset"
    add(evaluate("F. Mix: E640 + early stop + best 2 crops + batch 8", seqs, det["E640"],
                 cls_cache, crop_t, early_stop=True, top_k=2, det_time_scale=det_scale,
                 cls_time_scale=cls_scale, note=batch_note))
    if small:
        add(evaluate(f"G. Mix: cascade {small_name}>=0.05 + early stop + best 2 crops + batch 8",
                     seqs, det["E640"], cls_cache, crop_t, early_stop=True, top_k=2,
                     cascade=(small, 0.05), det_time_scale=det_scale,
                     cls_time_scale=cls_scale, note=batch_note + "; cascade stage unbatched"))

    base = R[0]
    for r in R:
        r["speedup"] = base["total_s"] / r["total_s"] if r["total_s"] else float("inf")
    with open(out / "results.csv", "w", encoding="utf-8") as f:
        keys = list(R[0])
        f.write(",".join(keys) + "\n")
        for r in R:
            f.write(",".join(f'"{r[k]}"' if isinstance(r[k], str) else f"{r[k]:.4f}"
                             for k in keys) + "\n")

    n_img = len(paths)
    lines = [
        "# Vanam speed and accuracy measurement",
        "",
        f"- Machine: {platform.processor() or platform.machine()}, {platform.system()} "
        f"{platform.release()}, torch {torch.__version__}, {torch.get_num_threads()} threads, CPU",
        f"- Sample: LILA Caltech Camera Traps, {len(seqs)} sequences ({n_e} empty, "
        f"{len(seqs) - n_e} with one animal species), {n_img} images. "
        "US wildlife, not Indian data.",
        f"- Weights: MDV6-apa-rtdetr-e sha256 {MDV6_E_SHA[:12]}…"
        + (f", MDV6-apa-rtdetr-c sha256 {w['C_sha'][:12]}…" if "C_sha" in w else
           ", MDV6-apa-rtdetr-c not available")
        + ", SpeciesNet v4.0.3b",
        f"- Fidelity: {fidelity}",
        f"- Classifier: {len(times)} crops run, {crop_t:.2f} s per crop"
        + (f"; batch-8 {cls_batch[1]:.2f} s per crop vs {cls_batch[0]:.2f} single" if cls_batch
           else ""),
        "- Batch-8 detector timing (64 images): " + "; ".join(
            f"{k} {v[0]:.2f} → {v[1]:.2f} s/img" for k, v in bspeed.items()),
        f"- Thresholds (Vanam defaults): empty below {EMPTY_MAX_CONF}, classify from "
        f"{CLASSIFY_MIN_CONF}, early stop at {STOP_CONF}",
        "",
        "Event = one camera burst. Empty recall: share of truly empty events the pipeline "
        "would archive (higher saves ranger time). Animal miss: share of animal events it "
        "would wrongly call empty (must not rise). Species accuracy: animal events whose "
        "top label matches the Caltech label at the rank Caltech gives.",
        "",
        "| Policy | Total s | Sec/image | Speed-up | Empty recall | Animal miss | "
        "Species acc | Crops | Note |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in R:
        lines.append(
            f"| {r['policy']} | {r['total_s']:.0f} | {r['total_s'] / n_img:.2f} | "
            f"{r['speedup']:.2f}x | {r['empty_recall']:.1%} | {r['animal_miss']:.1%} | "
            f"{r['species_acc']:.1%} | {r['crops']} | {r['note']} |")
    lines += ["", "Per-setting detector speed (batch 1): " + "; ".join(
        f"{k} {statistics.mean(v[p]['t'] for p in v):.2f} s/img" for k, v in det.items()),
        "", "All times measured on this machine. Policy totals are sums of measured "
        "per-image and per-crop times."]
    (out / "results.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    log(f"Done. Send back: {out / 'results.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
