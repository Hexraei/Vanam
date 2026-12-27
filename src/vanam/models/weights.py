"""Where the stock model weights live, how to tell they are intact, and how to fetch them.

The weights folder is per user, outside every project and outside the repo (D-170):
VANAM_WEIGHTS_DIR, else %LOCALAPPDATA%\\vanam\\weights on Windows, else
~/.local/share/vanam/weights (XDG_DATA_HOME respected). Both files are pinned by sha256.
Fetching is the only step that needs a network; the app itself stays offline.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import threading
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

DETECTOR_FILE = "MDV6-apa-rtdetr-e.pth"
DETECTOR_URL = "https://zenodo.org/records/15398270/files/MDV6-apa-rtdetr-e.pth?download=1"
DETECTOR_SHA256 = "8017129225455be75998195453282f1984aa1c46ebb77b05dd7db97f1bf79117"

CLASSIFIER_DIR = "speciesnet"
CLASSIFIER_FILE = "full_image_88545560_22x8_v12_epoch_00153.pt"
CLASSIFIER_SHA256 = "da4a3010e5d47cecd7db4936ddccd7f444ca6024df8e5bbe9cdd624c92277f7f"
CLASSIFIER_KAGGLE = "google/speciesnet/pyTorch/v4.0.3b/1"
CLASSIFIER_SIDE_FILES = (
    "info.json", "full_image_88545560_22x8_v12_epoch_00153.labels.20260609.txt",
    "taxonomy_release.20260609.txt", "geofence_release.20260609.json")

CHUNK = 16 << 20
FETCH_COMMAND = "vanam models fetch"


class WeightsError(Exception):
    pass


def weights_dir() -> Path:
    env = os.environ.get("VANAM_WEIGHTS_DIR")
    if env:
        return Path(env)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "vanam" / "weights"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "vanam" / "weights"


def default_detector_path() -> Path:
    return weights_dir() / DETECTOR_FILE


def default_classifier_dir() -> Path:
    return weights_dir() / CLASSIFIER_DIR


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


@dataclass(frozen=True)
class WeightState:
    name: str
    path: Path
    present: bool
    verified: bool
    detail: str


def detector_state(path: Path | None = None, *, verify: bool = True) -> WeightState:
    path = path or default_detector_path()
    if not path.is_file():
        return WeightState("MegaDetector MDV6-apa-rtdetr-e", path, False, False, "missing")
    if not verify:
        return WeightState("MegaDetector MDV6-apa-rtdetr-e", path, True, False, "not checked")
    ok = sha256_file(path) == DETECTOR_SHA256
    return WeightState("MegaDetector MDV6-apa-rtdetr-e", path, True, ok,
                       "sha256 ok" if ok else "sha256 does not match the pinned value")


def classifier_state(path: Path | None = None, *, verify: bool = True) -> WeightState:
    path = path or default_classifier_dir()
    name = "SpeciesNet 4.0.3b classifier"
    if not path.is_dir():
        return WeightState(name, path, False, False, "missing")
    missing = [f for f in (CLASSIFIER_FILE, *CLASSIFIER_SIDE_FILES) if not (path / f).is_file()]
    if missing:
        return WeightState(name, path, False, False, "incomplete: missing " + ", ".join(missing))
    if not verify:
        return WeightState(name, path, True, False, "not checked")
    ok = sha256_file(path / CLASSIFIER_FILE) == CLASSIFIER_SHA256
    return WeightState(name, path, True, ok,
                       "sha256 ok" if ok else "sha256 does not match the pinned value")


def missing_message(detector: Path, classifier: Path, *, need_detector: bool = True,
                    need_classifier: bool = True) -> str | None:
    """Plain-ASCII text naming what is missing and the command that fixes it, or None."""
    gone = []
    if need_detector and not detector.is_file():
        gone.append(f"the detector weights {detector}")
    if need_classifier and not classifier_state(classifier, verify=False).present:
        gone.append(f"the species classifier folder {classifier}")
    if not gone:
        return None
    return ("The real models are not installed: missing " + " and ".join(gone)
            + f". Run '{FETCH_COMMAND}' once (needs internet), then try again. "
            "To use fake test models instead, set detector and classifier to \"mock\" in "
            "vanam.toml.")


class Transport(Protocol):
    def size(self, url: str) -> int | None: ...

    def read(self, url: str, start: int, end: int) -> bytes: ...


class UrlTransport:
    """HTTP range requests with the standard library."""

    def size(self, url: str) -> int | None:
        req = urllib.request.Request(url, headers={"Range": "bytes=0-0"})
        with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310
            if r.status != 206:
                return None
            return int(r.headers["Content-Range"].rsplit("/", 1)[1])

    def read(self, url: str, start: int, end: int) -> bytes:
        req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}"})
        with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310
            data = r.read()
        if len(data) != end - start + 1:
            raise OSError(f"short read at {start}: got {len(data)} bytes")
        return data


def download_ranged(url: str, dest: Path, expected_sha256: str, *,
                    transport: Transport | None = None, workers: int = 8,
                    chunk: int = CHUNK, retries: int = 4,
                    progress: Callable[[int, int], None] | None = None) -> None:
    """Fetch url to dest in parallel ranges, resuming a half-finished earlier attempt, and
    keep dest only if its sha256 matches. A wrong file is deleted, never kept."""
    transport = transport or UrlTransport()
    size = transport.size(url)
    if size is None:
        raise WeightsError(f"{url} does not support range requests; download it by hand")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    state = dest.with_name(dest.name + ".part.json")
    count = (size + chunk - 1) // chunk
    done: set[int] = set()
    if part.is_file() and state.is_file():
        try:
            saved = json.loads(state.read_text(encoding="utf-8"))
            if saved.get("size") == size and saved.get("chunk") == chunk:
                done = set(saved["done"])
        except (ValueError, KeyError):
            done = set()
    if not part.is_file() or not done:
        with open(part, "wb") as f:
            f.truncate(size)
        done = set()
    todo = [i for i in range(count) if i not in done]
    fh = open(part, "r+b")
    lock = threading.Lock()
    fetched = sum(min(chunk, size - i * chunk) for i in done)

    def save() -> None:
        state.write_text(json.dumps({"size": size, "chunk": chunk, "done": sorted(done)}),
                         encoding="utf-8")

    def work(i: int) -> None:
        nonlocal fetched
        start, end = i * chunk, min(size, (i + 1) * chunk) - 1
        for attempt in range(retries + 1):
            try:
                data = transport.read(url, start, end)
                break
            except OSError:
                if attempt == retries:
                    raise
        with lock:
            fh.seek(start)
            fh.write(data)
            done.add(i)
            fetched += len(data)
            if len(done) % 8 == 0:
                fh.flush()
                save()
            if progress:
                progress(fetched, size)

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(work, todo))
    finally:
        fh.flush()
        fh.close()
        save()
    if sha256_file(part) != expected_sha256:
        part.unlink()
        state.unlink(missing_ok=True)
        raise WeightsError(f"{dest.name} downloaded but its sha256 does not match the pinned "
                           "value; it was deleted. Try again.")
    os.replace(part, dest)
    state.unlink(missing_ok=True)


def kaggle_download(handle: str) -> Path:
    try:
        import kagglehub  # noqa: PLC0415
    except ImportError as e:
        raise WeightsError("kagglehub is not installed. Install the stock extras: "
                           "uv sync --extra stock") from e
    return Path(kagglehub.model_download(handle))


def fetch_detector(dest_dir: Path, *, transport: Transport | None = None,
                   progress: Callable[[int, int], None] | None = None) -> Path:
    target = dest_dir / DETECTOR_FILE
    if detector_state(target).verified:
        return target
    download_ranged(DETECTOR_URL, target, DETECTOR_SHA256, transport=transport,
                    progress=progress)
    return target


def fetch_classifier(dest_dir: Path, *,
                     downloader: Callable[[str], Path] = kaggle_download) -> Path:
    target = dest_dir / CLASSIFIER_DIR
    if classifier_state(target).verified:
        return target
    source = downloader(CLASSIFIER_KAGGLE)
    if sha256_file(source / CLASSIFIER_FILE) != CLASSIFIER_SHA256:
        raise WeightsError("the downloaded SpeciesNet classifier does not match the pinned "
                           "sha256; it was not installed")
    staging = target.with_name(target.name + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    for f in (CLASSIFIER_FILE, *CLASSIFIER_SIDE_FILES):
        if not (source / f).is_file():
            shutil.rmtree(staging, ignore_errors=True)
            raise WeightsError(f"the downloaded SpeciesNet folder has no {f}")
        shutil.copy2(source / f, staging / f)
    shutil.rmtree(target, ignore_errors=True)
    staging.rename(target)
    return target
