# Species evaluation set (India)

A labelled set of openly licensed wildlife photos for evaluating the species model on Indian
camera-trap species. Only the manifest is committed; the images are **not** (they live outside
the repo, default `D:\vanam-eval-data\images`, and `.gitignore` blocks image files under `eval/`).

- `SPECIES_PRIORITY.md` - which species matter most and why (work down this list).
- `EXCLUDED.csv` - `file, species_slug, reason, note`: rows judged not a fair test of their label
  (one reviewer, thumbnails only; reason codes not_the_animal, dead_animal, tiny_or_partial, mislabelled,
  duplicate_or_leak, person_visible, not_empty, other). Not applied unless `vanam eval --exclude` is
  given; MANIFEST.csv and the images are never edited. See docs/MODEL_EVAL.md, "After removing bad rows".
- `MANIFEST.csv` - one row per image: `file, species_label, species_slug, scientific_name,
  source, source_url, author, licence, source_type, country, split, sha256, width, height,
  image_url`. `source_url` is the record page (GBIF occurrence / LILA dataset page);
  `image_url` is the direct download.
- `ATTRIBUTION.md` - author, licence and source link per image, generated from the manifest.

## The test split is LOCKED

Rows with `split=test` must **never** be used to choose thresholds, prompts, class mappings or
any other setting. Use `split=tune` for that; report final numbers once on `test`. Splits are
deterministic and leak-free: whole groups go to one side, per species and source type
(field photos: same author + same date; camera traps: same camera site), so near-duplicates and
frames of one sequence never straddle the split (one frame per sequence is kept anyway).

## Caveats (read before trusting a number)

- `source_type=camera_trap` frames come from LILA's *WCS Camera Traps* and were shot in
  Indonesia, Laos, Kenya, Madagascar and Bolivia, not India. They are the same species (or close
  relatives, e.g. Sumatran tiger/elephant, Sunda muntjac) but with different backgrounds.
- `source_type=field_photo` are human photos of Indian animals (GBIF / iNaturalist research
  grade, India), often daylight, well framed, unlike night infrared trap frames. Do not compare
  accuracy on them with real trap accuracy.
- The `Empty (no animal)` frames are WCS Indonesia/Laos frames labelled empty at sequence level;
  a few may hold an animal the labellers missed.
- Labels are community / WCS labels, not independently re-verified.
- Domestic classes come from African/Madagascan/Indonesian traps; `domestic_goat` is Kenyan
  herded goats. No openly licensed labelled `vehicle` images were found.

## Re-download

```
python scripts/fetch_eval_data.py            # fetch what is missing under D:\vanam-eval-data\images
python scripts/fetch_eval_data.py --root X --only tiger,gaur --verify
```

It reads `MANIFEST.csv`, skips files that already exist (so it is an offline no-op when the set is
complete), and re-encodes downloads exactly as the builder did (max 1280 px long edge, JPEG q88).
A sha256 mismatch after re-download is reported as a warning (resizing can differ between Pillow
versions); hosts used (GCP LILA bucket, iNaturalist open-data S3) are stable.

## Rebuild / extend

`python scripts/build_eval_manifest.py [--only slug,...] [--per-species 50]` selects images,
downloads them, and rewrites the manifest; `python scripts/make_eval_attribution.py` regenerates
`ATTRIBUTION.md` and prints per-species counts. Validation lives in `scripts/eval_data.py`
(licence whitelist: CC0, CC-BY, CC-BY-SA, PD, CDLA-Permissive; required columns; split values;
unique sha256) with tests in `tests/unit/test_eval_manifest.py`.

## Not available (no openly licensed labelled images found)

`human` (the WCS bucket withholds its human frames, which is the right call for privacy; no
permissive human class was added), `vehicle`, `honey_badger` (India records on GBIF are
NC-licensed or museum specimens), and very few `indian_pangolin`, `asiatic_black_bear`,
`four_horned_antelope`, `rusty_spotted_cat` images (see counts in `MANIFEST.csv`). Field photos
were not screened for bystanders; iNaturalist research-grade observations are of the animal.
