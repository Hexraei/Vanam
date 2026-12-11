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
