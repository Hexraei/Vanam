# Model evaluation on the public labelled set (2024 photos)

Run date 2026-12-27, `vanam eval` (docs/RUNBOOK.md, "Evaluate on a labelled set"), stock MDV6-apa-rtdetr-e
plus SpeciesNet 4.0.3b, country IND, classify floor 0.1, RTX 5050 Laptop GPU (CUDA).

**What this is.** An observation on a public proxy set: 2024 photos, 39 species classes plus 300 empty
frames (eval/MANIFEST.csv, eval/ATTRIBUTION.md). The camera-trap rows (704) are WCS Camera Traps from
Indonesia, Laos, Kenya, Madagascar (plus a few from Bolivia), not India. The field photos (1320) are
daytime iNaturalist photos, mostly one animal, mostly well framed. **This is not accuracy for the owner's
cameras or for any other site**, and there is deliberately no single headline accuracy number. Licences:
CC-BY-4.0 1220, CDLA-Permissive-1.0 704, CC0-1.0 100.

**Test split.** The locked `test` split (999 photos: 849 animal, 150 empty) was run once here, in the same
pass as `tune` (1025 photos). The two variants were fixed in advance (they are the model-fixes branch's
changes); nothing was tuned on these results and no default setting was changed because of them.
`tune` and `test` are reported separately below.

**Variants.** `baseline` = crop each animal box, no country filter (the behaviour before D-180).
`fixed` = classify the whole frame and apply SpeciesNet's country filter (the new default). The two
changes were not run separately, so a gain cannot be credited to one of them.

**Outcomes.** exact = top-1 is the true species (SpeciesNet splits grey langur, muntjac and water buffalo,
so either of its labels counts). Rolled-up = top-1 is a genus, family, order or class that contains the
true species ("cervidae family" for a chital). wrong, blank (model said blank), no detection.
Rolled-up is not a species answer: most of the field-photo "exact or rolled-up" gain below is family-level
answers. Indian hare, blackbuck, Indian fox and chinkara are not SpeciesNet classes, so they can never be exact.

## Summary: animal photos (recall, with n)

| split | source | n animal photos | baseline exact | fixed exact | baseline exact or rolled-up | fixed exact or rolled-up |
|---|---|---|---|---|---|---|
| tune | camera_trap | 207 | 83 (40.1%) | 154 (74.4%) | 83 (40.1%) | 168 (81.2%) |
| tune | field_photo | 668 | 47 (7.0%) | 82 (12.3%) | 57 (8.5%) | 323 (48.4%) |
| test | camera_trap | 197 | 66 (33.5%) | 139 (70.6%) | 67 (34.0%) | 153 (77.7%) |
| test | field_photo | 652 | 33 (5.1%) | 93 (14.3%) | 39 (6.0%) | 308 (47.2%) |

Pooled over unequal species mixes; per-species rows are in the reports and the table further down.

## Empty frames (all camera-trap)

An animal false alarm is any animal detection >= 0.5. Person and vehicle are counted separately.

| split | empty frames | animal false alarm, baseline | animal false alarm, fixed | classifier then named an animal (baseline / fixed) | person >= 0.5 | vehicle >= 0.5 |
|---|---|---|---|---|---|---|
| tune | 150 | 81 (54.0%) | 81 (54.0%) | 1 / 7 | 5 | 0 |
| test | 150 | 74 (49.3%) | 74 (49.3%) | 0 / 3 | 4 | 0 |

The detector alone is identical in both variants, so the false-alarm rate is the same. I opened 10 of
them: all are truly empty forest frames (leaf litter, dark night frames, glare), not mislabelled animals.
The classifier answers "blank" for almost all of them, so a named animal is rare (see the column), but
about half of empty frames carry an animal box >= 0.5. Whether that is how MDV6-apa-rtdetr-e behaves on
dense tropical forest or an adapter issue (for example the fixed 640x640 resize without letterboxing) was
not investigated here.

## Did `fixed` beat `baseline`?

Yes, on both source types and both splits, by a wide margin on exact recall for camera traps
(tune 40.1% to 74.4%, test 33.5% to 70.6%) and on the share of photos answered with anything useful for
field photos (blank or no-detection fell from 55-58% to 14-17%). Per photo, `fixed` gained 177 camera-trap
and 549 field-photo photos that `baseline` missed (exact or rolled-up) and lost 6 and 14. Field-photo exact
recall stays low (tune 12.3%, test 14.3%). Per species (tune and test pooled, n is about 2 x 12 for camera
traps and 2 x 25 for field photos; each species has few photos per split):

| species | source | n | baseline exact | fixed exact | baseline exact or rolled-up | fixed exact or rolled-up |
|---|---|---|---|---|---|---|
| Domestic dog | camera trap | 49 | 19 | 44 | 19 | 46 |
| Domestic cattle | camera trap | 46 | 27 | 45 | 27 | 45 |
| Domestic sheep | camera trap | 44 | 11 | 24 | 11 | 24 |
| Domestic goat | camera trap | 40 | 1 | 1 | 1 | 2 |
| Asian elephant | camera trap | 25 | 11 | 16 | 11 | 17 |
| Clouded leopard | camera trap | 25 | 5 | 16 | 5 | 21 |
| Dhole | camera trap | 25 | 6 | 23 | 7 | 23 |
| Leopard | camera trap | 25 | 1 | 12 | 1 | 25 |
| Muntjac (barking deer) | camera trap | 25 | 11 | 23 | 11 | 23 |
| Sambar | camera trap | 25 | 19 | 23 | 19 | 23 |
| Striped hyena | camera trap | 25 | 11 | 18 | 11 | 23 |
| Tiger | camera trap | 25 | 21 | 24 | 21 | 24 |
| Wild boar | camera trap | 25 | 6 | 24 | 6 | 25 |
| Blackbuck | field photo | 50 | 0 | 0 | 0 | 29 |
| Bonnet macaque | field photo | 50 | 0 | 0 | 2 | 27 |
| Chinkara | field photo | 50 | 0 | 0 | 0 | 21 |
| Chital | field photo | 50 | 3 | 5 | 3 | 43 |
| Common palm civet | field photo | 50 | 0 | 3 | 0 | 6 |
| Gaur | field photo | 50 | 8 | 15 | 8 | 16 |
| Golden jackal | field photo | 50 | 1 | 2 | 2 | 33 |
| Grey junglefowl | field photo | 50 | 0 | 1 | 1 | 8 |
| Grey langur | field photo | 50 | 4 | 22 | 4 | 38 |
| Indian crested porcupine | field photo | 50 | 1 | 2 | 1 | 3 |
| Indian grey mongoose | field photo | 50 | 0 | 0 | 0 | 28 |
| Indian hare | field photo | 50 | 0 | 0 | 2 | 20 |
| Indian peafowl | field photo | 50 | 3 | 14 | 7 | 32 |
| Jungle cat | field photo | 50 | 0 | 0 | 0 | 12 |
| Nilgai | field photo | 50 | 0 | 0 | 0 | 13 |
| Red junglefowl | field photo | 50 | 7 | 19 | 7 | 32 |
| Rhesus macaque | field photo | 50 | 0 | 0 | 2 | 16 |
| Sloth bear | field photo | 50 | 0 | 0 | 0 | 29 |
| Smooth-coated otter | field photo | 50 | 0 | 0 | 0 | 35 |
| Wild water buffalo | field photo | 50 | 0 | 0 | 1 | 15 |
| Indian fox | field photo | 46 | 0 | 0 | 3 | 25 |
| Small Indian civet | field photo | 38 | 1 | 7 | 1 | 10 |
| Asian elephant | field photo | 25 | 0 | 0 | 0 | 11 |
| Dhole | field photo | 25 | 2 | 8 | 2 | 12 |
| Leopard | field photo | 25 | 2 | 7 | 2 | 11 |
| Muntjac (barking deer) | field photo | 25 | 8 | 11 | 8 | 23 |
| Sambar | field photo | 25 | 8 | 9 | 8 | 19 |
| Tiger | field photo | 25 | 13 | 15 | 13 | 15 |
| Wild boar | field photo | 25 | 12 | 20 | 12 | 21 |
| Striped hyena | field photo | 23 | 7 | 14 | 7 | 14 |
| Rusty-spotted cat | field photo | 13 | 0 | 0 | 0 | 6 |
| Four-horned antelope | field photo | 11 | 0 | 0 | 0 | 1 |
| Indian pangolin | field photo | 8 | 0 | 0 | 0 | 3 |
| Asiatic black bear | field photo | 4 | 0 | 0 | 0 | 3 |
| Clouded leopard | field photo | 2 | 0 | 1 | 0 | 1 |

`fixed` was never clearly worse on a species with n >= 10; the largest per-species gains are camera-trap
wild boar (6 to 24 exact of 25), dhole, dog, leopard, clouded leopard and sheep. Speed: `baseline` took
30.7 min (0.91 s per photo; it classifies about 23 boxes per photo at the 0.1 floor, and ran first, so its
disk cache was cold); `fixed` took 3.2 min (0.095 s per photo). Excluding model load. The timing gap is
mostly the box count, partly the cold cache.

## Biggest remaining failure patterns (`fixed`)

Judged by opening about 10 sample images per pattern (contact sheets, no boxes drawn).

1. **Non-animal "field photos" (data-set problem).** Indian crested porcupine: 17 of 25 test photos are
   blank (plus 2 no detection) (quills, a pen next to dung, dung piles; I saw no porcupine in the 10 samples). Chinkara and
   nilgai: many photos are close-ups of pellets/dung with a pen, hand or GPS unit. Exact recall for these
   species is near zero for that reason, not because the model fails on animals. These rows should be
   relabelled or dropped before they count against the model.
2. **Dead animals, tiny or far animals (data-set problem).** Jungle cat, small Indian civet and mongoose
   failures include road-kill carcasses and animals a few pixels wide in a field (4 of 10 samples). Others
   were clear live animals the model got wrong (a jungle cat answered "lion" or "domestic cat"), so it is mixed.
3. **Domestic goat and sheep to "wild goat" (model limit, plus label ambiguity).** 15 of 20 test-split
   camera-trap goats and 7 of 22 sheep come back as wild goat. The Kenyan photos show real goats and sheep, but
   several are small or partly in frame. SpeciesNet cannot separate wild goat from domestic goat here.
4. **Gaur and wild water buffalo to domestic cattle (model limit, some tiny animals).** 43 of the 100
   photos. In the samples most were large clear animals (a gaur head-on, buffalo in a river), so this is the
   model; 2 of 10 had the animal tiny in the frame.
5. **Look-alike species (model limit).** Grey junglefowl answered as red junglefowl (9 of 25 test), bonnet
   macaque as long-tailed macaque, Indian fox as red fox, jackal as coyote in the baseline run. The
   country filter turns blocked species into family-level answers, for example chital answered "cervidae
   family" because the model's top pick was white-tailed deer.
6. **Camera-trap flare, close-ups and partial bodies (data/hardware).** The elephant misses (blank, or
   cattle) were white-out or extreme close-up frames; a dhole and a sambar were half a body at the frame edge;
   a clouded leopard in a dark forest frame came back as marbled cat. Leopard camera-trap frames are all
   exact or rolled-up but only about half exact: `baseline` said jaguar for all 25, and under the country
   filter that becomes "cat family".
7. **Species the model does not have as a class** (Indian hare, blackbuck, Indian fox, chinkara): never
   exact by design; the best case is a family or genus answer. Species never exact in either split: rhesus
   macaque, jungle cat, nilgai, sloth bear, wild water buffalo, smooth-coated otter, bonnet macaque,
   mongoose, plus the four non-classes and the smallest-n species (pangolin, four-horned antelope,
   rusty-spotted cat, Asiatic black bear).
8. **Empty-frame false alarms (detector).** See above: about half of empty frames; not label errors.

Calibration (in each report): on camera traps, top-1 score is a rough guide (the 0.95-1.00 bin was exact
76-80% of the time, the 0.9-0.95 bin 79-91%); on field photos it is not (exact 16-17% in the top bin, because
confident answers are often family-level or wrong). Do not read scores as probabilities.

## Caveats

- Public proxy set; camera-trap rows are not Indian sites; field photos are not camera-trap frames.
- Label quality was not audited beyond the samples above; patterns 1 and 2 show some labels are not
  usable photos of the species. Numbers here include those rows.
- Small n per species per split (about 12 camera-trap, 25 field); no confidence intervals.
- `top-1 of a photo` comes from the highest-confidence animal box (baseline) or the whole frame (fixed).
- Two changes moved together between the variants (crop to frame, filter on or off).
- Per-photo timing is the chunk time shared equally (chunks of 16); baseline ran with a cold file cache.

## Where the full reports are

Per-photo CSVs and the complete reports (per-species tables per split, confusion pairs, calibration):
`D:\vanam-eval-data\runs\baseline\` and `D:\vanam-eval-data\runs\fixed\` (`results.csv`, `report.md`,
`run_meta.json`). They are not in the repo. Reproduce with the command in docs/RUNBOOK.md.

## After removing bad rows

Owner request: clean the bad rows of the test set and re-run so the numbers are fair. This section lists what was removed and re-scores the existing runs. Nothing was re-run on the GPU: `vanam eval --rescore <results.csv> --exclude eval/EXCLUDED.csv` rebuilds the report from the per-photo results already in `D:\vanam-eval-data\runs\{fixed,baseline}\results.csv`, so the model answers for the kept rows are exactly the ones in the tables above.

**How rows were judged, and the limits of that.** One reviewer (an AI assistant, not a domain expert) looked at contact sheets of 256 px thumbnails, 20 per sheet, for every species folder and all 300 empty frames (118 sheets, nothing skipped), plus automatic checks for images under 200 px (none) and near-duplicates (dHash distance <= 4 across the whole set, then confirmed on pixel difference). Species labels were not otherwise verified, and subtle mislabels (for example a muntjac vs a small deer, a sheep vs a goat) were not caught. Rows were excluded only when the image is clearly not a fair test of the label: blurry-but-visible animals stayed. Each excluded row, reason code and one-line note is in `eval/EXCLUDED.csv`; `eval/MANIFEST.csv` and the images are untouched, and the exclusions are not applied unless `--exclude` is passed. **Excluding rows can make numbers look better, so both the before and after tables are kept.** Thumbnail-level judgement is also fallible in both directions.

**Excluded 430 of 2024 rows** (21.2%): not_the_animal 166, tiny_or_partial 161, dead_animal 83, mislabelled 13, not_empty 6, duplicate_or_leak 1.

| reason | n | what it covers |
|---|---|---|
| not_the_animal | 166 | dung, pellets, quills, feathers, tracks, bones, ground or building with no animal |
| tiny_or_partial | 161 | no animal discernible (empty/blown-out/dark frame, landscape) or only a few pixels |
| dead_animal | 83 | road-kill or carcass |
| mislabelled | 13 | a different animal (moth, lizard, ostrich, bat, storks) or domestic chickens in a yard |
| not_empty | 6 | animal visible in a frame labelled empty (including a black bear) |
| duplicate_or_leak | 1 | exact duplicate image (both copies were `test`; one kept) |

Excluded by species and split (reasons in brackets):

| species | in set | excluded | kept | tune / test excluded | reasons |
|---|---|---|---|---|---|
| Indian crested porcupine | 50 | 46 | 4 | 24 / 22 | not_the_animal 43, dead_animal 2, tiny_or_partial 1 |
| Common palm civet | 50 | 31 | 19 | 16 / 15 | dead_animal 20, not_the_animal 9, tiny_or_partial 2 |
| Small Indian civet | 38 | 29 | 9 | 15 / 14 | dead_animal 28, tiny_or_partial 1 |
| Chinkara | 50 | 28 | 22 | 15 / 13 | not_the_animal 22, tiny_or_partial 6 |
| Indian hare | 50 | 25 | 25 | 16 / 9 | not_the_animal 18, tiny_or_partial 5, dead_animal 2 |
| Jungle cat | 50 | 17 | 33 | 8 / 9 | dead_animal 8, tiny_or_partial 8, duplicate_or_leak 1 |
| Sloth bear | 50 | 17 | 33 | 10 / 7 | not_the_animal 14, tiny_or_partial 3 |
| Leopard | 50 | 16 | 34 | 8 / 8 | not_the_animal 10, tiny_or_partial 5, dead_animal 1 |
| Red junglefowl | 50 | 13 | 37 | 6 / 7 | mislabelled 8, tiny_or_partial 2, not_the_animal 2, dead_animal 1 |
| Asian elephant | 50 | 12 | 38 | 6 / 6 | tiny_or_partial 7, not_the_animal 5 |
| Domestic goat | 40 | 12 | 28 | 5 / 7 | tiny_or_partial 12 |
| Striped hyena | 48 | 12 | 36 | 5 / 7 | tiny_or_partial 5, not_the_animal 4, dead_animal 3 |
| Golden jackal | 50 | 11 | 39 | 4 / 7 | tiny_or_partial 7, dead_animal 2, mislabelled 1, not_the_animal 1 |
| Muntjac (barking deer) | 50 | 10 | 40 | 7 / 3 | tiny_or_partial 8, not_the_animal 1, dead_animal 1 |
| Nilgai | 50 | 10 | 40 | 3 / 7 | not_the_animal 6, tiny_or_partial 3, dead_animal 1 |
| Indian fox | 46 | 9 | 37 | 3 / 6 | tiny_or_partial 5, dead_animal 3, mislabelled 1 |
| Indian grey mongoose | 50 | 9 | 41 | 6 / 3 | tiny_or_partial 4, dead_animal 2, not_the_animal 2, mislabelled 1 |
| Indian peafowl | 50 | 9 | 41 | 4 / 5 | tiny_or_partial 5, not_the_animal 4 |
| Domestic sheep | 44 | 8 | 36 | 6 / 2 | tiny_or_partial 7, mislabelled 1 |
| Tiger | 50 | 8 | 42 | 7 / 1 | not_the_animal 5, tiny_or_partial 3 |
| Chital | 50 | 7 | 43 | 4 / 3 | tiny_or_partial 5, not_the_animal 2 |
| Clouded leopard | 27 | 7 | 20 | 3 / 4 | tiny_or_partial 6, not_the_animal 1 |
| Domestic dog | 49 | 7 | 42 | 3 / 4 | tiny_or_partial 7 |
| Rusty-spotted cat | 13 | 7 | 6 | 3 / 4 | dead_animal 6, tiny_or_partial 1 |
| Smooth-coated otter | 50 | 7 | 43 | 3 / 4 | tiny_or_partial 4, not_the_animal 3 |
| Blackbuck | 50 | 6 | 44 | 1 / 5 | not_the_animal 3, tiny_or_partial 3 |
| Dhole | 50 | 6 | 44 | 4 / 2 | not_the_animal 3, tiny_or_partial 3 |
| empty | 300 | 6 | 294 | 4 / 2 | not_empty 6 |
| Gaur | 50 | 6 | 44 | 2 / 4 | tiny_or_partial 5, not_the_animal 1 |
| Grey junglefowl | 50 | 6 | 44 | 2 / 4 | tiny_or_partial 4, not_the_animal 2 |
| Bonnet macaque | 50 | 5 | 45 | 1 / 4 | tiny_or_partial 4, not_the_animal 1 |
| Domestic cattle | 46 | 5 | 41 | 2 / 3 | tiny_or_partial 5 |
| Grey langur | 50 | 5 | 45 | 5 / 0 | tiny_or_partial 4, dead_animal 1 |
| Sambar | 50 | 4 | 46 | 2 / 2 | tiny_or_partial 4 |
| Wild boar | 50 | 4 | 46 | 2 / 2 | tiny_or_partial 3, not_the_animal 1 |
| Wild water buffalo | 50 | 4 | 46 | 2 / 2 | dead_animal 1, tiny_or_partial 1, not_the_animal 1, mislabelled 1 |
| Four-horned antelope | 11 | 3 | 8 | 2 / 1 | not_the_animal 2, tiny_or_partial 1 |
| Rhesus macaque | 50 | 2 | 48 | 0 / 2 | tiny_or_partial 2 |
| Asiatic black bear | 4 | 1 | 3 | 1 / 0 | dead_animal 1 |

Species with no excluded row: Indian pangolin.

Excluded by split and source: test camera_trap 31; test field_photo 179; tune camera_trap 34; tune field_photo 186.
**Reading the effect.** Most recalls rise (a few points, up to about ten; a few small-n species fall) because unusable photos are gone, and the lead of `fixed` over `baseline` is about the same size as before (for example test field photos exact-or-rolled-up 60.0% vs 8.2% after, 47.2% vs 6.0% before). The reviewer looked at images only, not at model outputs, but picked the folders to scrutinise first from the species the earlier run flagged (porcupine, chinkara, nilgai, civets, mongoose, jungle cat, hare), so the exclusions are weighted toward species that scored badly. Test-split rows were looked at and excluded the same way as tune rows (31 + 179 test rows), with no setting changed afterwards.

### Summary, before and after (animal photos, with n)

| split | source | variant | n before | exact before | exact or rolled-up before | n after | exact after | exact or rolled-up after |
|---|---|---|---|---|---|---|---|---|
| tune | camera_trap | baseline | 207 | 83 (40.1%) | 83 (40.1%) | 177 | 78 (44.1%) | 78 (44.1%) |
| tune | camera_trap | fixed | 207 | 154 (74.4%) | 168 (81.2%) | 177 | 141 (79.7%) | 154 (87.0%) |
| tune | field_photo | baseline | 668 | 47 (7.0%) | 57 (8.5%) | 482 | 45 (9.3%) | 55 (11.4%) |
| tune | field_photo | fixed | 668 | 82 (12.3%) | 323 (48.4%) | 482 | 76 (15.8%) | 292 (60.6%) |
| test | camera_trap | baseline | 197 | 66 (33.5%) | 67 (34.0%) | 168 | 65 (38.7%) | 66 (39.3%) |
| test | camera_trap | fixed | 197 | 139 (70.6%) | 153 (77.7%) | 168 | 130 (77.4%) | 141 (83.9%) |
| test | field_photo | baseline | 652 | 33 (5.1%) | 39 (6.0%) | 473 | 33 (7.0%) | 39 (8.2%) |
| test | field_photo | fixed | 652 | 93 (14.3%) | 308 (47.2%) | 473 | 86 (18.2%) | 284 (60.0%) |

### Empty frames, before and after

| split | variant | empty before | animal false alarm before | empty after | animal false alarm after | person >= 0.5 after |
|---|---|---|---|---|---|---|
| tune | baseline | 150 | 81 (54.0%) | 146 | 80 (54.8%) | 4 |
| tune | fixed | 150 | 81 (54.0%) | 146 | 80 (54.8%) | 4 |
| test | baseline | 150 | 74 (49.3%) | 148 | 73 (49.3%) | 4 |
| test | fixed | 150 | 74 (49.3%) | 148 | 73 (49.3%) | 4 |

The 6 removed empty frames each contain an animal (one is a black bear). The detector had flagged only 2 of them (81 -> 80 and 74 -> 73), so the empty-frame false-alarm rate is essentially unchanged: about half of the truly empty frames still carry an animal box >= 0.5. No empty frame was removed for being hard.

### Per species, before and after (tune and test pooled; per-split tables are in the reports)

`n` is animal photos; each cell is `before -> after` exact recall (exact or rolled-up recall in the last two columns).

| species | n | fixed exact | fixed exact or rolled-up | baseline exact | baseline exact or rolled-up |
|---|---|---|---|---|---|
| Asian elephant | 50 -> 38 | 32.0% -> 42.1% | 56.0% -> 73.7% | 22.0% -> 28.9% | 22.0% -> 28.9% |
| Blackbuck | 50 -> 44 | 0.0% -> 0.0% | 58.0% -> 65.9% | 0.0% -> 0.0% | 0.0% -> 0.0% |
| Bonnet macaque | 50 -> 45 | 0.0% -> 0.0% | 54.0% -> 60.0% | 0.0% -> 0.0% | 4.0% -> 4.4% |
| Chinkara | 50 -> 22 | 0.0% -> 0.0% | 42.0% -> 77.3% | 0.0% -> 0.0% | 0.0% -> 0.0% |
| Chital | 50 -> 43 | 10.0% -> 11.6% | 86.0% -> 93.0% | 6.0% -> 7.0% | 6.0% -> 7.0% |
| Common palm civet | 50 -> 19 | 6.0% -> 0.0% | 12.0% -> 10.5% | 0.0% -> 0.0% | 0.0% -> 0.0% |
| Dhole | 50 -> 44 | 62.0% -> 70.5% | 70.0% -> 79.5% | 16.0% -> 18.2% | 18.0% -> 20.5% |
| Gaur | 50 -> 44 | 30.0% -> 31.8% | 32.0% -> 34.1% | 16.0% -> 18.2% | 16.0% -> 18.2% |
| Golden jackal | 50 -> 39 | 4.0% -> 5.1% | 66.0% -> 74.4% | 2.0% -> 2.6% | 4.0% -> 5.1% |
| Grey junglefowl | 50 -> 44 | 2.0% -> 2.3% | 16.0% -> 15.9% | 0.0% -> 0.0% | 2.0% -> 2.3% |
| Grey langur | 50 -> 45 | 44.0% -> 48.9% | 76.0% -> 80.0% | 8.0% -> 8.9% | 8.0% -> 8.9% |
| Indian grey mongoose | 50 -> 41 | 0.0% -> 0.0% | 56.0% -> 68.3% | 0.0% -> 0.0% | 0.0% -> 0.0% |
| Indian hare | 50 -> 25 | 0.0% -> 0.0% | 40.0% -> 72.0% | 0.0% -> 0.0% | 4.0% -> 8.0% |
| Indian peafowl | 50 -> 41 | 28.0% -> 34.1% | 64.0% -> 73.2% | 6.0% -> 7.3% | 14.0% -> 17.1% |
| Indian crested porcupine | 50 -> 4 | 4.0% -> 50.0% | 6.0% -> 50.0% | 2.0% -> 25.0% | 2.0% -> 25.0% |
| Jungle cat | 50 -> 33 | 0.0% -> 0.0% | 24.0% -> 27.3% | 0.0% -> 0.0% | 0.0% -> 0.0% |
| Leopard | 50 -> 34 | 38.0% -> 55.9% | 72.0% -> 100.0% | 6.0% -> 8.8% | 6.0% -> 8.8% |
| Muntjac (barking deer) | 50 -> 40 | 68.0% -> 77.5% | 92.0% -> 97.5% | 38.0% -> 47.5% | 38.0% -> 47.5% |
| Nilgai | 50 -> 40 | 0.0% -> 0.0% | 26.0% -> 32.5% | 0.0% -> 0.0% | 0.0% -> 0.0% |
| Red junglefowl | 50 -> 37 | 38.0% -> 48.6% | 64.0% -> 78.4% | 14.0% -> 18.9% | 14.0% -> 18.9% |
| Rhesus macaque | 50 -> 48 | 0.0% -> 0.0% | 32.0% -> 33.3% | 0.0% -> 0.0% | 4.0% -> 4.2% |
| Sambar | 50 -> 46 | 64.0% -> 67.4% | 84.0% -> 87.0% | 54.0% -> 54.3% | 54.0% -> 54.3% |
| Sloth bear | 50 -> 33 | 0.0% -> 0.0% | 58.0% -> 87.9% | 0.0% -> 0.0% | 0.0% -> 0.0% |
| Smooth-coated otter | 50 -> 43 | 0.0% -> 0.0% | 70.0% -> 79.1% | 0.0% -> 0.0% | 0.0% -> 0.0% |
| Tiger | 50 -> 42 | 78.0% -> 92.9% | 78.0% -> 92.9% | 68.0% -> 81.0% | 68.0% -> 81.0% |
| Wild boar | 50 -> 46 | 88.0% -> 89.1% | 92.0% -> 93.5% | 36.0% -> 39.1% | 36.0% -> 39.1% |
| Wild water buffalo | 50 -> 46 | 0.0% -> 0.0% | 30.0% -> 32.6% | 0.0% -> 0.0% | 2.0% -> 2.2% |
| Domestic dog | 49 -> 42 | 89.8% -> 95.2% | 93.9% -> 97.6% | 38.8% -> 40.5% | 38.8% -> 40.5% |
| Striped hyena | 48 -> 36 | 66.7% -> 77.8% | 77.1% -> 88.9% | 37.5% -> 50.0% | 37.5% -> 50.0% |
| Domestic cattle | 46 -> 41 | 97.8% -> 100.0% | 97.8% -> 100.0% | 58.7% -> 61.0% | 58.7% -> 61.0% |
| Indian fox | 46 -> 37 | 0.0% -> 0.0% | 54.3% -> 56.8% | 0.0% -> 0.0% | 6.5% -> 8.1% |
| Domestic sheep | 44 -> 36 | 54.5% -> 58.3% | 54.5% -> 58.3% | 25.0% -> 27.8% | 25.0% -> 27.8% |
| Domestic goat | 40 -> 28 | 2.5% -> 3.6% | 5.0% -> 3.6% | 2.5% -> 3.6% | 2.5% -> 3.6% |
| Small Indian civet | 38 -> 9 | 18.4% -> 11.1% | 26.3% -> 33.3% | 2.6% -> 0.0% | 2.6% -> 0.0% |
| Clouded leopard | 27 -> 20 | 63.0% -> 75.0% | 81.5% -> 95.0% | 18.5% -> 25.0% | 18.5% -> 25.0% |
| Rusty-spotted cat | 13 -> 6 | 0.0% -> 0.0% | 46.2% -> 33.3% | 0.0% -> 0.0% | 0.0% -> 0.0% |
| Four-horned antelope | 11 -> 8 | 0.0% -> 0.0% | 9.1% -> 12.5% | 0.0% -> 0.0% | 0.0% -> 0.0% |
| Indian pangolin | 8 -> 8 | 0.0% -> 0.0% | 37.5% -> 37.5% | 0.0% -> 0.0% | 0.0% -> 0.0% |
| Asiatic black bear | 4 -> 3 | 0.0% -> 0.0% | 75.0% -> 100.0% | 0.0% -> 0.0% | 0.0% -> 0.0% |

Rows with a small kept n (porcupine 4 kept, rusty-spotted cat 6, small Indian civet 9, black bear 3) are anecdotes, not recall estimates.

Reports with exclusions applied (per-species tables per split and source, confusions, calibration; the header states how many rows were removed): `D:\vanam-eval-data\runs\fixed_clean\report.md` and `...\baseline_clean\report.md`. Rescoring without exclusions (`fixed_all`, `baseline_all`) reproduces the original reports exactly, apart from the new header line stating that exclusions were not applied.

## Empty frames after the fix

Decision record: D-190 in docs/DECISIONS.md. Everything was chosen on the tune split; the test split was run once
with the final settings.

**Cause.** Not preprocessing: the detector adapter stretches to 640x640 like PytorchWildlife's own RT-DETR path,
and a letterbox variant gave the same numbers on tune (false alarms 56.0% vs 54.0%). The boxes are real detector
hits on forest clutter: small (median 0.75% of the frame vs 16% for animals) with middling scores (median 0.63 vs
0.96). A bare threshold trades false alarms for lost animals (table in D-190: 0.7 gives 16% false alarms but
loses 3 points on camera traps and 8 on field photos).

**Rule (eval only).** An animal box >= 0.4 counts, unless the whole-frame classifier's top-1 is blank at >= 0.9
and the best box is below 0.7. Run with `vanam eval --alarm-conf 0.4 --blank-empty-score 0.9
--blank-empty-max-conf 0.7`. Before = plain animal box >= 0.5 (the first run's definition). "Found" = any animal box
counts, not species accuracy. n = photos.

| split | source | empty n | false alarms before | after | animal n | found before | found after |
|---|---|---|---|---|---|---|---|
| tune | camera trap | 150 | 54.0% (81) | 28.0% (42) | 207 | 99.5% (206) | 98.6% (204) |
| tune | field photo | 0 | n/a | n/a | 668 | 90.7% (606) | 88.9% (594) |
| test | camera trap | 150 | 49.3% (74) | 24.0% (36) | 197 | 99.0% (195) | 98.0% (193) |
| test | field photo | 0 | n/a | n/a | 652 | 90.8% (592) | 90.2% (588) |

Person boxes >= 0.5 on empties: 5 (tune) and 4 (test) of 150, unchanged (the rule is about animal boxes; there is
no person truth in this set to check person recall).

Caveats: proxy set, not validation. All empties are one source (WCS Camera Traps, forest). The four values were
fitted on 150 tune empties. The test numbers move the same way (49.3% to 24.0%) but 36 of 150 test empties are
still false alarms. Recall of the old app setting (any box >= 0.1) was 100% camera trap and 99.0% field on tune, so
against that floor the loss is larger than shown. The rule is not in `vanam analyze` yet (D-190). Per-run
reports: `D:\vanam-eval-data\runs\empty-fix-tune\` and `empty-fix-test\`.

## Local species suggestions

When the model's answer is a rolled-up taxon (D-200), `vanam eval --local-species suggest` also asks the
local species layer for suggestions. The model's own label and score are not changed, and a suggestion is not
an answer: the idea is a short pick-list for a reviewer. Command (exclusions applied, one split per run):

    vanam eval --labels eval/MANIFEST.csv --images-root <images> --exclude eval/EXCLUDED.csv \
        --split tune --local-species suggest --out <folder>

Counted: photos whose top-1 is a genus, family, order or class label that contains the true species (the
"rolled-up" outcome). Hit = the true species is in the list. The list is ordered by SpeciesNet's raw
top-5 (before the country filter) and then by the list's priority; "first 3" and "first 5" keep only the
top of that list.

| split | n rolled-up photos | hit, full list | mean list length | hit, first 3 | mean length | hit, first 5 | mean length |
|---|---|---|---|---|---|---|---|
| tune | 229 | 229 (100.0%) | 7.0 | 199 (86.9%) | 2.8 | 221 (96.5%) | 4.6 |
| test (run once) | 209 | 209 (100.0%) | 7.2 | 193 (92.3%) | 2.8 | 206 (98.6%) | 4.4 |

Rolled-up photos are mostly bovidae, canine, cervidae,
cercopithecidae, weasel and cat families. Per species n, hits and list lengths are in each run's report.md
(`D:\vanam-eval-data\runs\local-species-tune\` and `local-species-test\`, not in the repo). Examples (n is
the rolled-up photos of that species): tune, first-3 hit: chital 18/18, golden jackal 16/16, bonnet macaque
7/14, Indian fox 7/14, nilgai 3/8, rusty-spotted cat 0/2, dhole 0/2; test: Indian fox 1/7, dhole 0/2,
common palm civet 0/1 (a list of 71 species at class level).

Does the raw top-5 ordering help? Same tune photos, first-3 hit: kind-first (used) 199/229 (86.9%),
score-first 188 (82.1%), list priority only 179 (78.2%); first-5 hit 221, 220, 219.

How to read it:
- The full-list hit rate is 100% by construction, not a finding: the list was written by hand from public
  field-guide knowledge knowing which species the set holds, and has not been reviewed by a wildlife expert.
  The capped numbers and the list lengths are the informative part, and they too are measured on species
  the list author knew about. Species missing from the list can never be suggested.
- Class- or order-level answers ("mammal", "bird", "artiodactyla") give long lists (the maximum was 71);
  the cap matters there. Small n per species; no confidence intervals; tune was used to pick the ordering
  (test run once afterwards and not used to change anything).
- This is a public proxy set (iNaturalist field photos plus non-Indian camera traps), not a measure for any
  particular camera or site, and there is no accuracy claim: it says how often a reviewer's short list would
  have contained the true species when the model only said "family", not how often the model is right.
- Not covered: photos where the model named the wrong species outright (outcome "wrong"), photos with no
  detection, and any routing of suggestions in the app (a separate step).

## Confidence routing

Run `fixed`, `eval/EXCLUDED.csv` applied, tune split for choosing, test split reported once (D-210). No
accuracy claim: these are proxy-set observations. Camera-trap rows come from other countries, so this
is not validation for the owner's cameras; field photos are daytime iNaturalist photos (a proxy only).

The report (`vanam eval ... --rescore`) now has a `Confidence routing` section with, per source type on
tune: top-1 score limits 0.30-0.95 (any label, and species-level labels only), then margin limits, each
with n, coverage and the exact / rolled-up / wrong / blank rates. The camera-trap tune table:

| score limit | n | coverage | exact | rolled-up | wrong |
|---|---|---|---|---|---|
| 0.30 | 175 | 98.9% | 80.6% | 7.4% | 12.0% |
| 0.50 | 168 | 94.9% | 81.0% | 7.7% | 11.3% |
| 0.70 | 152 | 85.9% | 82.2% | 8.6% | 9.2% |
| 0.90 | 118 | 66.7% | 82.2% | 11.0% | 6.8% |
| 0.50, species-level only | 154 | 87.0% | 88.3% | 0 | 11.7% |
| 0.70, species-level only | 138 | 78.0% | 90.6% | 0 | 9.4% |
| 0.90, species-level only | 104 | 58.8% | 93.3% | 0 | 6.7% |

Rolled-up labels are the main signal: dropping them lifts exact from about 82% to about 90% at
no cost beyond the 8% of photos they cover. Score and margin add a few more points; the curve is flat
because most wrong answers are confidently wrong.

Rule (`[review] confident_score = 0.60`, `confident_margin = 0.60`): species-level label and both limits.

| split | source | answered | confident | coverage | exact among confident | exact among the rest |
|---|---|---|---|---|---|---|
| tune | camera trap | 177 | 138 | 78.0% | 92.8% (128) | 33.3% (13/39) |
| test | camera trap | 168 | 130 | 77.4% | 88.5% (115) | 39.5% (15/38) |
| tune | field photo | 482 | 79 | 16.4% | 50.6% (40) | 8.9% (36/403) |
| test | field photo | 473 | 86 | 18.2% | 52.3% (45) | 10.6% (41/387) |

Caveats: tune camera-trap n=177, so a few points of noise either way. On field photos the rule is
mostly "answer is a family or genus", and the species answers are right about half the time. Of 153
empty-frame false alarms (tune 80, test 73) the rule marks 2 and 0 as confident. The limits are
development placeholders; they need the owner's own labelled frames.


## Empty-frame rule in the app

Sanity run of D-220 through the real app path (not `vanam eval`): a throwaway project outside the
repo, stock detector and classifier on the GPU, `empty_rule = "on"` with the D-190 values, 112 tune
photos imported as one card (each photo its own detection event), then `analyze`, `group`, fuse.
Photos: every third of the tune empties (50), a stride sample of tune animal photos (25 camera trap,
25 field), and 12 photos from `audit/empty_0..11.jpg` (the empty-frame photos looked at during the
D-190 diagnosis; the task did not name them, so this is the closest set found).

| photos | n | marked "model says empty" | notes |
|---|---|---|---|
| tune empties | 50 | 26 | 43 had an animal box >= 0.4; 8 had a person box at or above protection_conf and were not marked |
| tune animal, camera trap | 25 | 0 | 25 had a box >= 0.4 |
| tune animal, field | 25 | 0 | 24 had a box >= 0.4 |
| diagnosis empties | 12 | 2 | 6 had a person box and were not marked |

So 26 of 50 empties (52%) left the default queue and none of the 50 animal photos were wrongly
marked; 28 events were listed under "Model says empty". Running `analyze` again wrote no new rows and
ran no model. Caveats: these are tune-split photos (the rule values were chosen on them, so this
checks the wiring and not the rule), a sample of 50 each, and the person boxes on empties are the
detector's own (they are kept in the queue by the protection logic, which the rule does not touch).
