# Measuring Vanam's speed and accuracy (stock models)

`scripts/measure_vanam.py` times the current stock pipeline (MegaDetector MDV6-apa-rtdetr-e +
SpeciesNet v4.0.3b) and a set of candidate speedups on the same labelled public sample, and
writes one results table. Nothing in the pipeline changes; this only measures.

## Run it (Windows, PowerShell, from the repo folder)

One-time setup (needs internet; downloads about 2 GB of models and 0.3 GB of photos later):

```
winget install astral-sh.uv
git fetch origin
git checkout measure-speedups
uv sync --extra stock
```

First a quick check (40 bursts), then the full run (150 bursts). The full run reuses
everything the quick run already did. It runs on the CPU, like a field laptop, and can take
an hour or two; leave it running. If it stops, run the same command again and it resumes.

```
uv run --extra stock --with kagglehub python scripts/measure_vanam.py --quick
uv run --extra stock --with kagglehub python scripts/measure_vanam.py
```

Send back `measure_out\results.md`.

## What it compares

All on the same images, scored per event (one camera burst), because that is how Vanam's
review queue works:

| Policy | What changes |
|---|---|
| A. Baseline | Current Vanam path: E detector at 640 px on every frame, classify every animal box >= 0.1 |
| B. Detector swaps | E at 480 px, E with int8 dynamic quantisation, small C detector at 640 and 480 px |
| C. Early stop | Stop scanning a burst once a frame has an animal >= 0.5. The empty / not-empty decision is provably the same as a full scan; only person/vehicle flags on later frames and species evidence can change |
| D. Best crops only | Classify only the 1 or 2 most confident animal boxes per burst. D-1 vs A also shows how much voting across the burst helps species accuracy |
| E. Cascade | Small detector on every frame; the big detector only runs where the small one sees something (thresholds 0.02, 0.05, 0.10) |
| F, G. Mixes | Early stop + best 2 crops + batch 8, without and with the cascade |

Metrics: total seconds, seconds per image, speed-up vs A, empty-event recall (how many empty
bursts would be archived), animal-event miss rate (must not rise), species accuracy.

## Limits, stated up front

- The sample is LILA Caltech Camera Traps (south-west USA). Read the results as relative
  changes, not as accuracy on Indian camera traps. Phase 0 still needs local data.
- Policy totals add up measured per-image and per-crop times. Batch-8 factors are measured
  on a 64-item subset. Crops overlapping an already classified crop on the same frame
  (IoU >= 0.9) reuse its result to save time; their time is still counted.
- The event label sums detector score x classifier score across crops. That approximates
  Vanam's fusion step and is applied the same way to every policy.
- The C detector (MDV6-apa-rtdetr-c) is fetched from the same Zenodo record; if that file is
  not there, the small-detector and cascade rows are skipped and the table says so.

## Burst fusion, abstain and a small head (`scripts/research_eval.py`)

A second script tests three accuracy ideas from the December research on about 300 labelled
animal bursts, using Vanam's own StockDetector and SpeciesNet crop rule:

```
git fetch origin
git checkout vanam-speedups
.venv\Scripts\python scripts\research_eval.py --device cuda
```

Run it with the project's own `.venv` Python. On the laptop, `uv run` replaced the CUDA build
of torch with a CPU one; if that happens, reinstall the CUDA build before running.

It reuses the weights in `weights\` and copies photos already downloaded into
`measure_out_cuda_full\images` or `measure_out\images`. Send back `research_out\results.md`.

| Part | What it measures |
|---|---|
| A. Fusion rules | fuse_v1 (today) against fuse_v2 (D-058, the exact app code), with all crops, best 2 and best 1, and fuse_v2 on full probabilities to show what storing only the top 5 costs |
| B. Temperature and abstain | fuse_v2 temperature fitted on training locations; calibration error and accuracy when unsure bursts go to a person, on held-out locations |
| C. Small head | Logistic regression on SpeciesNet's own pre-logit features (saved in `research_out\features`), against SpeciesNet's own label on the same held-out bursts |
| D. Label budget | The head with 10%, 25%, 50% and 100% of the training bursts |

Fitting and testing never share a camera location. `--analyse-only` reruns the analysis
from the saved features; `--selftest` checks the analysis code on synthetic data with no
weights.

Result of the first real run (11 Dec 2026, 300 Caltech bursts, laptop GPU): fuse_v1 on the
best crop of each burst was best (44.0% against 36.7% for all crops); fuse_v2 lost (27.7%);
abstaining gave no useful trade; a small head on SpeciesNet's features reached 50.3% on 17
classes. Details and the settings to use are in D-059.
