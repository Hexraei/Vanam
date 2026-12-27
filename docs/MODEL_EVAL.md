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
