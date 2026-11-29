# Phase 0: local evidence pack

Status: procedures ready for a supervised trial, not evidence that Vanam is reliable.
G8 is NOT passed. No department data, real ranger trial or office hardware benchmark
was available during the build. Keep archive.enabled=false until the responsible
officer approves an operating target and local calibration plus audit plan.

## 1. Establish authority and preserve the data

Record who owns the images, who may view person/vehicle captures, who may approve
training use, which machine may hold data, and whether any export may leave it.
An `allowed` flag is a recorded permission state, not proof of legal authority.
Do not upload department images or label manifests to a repository. Keep two verified
copies on different disks. Run `vanam verify` and `vanam backup --to SECOND_DISK`.
Stop on missing/changed originals. Never format source cards as part of this workflow.

## 2. Record configuration before looking at outcomes

With Navin and the division, set the camera timezones and clock offsets, event gap,
video sample interval, fusion thresholds, split buffer/seed/fractions and operating
miss/accuracy targets. Unknowns have no production defaults. Development placeholder
acceptance is not validation. Preserve vanam.toml and a database snapshot with the
trial. Record the actual hardware, OS, CPU/GPU, RAM, disk, power and ffmpeg versions.

Run `vanam splits assign` once grouping is ready. Whole events and duplicate media
stay together. Never relabel test_frozen as train or calibration to get a desired score.
Any split-group move invalidates affected comparisons and needs a new comparison.

## 3. Draw a real frame sample, independent of model confidence

A designated reviewer uses a documented random seed and sampling frame covering ALL
frames, not only archived or high-scoring frames. Sample across cameras, day/night,
seasons and media types. Record eligible frame count, selection probabilities and
excluded unreadable frames. Choose sample size with the division based on uncertainty
needed; do not assume an archived-frame sample measures overall animal misses.

Keep separate calibration and frozen-test groups. Human reviewers record per-frame
animal/person/vehicle presence, uncertainty and reviewer/time. A second independent
reviewer checks a preselected subset; reconcile disagreements without silently
replacing originals. The UI defaults to event-level labels, with an explicit one-box correction option.
Event labels alone are insufficient for frame-level recall or detector-box ground truth. Keep a separate local frame-label
JSON for calibration, and the signed original reviewer worksheet. Do not copy an
event label onto all frames/crops. Box-level evaluation needs real box annotations.

## 4. Calibration, then independent evaluation

Use only calibration-split frames for threshold selection:

```
vanam calibrate labels.json RUN_ID MISS_UPPER_LIMIT calibration/DIVISION/DATE.json OFFICER
```

labels.json is a list such as `[{"frame_id": 1, "has_animal": true}]`, checked by a
human. The command authenticates the officer, checks membership/analysis provenance,
and saves detector metadata, labels/hash, reliability bins and Wilson intervals.
The target is an explicit division decision, not a shipped example value. The Wilson
interval describes would-be archived calibration frames and was selected on that
sample. It is not independent validation or the overall missed-animal rate.

Measure on the untouched frozen sample separately: total animal frames/events,
misses, denominators, uncertainty, difficult subgroups and grouped-event errors.
A qualified reviewer should check clustered/unequal-probability sampling assumptions;
ordinary binomial intervals alone do not fix event clustering or biased sampling.
Do not enable archive on the strength of stock contract tests or a synthetic demo.

## 5. Review and archive audit

Create individual accounts. Test protection-first ordering, keyboard use, full-size
zoom and restricted-image access. Observe actual rangers on representative tasks,
record task times/errors and feedback, and verify Tamil text with a native reviewer
before translation rollout. The TA switch currently shows explicit English placeholders.

An officer can preview `vanam archive` and, only after local approval, apply with
`vanam archive --apply --user OFFICER`. No images move or delete. Use
`vanam audit-sample --size N --seed SEED`, then
`vanam audit-record DECISION_ID animal_found OFFICER` (or empty_confirmed,
person_found, vehicle_found). `vanam audit-report` covers the archived subset ONLY.
Any animal/person/vehicle found triggers officer review, restore via
`vanam archive-restore EVENT_ID OFFICER`, and a reassessment of calibration and sampling.

## 6. Measure office capacity

```
vanam benchmark --folder REPRESENTATIVE_LOCAL_IMAGES --limit N
```

The saved benchmarks JSON records this machine, model identities/hashes, load and
inference seconds, errors and sample size. Run with real stock/package models;
mock timings are labelled fake and cannot guide capacity claims. Measure import,
video extraction, review and backup separately. Keep raw records and power/thermal
conditions. Do not quote these numbers as performance on other hardware.

## 7. Feedback and candidates

Only permission-allowed unrestricted events enter `vanam export dataset NEW_FOLDER`.
Read its README. Crop targets require explicit detection labels; event labels remain
weak, reject-only labels go to relabelling, calibration is separate, and frozen labels
remain local. `vanam second-review-sample SIZE SEED` draws event ids; a different
reviewer records `vanam second-review EVENT_ID LABELS USER` with authentication.
Agreement is recorded, disagreement invalidates affected snapshots. Check `vanam dataset-invalidations` before reusing earlier snapshots.
Send no data to the model owner without separate department permission.

Sutharshan owns training and its method/data/licence report. `vanam model scaffold DIR
--role detector|classifier` writes the fill-in package skeleton (docs/CONTEXT.md 7.3),
and `vanam model preflight PACKAGE` validates a package with no project or database
touched, so a delivery can be checked before it reaches any project. Register a delivered
stock-compatible package with `vanam model register PACKAGE`. Generate trusted
predictions with `vanam model predict CANDIDATE OFFICER`: it runs the registered
allowlisted package on frozen test frames (animal boxes, whole-image fallback) and
appends a `prediction_set` row binding weights hash, truth snapshot hash, model run
and generator/schema versions. Compare two candidates from their prediction sets with
`vanam compare-models --a ID --b ID --set-a A --set-b B --min-accuracy TARGET
--max-regression LIMIT --test frozen`. Raw prediction JSON files are still accepted
for exploration, but activation refuses any evaluation not built from trusted
prediction sets: user-authored JSON alone can never gate activation. The current
comparison is event classifier metrics, not detector box recall. It checks exact
frozen-set coverage and saves per-class/camera metrics and event misses.

The officer and Navin decide adoption. Licence-chain review is a separate authenticated
attestation (`vanam model licence-approve ID OFFICER`), not an automatic legal finding.
`vanam model activate ID OFFICER` preflights a supported package and requires passing,
nonstale evidence. Later analysis reads the activation ledger. `vanam model rollback
classifier OFFICER` restores the prior retained package; nothing deletes automatically.
An actual Sutharshan package has not yet been received or contract-tested.

## 8. G8 sign-off worksheet

Do not check these off from automated tests:

- Department authority/consent and privacy roles recorded.
- Real-data frame sampling and calibration completed with source evidence.
- Overall missed-animal measure on an independent sample with uncertainty.
- Archived-subset audit completed and distinct from overall misses.
- Grouping quality checked, including mixed-species and video cases.
- Actual office hardware benchmark and error handling recorded.
- Ranger usability observed with real users; Tamil reviewed before Tamil rollout.
- Stock dependency/weight distribution licence review completed.
- Navin and range officer signed operating limits, rollback and audit cadence.

Until these records exist, describe code capabilities and measured test results only.
Do not claim accuracy, speed savings, fewer than 0.5% misses, field adoption, improving
models, M-STrIPES interoperability or production reliability.
