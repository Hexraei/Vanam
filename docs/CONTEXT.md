# VANAM: Build Context for the Coding Assistant

Self-contained. Everything you need is in this file. Do not assume you have seen any chat, deck or memory.

Prepared 28 Nov 2026 for Navin V (team Mavericks, Next Horizon 2026). Read sections 0 to 3 first, then build in the order in section 13.

**Baseline note:** this file describes the proposal as of the pitch deck. The author of this file does not know the current state of any repository. Before creating or overwriting anything, inspect the existing repo/folder, and adapt the layout in section 9 to what is already there.

---

## 0. Kickoff instructions (read first)

You are the coding assistant for **Navin**. He builds the **pipeline and the ranger app**. A teammate, **Sutharshan**, owns **model fine-tuning only** (see section 3). The lane split is Navin's decision. Sutharshan's Instinct has confirmed that he accepts the fine-tuning and evaluation lane. The model, data format and runtime are not chosen, and the technical contract in section 7 is a proposal he has asked to see, not an agreement. Do not assume Sutharshan's schedule, tools or deliverable format beyond the proposal in section 7. Navin owns all integration code that loads Sutharshan's output.

Rules for you:

1. **Build only Navin's lane.** Never write fine-tuning/training code. Consume models through the interface in section 7 and use the mock adapters (section 8) until Sutharshan's weights exist.
2. **Status of the project is: proposal and pitch deck. Nothing is built, tested or field-validated.** Do not write README text, UI copy or code comments that claim accuracy, speed, savings or department adoption. Section 12 lists what may and may not be claimed.
3. **Labels in this document:**
   - **[DECIDED]** = stated in the team's pitch deck or by Navin. Treat as requirement.
   - **[RECOMMENDED]** = a default chosen in this file so you can start. Not in the deck. Navin may override. Use it unless told otherwise; do not re-ask.
   - **[UNKNOWN]** = needs real data, hardware or a stakeholder. Make it a config value or a Phase 0 measurement, do not invent a number.
4. **Human label always wins.** Nothing is ever auto-deleted. Originals are never modified.
5. Keep everything offline after one-time setup. No telemetry, no cloud calls at runtime.
6. Work in small vertical slices, with tests, in the order of section 13. After each milestone, run the release gates for it (section 12) and report results honestly, including failures.
7. When something here conflicts with what you find in the real libraries, trust the library, record the difference in `docs/DECISIONS.md`, and continue. Do not silently change a [DECIDED] item; flag it.
8. Ask Navin at most one question at a time and only when blocked. Otherwise take the [RECOMMENDED] default.

First actions: create the repo layout (section 9), the SQLite schema (section 6), the mock model adapters (section 7.1), and the ingest command (section 10, step 1). Then show Navin a working `vanam ingest` on a folder of any test JPEGs.

---

## 1. What Vanam is

**Pitch (from the deck, [DECIDED]):** "AI reviews camera-trap photos and videos first, so forest staff review only what matters." Vanam: insert an SD card, get a review-ready worklist.

**Problem framing in the deck (cite as the deck's claims, not our measurements):**
- 2022 All India Tiger Estimation: about 4.7 crore camera-trap photographs from 32,588 locations (NTCA/WII report).
- About 70% of frames hold no animal (IIIT-Delhi thesis analysis of AITE data).
- 6.4 lakh person-days of total survey effort, whole survey, not image sorting alone.
- Operational risk named in the deck: SD cards travel by hand to a single hard disk, so one damaged card or failed disk can erase a season.
- Frame-sampling of video can miss brief appearances.

**Who uses it:** forest staff (range officers, rangers, protection staff) on department machines, often with poor or no network. English users first. Tamil is **OUT OF SCOPE FOR NOW** (owner decision 2026-12-26; it was [DECIDED] in the deck, now deferred).

**Who the competition is (deck slide 5), so we don't reinvent:** CaTRAT (NTCA, WII, IIIT-D), Wildlife Insights (cloud, photos only per the deck), AddaxAI (free offline desktop, MIT), HabiDATA (offline Indian app). AddaxAI and HabiDATA already do offline AI review. **Vanam is not "the first offline tool".** The deck's proposed focus is: ingest and archival integrity, calibrated and audited review, and ranger-facing UX (vernacular, protection-first triage, range-office reports). These are candidate differentiators to test, not proven gaps.

**Current status:** proposal and deck only. No prototype, field test or accuracy results. No forest-department conversation is established in the material supplied (the deck's notes say none has happened yet). Impact numbers in the deck are illustrative arithmetic.

---

**Product line and owner rulings (2026-12-26, [DECIDED] by the owner):**
- One product line: the main backend plus the Figma web app (`web/`) as the only UI. The web app is an overlay on the existing backend; it does not add a second backend. The older `frontend/` was removed (D-150).
- Figma is the only design source.
- Rangers may import (see D-066).
- Range officers may see photos of people (see D-065).
- `U` means Undo.
- Tamil is out of scope for now (see the Tamil lines in this file and D-044).
- No installer is distributed before a licence review of the AGPL/GPL packages in the optional stock-model extra (D-068).

---

## 2. Requirements (all [DECIDED], from the deck unless noted)

### 2.1 Pipeline stages (deck slide 6)
1. **Ingest:** copy card with checksums, log every file.
2. **Group:** photo bursts and video frames merge into animal visits (events).
3. **Detect:** MegaDetector v6 variant **MDV6-apa-rtdetr-e** boxes animals, flags empty frames.
4. **Name:** SpeciesNet base species suggestion. Optional Central India model **IND-ADS-v1**, evaluation only.
5. **Review:** calibrated queues. Ranger actions: **Accept / Correct / Skip**.
6. **Report:** range report; verified corrections are curated for **gated** retraining.
- Runs fully offline after one-time setup.
- Confident-empty frames are auto-archived: reversible, audited, never deleted. Archive threshold calibrated per division to an explicit miss-rate budget. The numeric budget is [UNKNOWN]: the deck's slides give none (its speaker notes mention under 0.5% only as an example target). Set it with the division, then measure; do not assume it.

### 2.2 Ranger-facing design commitments (slide 8; the deck says these are proposed, not shipped)
- Accept / Correct / Skip. Doubtful, low-confidence cases queue first. Human label always wins. Corrections logged.
- English names in the UI; scientific names stay attached for reports. **Tamil: OUT OF SCOPE FOR NOW** (owner decision 2026-12-26; previously [DECIDED] from the deck). Do not build or ship Tamil text until the owner reopens it.
- **Protection first:** human and vehicle detections surface at the top for protection staff.
- **One-click range report:** detection-event counts per camera using a stated time-gap rule (value to be set with the division, [UNKNOWN]). **Not animal census numbers.** Never label an event count as a population or individual-animal count.

### 2.3 Data-integrity commitments
- **Nothing auto-deleted.** Confident-empty frames go to a reversible archive with audits. Originals always kept. Misses measured.
- **No duplicate imports:** content-hash dedupe stops the same file or card being imported twice, even across seasons. This dedupes identical **files**, not the same animal across cameras.
- **True timestamps:** originals preserved. Clock drift applied only as a documented offset with operator confirmation.
- **Safe imports:** interrupted imports resume. Partial data is flagged, never silently merged.
- **Privacy by default:** people and vehicle photos flagged and access-restricted. The deck mentions a retention rule but gives none; it is [UNKNOWN] and this scope builds no deletion feature. No human faces in routine exports.
- Duplicate filenames must not overwrite data (deck cites NTCA's camera-trap protocol). Store files under a content-derived name, keep original name as metadata.

### 2.4 Standards and licensing
- Export in **Camtrap DP** (planned). Compatibility with NTCA's **M-STrIPES** is "to validate", not an integration.
- Vanam's own code will be **Apache-2.0**. Base components: MegaDetector MDV6-apa-rtdetr-e (Apache-2.0), SpeciesNet (Apache-2.0), AddaxAI app (MIT, declared as a component for the competition). IND-ADS-v1 weights are **CC BY-NC 4.0, non-commercial, not OSI open source**: optional, evaluation only, the design must not depend on it. Avoid AGPL MegaDetector variants. Do not describe the whole stack as "open source" without that caveat.
- Phase 3 (the deck's roadmap; Navin has now asked for the loop in section 7A): validation-gated model updates from corrections, adopted only if the candidate beats the current model on held-out local data. No automatic retraining or live weight updates.

### 2.5 Roadmap in the deck
- Phase 0 Validate (2 weeks): benchmark accuracy, miss rates, speed on real division data and hardware; stakeholder interviews.
- Phase 1 Pipeline (3 to 4 weeks): checksummed ingest, dedupe, clock offsets, event grouping, detection, naming, video frame fusion.
- Phase 2 Ranger app (4 to 6 weeks): offline review app, calibrated queues, English (Tamil out of scope for now), guardrails, one-click reports.
- Phase 3 Learn: gated model updates, toward an Indian video-native model.

---

## 3. Division of labor (Navin's decision)

| Lane | Owner | Scope |
|---|---|---|
| **Model lane** | **Sutharshan** | Fine-tuning candidate models on dataset versions that Navin's pipeline exports (section 7A), and delivering weights, metadata and evaluation in the format of section 7.3. Does **not** write app or pipeline adapter code and does not decide adoption. Likely fine-tune of the species classifier (SpeciesNet-based) on owned data, and anything about training data, training code, metrics on held-out data. [UNKNOWN] what exactly Sutharshan will tune (classifier only? detector too?) and the data available to him. |
| **Pipeline + app lane** | **Navin (you assist)** | Everything else, including the whole feedback pipeline (capture of ranger decisions, dataset curation, versioning, consent gate, frozen test set, candidate comparison, activation and rollback; section 7A) and including the wrappers/adapters that load any model (stock, mock or Sutharshan's) behind the Detector/Classifier interfaces: ingest, dedupe, timestamps, events, video frames, running inference, calibration tooling, review queue, review UI, archive, audit log, export, reports, privacy, packaging, tests. |

You must not block on Sutharshan. The two lanes meet at the **model contract** in section 7. Until Sutharshan delivers, run the mock or the **stock** models (MDV6-apa-rtdetr-e and SpeciesNet).

Learning-loop data flow: Navin's app exports **versioned, consent-gated datasets** (section 7A and 11.4). Sutharshan fine-tunes a candidate and returns a model package. Navin evaluates it on the frozen local test set and decides activation. Nothing flows back to the live model automatically.

---

## 4. Verified facts about the model components (checked 28 Nov 2026 against public docs)

Verify again when you install, versions move.

- **SpeciesNet** (github.com/google/cameratrapai): `pip install speciesnet`. Run: `python -m speciesnet.scripts.run_model --folders DIR --predictions_json OUT.json`. It is an ensemble (detector, classifier, ensemble logic) and the three steps can run separately: `--detector_only`, `--classifier_only` (with `--detections_json` to reuse existing detections when using the crop classifier), `--ensemble_only`. Geographic filtering via `--country` (ISO code, India is `IND`) and `--admin1_region`. Output JSON has `predictions[]` with `filepath`, `failures`, `detections[]` (each with `category` "1" animal / "2" human / "3" vehicle, `conf`, `bbox`, `raw_classifications`, `processed_classification`). Weights download automatically on first run; for offline first run, download weights from Kaggle ahead of time (the repo links them). **Not verified:** that the SpeciesNet classifier can be fed MDV6 detections without wrapper work (Navin's adapter, not Sutharshan's, solves this). The MegaDetector Python package has `megadetector.detection.run_md_and_speciesnet` which handles other MegaDetector versions and **videos**; check whether it supports MDV6-apa-rtdetr-e and use it if so. Record the finding in `docs/DECISIONS.md`.
- **MegaDetector v6** model zoo (microsoft.github.io/MegaDetector/model_zoo/): MDV6-apa-rtdetr-e, 76M params, 82.9% animal recall on the publisher's validation data, Apache-2.0. The zoo's example loads it via the PytorchWildlife package: `from PytorchWildlife.models import detection as pw_detection; model = pw_detection.MegaDetectorV6(version="MDV6-apa-rtdetr-e")`. **Verify PytorchWildlife's own licence and dependencies before adopting it.** The 82.9% figure is the publisher's, not Vanam's. An independent comparison found v6 mixed against v5 in places, hence local validation.
- **Output format worth supporting:** the MegaDetector batch-output JSON, which Timelapse and other review tools read. Useful for interop and debugging.
- **IND-ADS-v1:** Hugging Face `Addax-Data-Science/IND-ADS-v1`, 40 Central Indian species, 97.3% accuracy **as reported by its developers**, CC BY-NC 4.0. Evaluation only. No published head-to-head with global models on Indian data.
- SpeciesNet's publisher reports roughly 30,000 images/day on a standard laptop, SpeciesNet alone, on the publisher's hardware. **Not a Vanam claim.**

---

## 5. Recommended stack ([RECOMMENDED], not from the deck)

The deck fixes no language, framework or database. These are defaults so you can start.

| Concern | Default | Why |
|---|---|---|
| Language (pipeline) | **Python 3.11+** | MegaDetector, SpeciesNet, PyTorch are Python. |
| Package/env | `uv` or `venv` + `pip`, pinned lockfile | Offline reproducible installs. |
| Storage of metadata | **SQLite** (WAL mode) via `sqlite3` + plain SQL migrations | Single file per project, offline, easy backup. |
| File storage | Plain folders on disk under a **project root** (section 9.2) | Rangers can see and back up files. |
| Hashing | **SHA-256** streaming | Dedupe + integrity. |
| Metadata read | `exiftool` if present else `Pillow` EXIF; video via `ffprobe` | Timestamps. |
| Video frames | `ffmpeg` (subprocess) | Frame extraction. |
| Pipeline CLI | `typer` | One `vanam` command with subcommands. |
| Background work | Simple job queue in SQLite + worker process | No broker offline. |
| Review app | **Local web app: FastAPI backend + React (Vite, TypeScript) frontend**, served on `127.0.0.1` and opened in the browser. This is the one pick; do not re-evaluate. | Offline, cross-platform, Tamil/English text renders in the browser. Security rules are in section 10 step 8. Installer packaging is later. |
| i18n | JSON message catalogs `en.json`, `ta.json`; species names table with scientific, English, Tamil | Section 2.2. Tamil strings need human review before use. |
| Tests | `pytest`; golden-file tests for ingest and events | |
| Lint/types | `ruff`, `mypy` (lenient) | |
| Config | one `vanam.toml` per project | Thresholds and gaps live here, never hard-coded. |

If you hit a real blocker with a default (e.g. a dependency does not install offline), switch and record why in `docs/DECISIONS.md`.

---

## 6. Data model (SQLite) ([RECOMMENDED])

This is a complete baseline you can create as migration 001. Adjust column details while coding, but keep these principles: content and occurrence are separate; originals immutable; human decisions append-only; no hard deletes of media or decisions; every state change audited; all times stored as UTC ISO-8601 plus the raw camera string and any confirmed offset.

Key idea: **`media` is file content (unique by hash). `capture` is one occurrence of that content in one import (camera, original name, time).** Identical bytes can legitimately appear on two cameras or in two seasons, and each occurrence keeps its own camera and time. Analysis (detections) is per content and shared. Events and review are per occurrence.

```sql
PRAGMA foreign_keys=ON;

CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);

CREATE TABLE app_user (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('ranger','range_officer','protection','admin')),
  password_hash TEXT NOT NULL,            -- argon2id or scrypt, never plain, never PIN-only
  failed_attempts INTEGER NOT NULL DEFAULT 0, locked_until TEXT, created_at TEXT NOT NULL
);

CREATE TABLE camera (
  id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT, lat REAL, lon REAL, notes TEXT
);

CREATE TABLE import_batch (
  id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
  source_label TEXT, source_path TEXT, operator_id INTEGER REFERENCES app_user(id),
  camera_id INTEGER REFERENCES camera(id),           -- deployment for this card, set at ingest
  status TEXT NOT NULL CHECK(status IN ('running','complete','interrupted','partial','failed')),
  acknowledged_partial_by INTEGER REFERENCES app_user(id), acknowledged_at TEXT,
  training_use TEXT NOT NULL DEFAULT 'unknown' CHECK(training_use IN ('unknown','allowed','denied')),  -- consent gate for datasets
  notes TEXT
);

-- Ledger of every directory entry seen, including ones that could not be hashed or copied.
CREATE TABLE ingest_file (
  id INTEGER PRIMARY KEY,
  batch_id INTEGER NOT NULL REFERENCES import_batch(id),
  source_relpath TEXT NOT NULL,
  src_size INTEGER, src_mtime_ns INTEGER,            -- stat before reading
  src_sha256 TEXT,                                   -- NULL if unreadable
  state TEXT NOT NULL CHECK(state IN ('seen','hashed','copied_verified','duplicate','skipped_type','source_unreadable','source_changed','copy_failed','hash_mismatch')),
  error TEXT, media_id INTEGER REFERENCES media(id), capture_id INTEGER REFERENCES capture(id),
  UNIQUE(batch_id, source_relpath)
);

CREATE TABLE media (                                 -- unique CONTENT
  id INTEGER PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE,
  kind TEXT NOT NULL CHECK(kind IN ('image','video')), size_bytes INTEGER NOT NULL,
  stored_relpath TEXT NOT NULL,                      -- content-named, under originals/
  width INTEGER, height INTEGER, duration_s REAL, fps REAL,
  created_at TEXT NOT NULL
);

CREATE TABLE capture (                               -- one OCCURRENCE of content in one import
  id INTEGER PRIMARY KEY,
  media_id INTEGER NOT NULL REFERENCES media(id),
  batch_id INTEGER NOT NULL REFERENCES import_batch(id),
  camera_id INTEGER REFERENCES camera(id),           -- NULL until the operator assigns
  original_filename TEXT NOT NULL, original_relpath TEXT,
  captured_raw TEXT, captured_source TEXT CHECK(captured_source IN ('exif','container','filesystem','none')),
  timestamp_quality TEXT NOT NULL CHECK(timestamp_quality IN ('exif','container','fs_fallback','unknown')),
  captured_utc TEXT,                                 -- raw interpreted in project tz; NULL if unknown
  clock_offset_id INTEGER REFERENCES clock_offset(id),
  captured_corrected_utc TEXT,                       -- NULL if no confirmed offset
  was_duplicate_content INTEGER NOT NULL,
  state TEXT NOT NULL DEFAULT 'imported' CHECK(state IN ('imported','analyzed','quarantined')),
  restricted INTEGER NOT NULL DEFAULT 0,             -- privacy flag, see section 10 step 8
  created_at TEXT NOT NULL,
  UNIQUE(batch_id, original_relpath)
);

CREATE TABLE clock_offset (
  id INTEGER PRIMARY KEY, camera_id INTEGER NOT NULL REFERENCES camera(id),
  batch_id INTEGER REFERENCES import_batch(id), offset_seconds INTEGER NOT NULL,
  reason TEXT NOT NULL, confirmed_by INTEGER NOT NULL REFERENCES app_user(id), confirmed_at TEXT NOT NULL,
  applies_from TEXT, applies_to TEXT, superseded_by INTEGER REFERENCES clock_offset(id)
);

CREATE TABLE job (                                   -- resumable work queue
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('ingest','extract_frames','detect','classify','group','audit_sample','export')),
  params_json TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('queued','running','done','failed','cancelled')),
  progress_json TEXT, error TEXT, created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT
);

CREATE TABLE frame (                                 -- analysis unit; per content
  id INTEGER PRIMARY KEY, media_id INTEGER NOT NULL REFERENCES media(id),
  frame_index INTEGER, t_offset_s REAL,              -- NULL for stills
  extract_rule TEXT,                                 -- e.g. 'fps=1;first_last' for videos
  frame_relpath TEXT,                                -- derived file, regenerable; NULL for stills
  UNIQUE(media_id, frame_index, extract_rule)
);

CREATE TABLE model_run (
  id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
  adapter TEXT NOT NULL CHECK(adapter IN ('mock','stock','package')),
  detector_json TEXT NOT NULL,                       -- ComponentInfo (section 7) as JSON
  classifier_json TEXT,                              -- NULL for detector-only runs
  params_json TEXT NOT NULL, hardware_json TEXT, is_mock INTEGER NOT NULL
);

CREATE TABLE detection (
  id INTEGER PRIMARY KEY, frame_id INTEGER NOT NULL REFERENCES frame(id),
  model_run_id INTEGER NOT NULL REFERENCES model_run(id),
  category TEXT NOT NULL CHECK(category IN ('animal','person','vehicle')),
  conf REAL NOT NULL, bbox_json TEXT NOT NULL        -- [x,y,w,h] normalized
);

CREATE TABLE classification (
  id INTEGER PRIMARY KEY, detection_id INTEGER NOT NULL REFERENCES detection(id),
  rank INTEGER NOT NULL, label TEXT NOT NULL, score REAL NOT NULL, label_set_id TEXT NOT NULL
);

-- Taxonomy and mapping
CREATE TABLE species (
  id INTEGER PRIMARY KEY, scientific_name TEXT UNIQUE, rank TEXT,  -- species/genus/family/other
  common_en TEXT, common_ta TEXT, ta_verified INTEGER NOT NULL DEFAULT 0, is_other INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE label_map (                             -- model label -> species
  label_set_id TEXT NOT NULL, model_label TEXT NOT NULL, species_id INTEGER REFERENCES species(id),
  needs_review INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(label_set_id, model_label)
);

-- Grouping
CREATE TABLE grouping_run (
  id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, created_by INTEGER REFERENCES app_user(id),
  scope_batch_id INTEGER REFERENCES import_batch(id), gap_seconds INTEGER NOT NULL,
  fusion_rule TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('active','retired')),
  has_reviews INTEGER NOT NULL DEFAULT 0             -- once 1, this run is frozen (see step 5)
);
CREATE TABLE event (
  id INTEGER PRIMARY KEY, grouping_run_id INTEGER NOT NULL REFERENCES grouping_run(id),
  camera_id INTEGER REFERENCES camera(id), start_utc TEXT, end_utc TEXT,
  time_unknown INTEGER NOT NULL DEFAULT 0,
  priority_class TEXT NOT NULL DEFAULT 'normal' CHECK(priority_class IN ('protection','uncertain','normal','low')),
  review_state TEXT NOT NULL DEFAULT 'pending' CHECK(review_state IN ('pending','accepted','corrected','skipped','archived_auto')),
  has_person INTEGER NOT NULL DEFAULT 0, has_vehicle INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE event_capture (event_id INTEGER REFERENCES event(id), capture_id INTEGER REFERENCES capture(id), PRIMARY KEY(event_id,capture_id));

-- Machine suggestion: MANY labels per event, each with provenance
CREATE TABLE event_suggestion (
  id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES event(id), model_run_id INTEGER NOT NULL REFERENCES model_run(id),
  label TEXT NOT NULL, label_set_id TEXT NOT NULL, fused_score REAL NOT NULL, rank INTEGER NOT NULL,
  fusion_rule TEXT NOT NULL
);
CREATE TABLE event_suggestion_evidence (suggestion_id INTEGER REFERENCES event_suggestion(id), detection_id INTEGER REFERENCES detection(id), PRIMARY KEY(suggestion_id,detection_id));

-- Human decision: append-only. One review_action may carry several observations.
CREATE TABLE review_action (
  id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES event(id),
  action TEXT NOT NULL CHECK(action IN ('accept','reject','correct','skip','mark_empty','restore_from_archive')),
  user_id INTEGER NOT NULL REFERENCES app_user(id), at TEXT NOT NULL,
  note TEXT, supersedes_id INTEGER REFERENCES review_action(id)
);
CREATE TABLE event_observation (                     -- the human's final labels for the event
  id INTEGER PRIMARY KEY, review_action_id INTEGER NOT NULL REFERENCES review_action(id),
  species_id INTEGER REFERENCES species(id), free_text_label TEXT,     -- one of the two
  count_note INTEGER,                                -- optional: number seen, a note not a census
  detection_id INTEGER REFERENCES detection(id),     -- OPTIONAL link to a specific detection/box
  CHECK((species_id IS NOT NULL) <> (free_text_label IS NOT NULL))
);

CREATE TABLE event_rejection (                       -- ranger says these labels are WRONG (negative-only)
  id INTEGER PRIMARY KEY, review_action_id INTEGER NOT NULL REFERENCES review_action(id),
  species_id INTEGER REFERENCES species(id), free_text_label TEXT, suggestion_id INTEGER REFERENCES event_suggestion(id),
  CHECK((species_id IS NOT NULL) <> (free_text_label IS NOT NULL))
);

-- Learning loop (section 7A)
CREATE TABLE dataset_version (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL, created_by INTEGER REFERENCES app_user(id),
  rules_json TEXT NOT NULL, counts_json TEXT NOT NULL, manifest_sha256 TEXT NOT NULL
);
CREATE TABLE dataset_item (
  id INTEGER PRIMARY KEY, dataset_id INTEGER NOT NULL REFERENCES dataset_version(id),
  event_id INTEGER NOT NULL REFERENCES event(id), detection_id INTEGER REFERENCES detection(id),
  label_json TEXT NOT NULL, split TEXT NOT NULL CHECK(split IN ('train','val','calibration','test_frozen')),
  quality_tier TEXT NOT NULL CHECK(quality_tier IN ('gold','confirmed','weak','unlabelled_reject')),
  review_action_id INTEGER NOT NULL REFERENCES review_action(id)
);
CREATE TABLE dataset_item_invalidation (              -- append-only; never edits dataset_item or manifests
  id INTEGER PRIMARY KEY, dataset_item_id INTEGER NOT NULL REFERENCES dataset_item(id), review_action_id INTEGER REFERENCES review_action(id),
  reason TEXT NOT NULL CHECK(reason IN ('undo','label_corrected','second_reviewer_disagrees','permission_revoked','restricted','other')),
  detail TEXT, invalidated_by INTEGER REFERENCES app_user(id), invalidated_at TEXT NOT NULL
);
CREATE TABLE split_assignment (                      -- persisted group-level split, reused by every dataset version
  group_key TEXT PRIMARY KEY, split TEXT NOT NULL CHECK(split IN ('train','val','calibration','test_frozen')),
  seed TEXT NOT NULL, created_at TEXT NOT NULL, camera_id INTEGER REFERENCES camera(id), start_utc TEXT, end_utc TEXT
);
CREATE TABLE split_group_member (event_id INTEGER NOT NULL REFERENCES event(id), group_key TEXT NOT NULL REFERENCES split_assignment(group_key), PRIMARY KEY(event_id));
CREATE TABLE candidate_model (
  id INTEGER PRIMARY KEY, package_name TEXT NOT NULL, package_version TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('detector','classifier')),
  weights_sha256 TEXT NOT NULL, dataset_id INTEGER REFERENCES dataset_version(id), licence_chain_ok INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL CHECK(status IN ('proposed','evaluating','passed','failed','active','retired')), created_at TEXT NOT NULL
);
CREATE TABLE evaluation_result (
  id INTEGER PRIMARY KEY, candidate_id INTEGER NOT NULL REFERENCES candidate_model(id), compared_to_candidate_id INTEGER REFERENCES candidate_model(id),
  test_set TEXT NOT NULL, metrics_json TEXT NOT NULL, passed INTEGER, evaluated_at TEXT NOT NULL, evaluated_by INTEGER REFERENCES app_user(id)
);
CREATE TABLE model_activation (
  id INTEGER PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('detector','classifier')), candidate_id INTEGER NOT NULL REFERENCES candidate_model(id),
  previous_candidate_id INTEGER REFERENCES candidate_model(id), activated_by INTEGER NOT NULL REFERENCES app_user(id), activated_at TEXT NOT NULL, reason TEXT
);

CREATE TABLE archive_decision (
  id INTEGER PRIMARY KEY, capture_id INTEGER NOT NULL REFERENCES capture(id),
  frame_id INTEGER NOT NULL REFERENCES frame(id), model_run_id INTEGER NOT NULL REFERENCES model_run(id),
  calibration_id TEXT NOT NULL, threshold REAL NOT NULL, decided_at TEXT NOT NULL,
  audit_sampled INTEGER NOT NULL DEFAULT 0,
  audit_result TEXT CHECK(audit_result IN ('empty_confirmed','animal_found','person_found','vehicle_found')),
  audited_by INTEGER REFERENCES app_user(id), restored_at TEXT
);

CREATE TABLE audit_log (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL,
  action TEXT NOT NULL, entity TEXT NOT NULL, entity_id INTEGER, before_json TEXT, after_json TEXT
);
CREATE TABLE app_setting (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE INDEX ix_media_sha ON media(sha256);
CREATE INDEX ix_capture_media ON capture(media_id);
CREATE INDEX ix_capture_cam_time ON capture(camera_id, captured_corrected_utc, captured_utc);
CREATE INDEX ix_frame_media ON frame(media_id);
CREATE INDEX ix_det_frame ON detection(frame_id);
CREATE INDEX ix_event_run ON event(grouping_run_id, priority_class, review_state);
CREATE INDEX ix_review_event ON review_action(event_id);
```

Add triggers rejecting UPDATE and DELETE on `audit_log`, `review_action`, `event_observation`, `event_rejection`, `dataset_version`, `dataset_item`, `dataset_item_invalidation`, `split_assignment` (insert-only), `clock_offset` (except setting `superseded_by`), and on `media` rows. A migration test must prove these triggers fire.

Review model: the **current** decision for an event is the latest `review_action` not superseded; its `event_observation` rows are the human's full label set (zero or more species, optionally counts, optionally tied to a specific detection). "Accept" copies the machine suggestions the ranger confirms into `event_observation` rows; "correct" lets them add, remove or change any label. "mark_empty" means the human says nothing is present.

---

## 7. THE MODEL CONTRACT (interface between Sutharshan's lane and Navin's lane) ([RECOMMENDED])

Principle: Navin owns the pipeline, wrapper code and integration. Sutharshan owns fine-tuning and delivers **weights plus metadata plus evaluation**, nothing that has to run inside the app. If Sutharshan has a detector and a classifier, they are two separate deliverables. Navin writes (or adapts) the adapter that loads them.

### 7.1 Two interfaces, not one

```python
# vanam/models/api.py
from dataclasses import dataclass
from typing import Protocol, Sequence

@dataclass(frozen=True)
class ComponentInfo:
    role: str                 # 'detector' | 'classifier'
    name: str; version: str
    label_set_id: str | None  # classifier only
    weights_sha256: list[str]
    license: str              # e.g. 'Apache-2.0', 'CC BY-NC 4.0'
    use_restriction: str | None   # e.g. 'non-commercial, evaluation only'
    source_url: str | None

@dataclass(frozen=True)
class Det:
    category: str   # 'animal'|'person'|'vehicle'
    conf: float     # model score, NOT probability of correctness
    x: float; y: float; w: float; h: float   # normalized 0..1, top-left origin, relative to the ORIGINAL image

@dataclass(frozen=True)
class DetectResult:
    path: str
    detections: Sequence[Det]
    error: str | None = None   # never raise per file

class Detector(Protocol):
    def info(self) -> ComponentInfo: ...
    def detect(self, image_paths: Sequence[str]) -> list[DetectResult]: ...

@dataclass(frozen=True)
class ClassInput:
    path: str
    box: tuple[float, float, float, float] | None   # normalized x,y,w,h; None = whole image

@dataclass(frozen=True)
class Cls:
    label: str      # taxon string exactly as emitted
    score: float    # classifier score, NOT calibrated probability

@dataclass(frozen=True)
class ClassifyResult:
    path: str
    box: tuple[float, float, float, float] | None
    top_k: Sequence[Cls]       # sorted desc, k >= 5 where the model allows
    error: str | None = None

class Classifier(Protocol):
    def info(self) -> ComponentInfo: ...
    def classify(self, items: Sequence[ClassInput], *, country: str = "IND",
                 admin1: str | None = None) -> list[ClassifyResult]: ...
```

Behavior rules: results are returned in input order, one result per input; a bad file yields `error`, never an exception; no network at call time; output is deterministic **to the extent the library allows**: record versions, seeds and device, and test that two runs on the same fixture on the same machine agree within a stated tolerance (for example identical labels and scores within 1e-4 on CPU). Do not promise bit-exact results across GPUs or machines.

Adapters (Navin owns all three):
1. **Mock**: `MockDetector`, `MockClassifier`. Deterministic fake outputs from a seeded hash of the file bytes. `model_run.is_mock=1`. The UI shows "MOCK MODEL: outputs are fake" everywhere, and export refuses mock runs.
2. **Stock**: MDV6-apa-rtdetr-e as `Detector`, SpeciesNet classifier as `Classifier` (section 4 lists what must be verified, including video and how SpeciesNet takes detections).
3. **Package**: loads a model package from Sutharshan (7.3) as a `Detector` or `Classifier` through a small loader that Navin writes per package type.

Config: `[model] detector = "mock|stock|package:<path>"`, `classifier = "mock|stock|package:<path>"`.

### 7.2 Canonical preprocessing and output mapping (Navin owns; Sutharshan must match)

- Navin's pipeline hands components a **file path to the original image or extracted frame** (RGB-decodable JPEG/PNG). Components do their own resize/normalize inside `detect`/`classify`. The pipeline never pre-resizes.
- Crop classifiers receive the original image plus a normalized box; the component crops internally, using the same crop padding rule that was used in training. **Sutharshan must state that padding/resize rule in the manifest** so inference matches training.
- **Preprocessing must match exactly and be pinned.** Every manifest declares `input.preprocessing`: library, library_version, interpolation, antialias, letterbox and normalisation. `load_package` compares these (and the installed library version) against the adapter's actual transform and refuses on any mismatch, so a candidate cannot be activated on an unverified preprocessing path. Unspecified is not assumed: fields left unresolved fail validation.
- Coordinates: normalized, top-left origin, relative to the full original frame (not a crop, not a letterboxed tensor).
- Labels: classifier emits taxon strings from its `labels.json`. They are mapped through `label_map` to `species`. Unmapped labels are kept as raw strings and flagged `needs_review`, never dropped.
- Errors: unreadable image, unsupported format, out-of-memory on an item all become a per-item `error` string.
- Versioning: `ComponentInfo.name+version+weights_sha256` is recorded in `model_run` for every run. A weights file whose hash does not match its manifest is refused.

### 7.3 The model package Sutharshan delivers ([RECOMMENDED], not yet seen or agreed by Sutharshan)

One folder per component version:
```
models/<name>/<version>/
  manifest.json
  weights/...                 # files listed in manifest with sha256
  labels.json                 # classifier only
  eval/report.md              # Sutharshan's held-out evaluation: data description, method, numbers, caveats
  eval/predictions.jsonl      # held-out predictions per sample, for the app's calibration tooling
  LICENSE_NOTES.md            # licence of weights AND of training data, incl. any non-commercial source
```

`manifest.json` must be valid JSON. Example (values illustrative; Sutharshan fills real ones):

```json
{
  "manifest_version": 1,
  "role": "classifier",
  "name": "example-classifier",
  "version": "0.1.0",
  "base_model": {"name": "speciesnet", "source_url": "https://github.com/google/cameratrapai", "base_version": "TO_FILL"},
  "input": {"type": "crop", "crop_padding_fraction": 0.0, "resize": [224, 224], "color": "RGB",
    "preprocessing": {"library": "TO_FILL", "library_version": "TO_FILL", "interpolation": "TO_FILL",
      "antialias": false, "letterbox": false, "normalisation": "none"}},
  "label_set_id": "example-labels-v1",
  "weights": [{"file": "weights/model.pt", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"}],
  "runtime": {"framework": "pytorch", "framework_version": "TO_FILL", "python_version": "TO_FILL"},
  "license": {"weights": "TO_FILL", "use_restriction": null},
  "training_data_summary": "TO_FILL: sources, size, licences, whether any is non-commercial",
  "eval_data_summary": "TO_FILL",
  "created_by": "Sutharshan",
  "created_at": "2026-12-01"
}
```
For a detector, `role` is `"detector"`, there is no `label_set_id`, and `output_categories` lists the categories (`animal`, `person`, `vehicle`). Provide a JSON Schema (`models/manifest.schema.json`) and validate manifests in CI; refuse packages that fail validation or lack licence fields.

Strong recommendation: Sutharshan keeps the same input/output conventions as the stock SpeciesNet classifier where practical, so the stock loader can run it. [UNKNOWN] whether that is feasible for what Sutharshan is tuning.

### 7.4 Calibration is local and Navin's
Confidence is a model score, not correctness. `vanam calibrate` uses **local human-labelled samples in the `calibration` split** (kept separate from `train`, `val` and the frozen test set) drawn from all frames (plus the model's predictions) to build a reliability table and recommend thresholds with confidence intervals, saved as `calibration/<division>/<date>.json`. Sutharshan's held-out predictions are useful context but do not replace local calibration.

### 7.5 Retraining export (Navin to Sutharshan): see 11.4.

---

## 7A. Feedback and learning loop (Navin's requested concept, with a safe implementation)

**What Navin asked for:** after the model predicts, the ranger says yes or no; the model learns from that and improves, so the system becomes self-improving. This is the intent of the deck's Phase 3 ("validation-gated model updates from corrections"). **Status: a proposed design, not built, and improvement is not guaranteed.** Do not describe it as proven or as self-improving until a candidate model has actually beaten the active model on held-out local data.

### 7A.1 What happens immediately versus what needs training
- **Immediate, per decision (Navin's pipeline):** the ranger's label is saved and wins on that event right away; the event leaves the queue; the decision is audited. Nothing about the model changes.
- **Not immediate:** changing model parameters. **Recommended implementation: no live weight updates after each click.** Single corrections are noisy, can be wrong, and can bias the model (forgetting, drift). Live per-click updates can be built with audit and rollback, but that is harder to evaluate and to make reliable. For auditability and reliability this design recommends batch candidates. Instead, decisions are collected, curated into a **versioned dataset**, used by the model owner to fine-tune a **candidate** model, and the candidate replaces the active model only after passing local evaluation gates. Cadence is a config (for example when N new confirmed events accumulate per division); [UNKNOWN] N.
- **Faster, safe adaptations Navin can do without retraining** (still gated and logged): recalibrate thresholds and the archive rule from newly labelled samples in the separate **calibration split** (`vanam calibrate`; never from the frozen test set); re-rank the review queue using label disagreements. These do not change weights.

### 7A.2 Responsibilities

| Step | Owner |
|---|---|
| Capture ranger feedback with provenance, label granularity and consent state | **Navin** (pipeline/app) |
| Curate, version and split datasets; export | **Navin** |
| Hold the frozen local evaluation set; run candidate-vs-active comparison on it (`vanam compare-models`) | **Navin** |
| Activate / roll back models in the app, with audit | **Navin** |
| Fine-tune a candidate on the exported dataset; report training details and own evaluation; deliver a model package (section 7.3) | **Sutharshan** (model lane; see note) |
| Decide whether a candidate is adopted | **Navin with the range officer**, on the gate results; Sutharshan provides evidence, not the decision |

Note on the name: the model-lane owner is Sutharshan K. Navin's messages call him "Sudha", a nickname; this file uses Sutharshan.

### 7A.3 Feedback events: exact meanings
Each ranger action maps to `review_action` rows (section 6). Training use depends on what the action actually tells you.

| Ranger action | Saved as | Training signal |
|---|---|---|
| **Yes / Accept** | `accept` + `event_observation` rows for the labels confirmed | A **ranger-confirmed** label, not ground truth. A yes can confirm a wrong suggestion (the ranger may be tired, rushed, or the model's answer looks plausible). Store `confidence_hint` = fast accept or slow accept timing only as a quality feature if you want; do not infer truth from it. |
| **No / Reject** | `reject` + `event_rejection` rows (the labels the ranger says are wrong) | **Negative-only.** It says "not species X", not what the animal is. It is **not usable as a classification label** and cannot "teach the model what is wrong" by itself. The UI must prompt: "What is it?" and the ranger either gives the correct label (this becomes a `correct`), picks "can't tell / unknown", or leaves it as `reject` only. Unlabelled rejections are kept for analysis and as hard-negative candidates and go to a relabel queue. |
| **Correct** | `correct` + the new full label set in `event_observation` (add/remove/change, optional counts, optional link to a specific detection) | Strongest signal, still human-confirmed rather than guaranteed. |
| **Skip** | `skip` | No label, no training signal. |
| **Undo** | a new action that supersedes the previous one | Exclude the superseded action from every dataset built after the undo. Datasets already built are never edited; the undo is recorded as an invalidation in the append-only `dataset_item_invalidation` ledger (7A.5), and later versions and evaluations exclude that item. |
| **Mark empty** | `mark_empty` | Human-confirmed "nothing present", usable for the detector evaluation only in the sense defined by the dataset rules below. |

### 7A.4 Label granularity and provenance (do not smear labels)
- A human label belongs to the **event** unless the ranger tied it to a specific detection box (`event_observation.detection_id`). Events can contain several species, empty frames, or the wrong animal in some frames.
- Classifier crop training uses **only** crops whose detection the human tied to a label (`crop_labels`). Event-level labels go to `event_labels` for event-level evaluation or weak-label experiments, clearly marked as weak. **Never copy an event label onto all frames or crops.**
- Each item records: reviewer id and role, review time, the model run and version that made the suggestion, the machine suggestion, whether the ranger changed it, camera, timestamp quality, and the grouping run. This lets the model owner weight, filter or audit.
- **Label quality tier** (computed, not claimed): `gold` (two independent reviewers agree, or a range officer or expert verified), `confirmed` (single ranger), `weak` (event-level only), `unlabelled_reject`. Only `gold` and `confirmed` go into crop-level training by default; `gold` is preferred for the evaluation set. Build a small **second-reviewer audit** feature: sample N confirmed items for a second person, record agreement.

### 7A.5 Dataset versioning, consent and splits
Add the tables below to the baseline schema (they are included in section 6).
- `dataset_version`: version id (`ds-0001`), created_at, rule set (filters, tiers, date range), counts, `manifest_sha256`, created_by. A version is **immutable**; a new export makes a new version.
- `dataset_item`: dataset version, event id / detection id, label(s) at export time, split (`train`/`val`/`calibration`/`test_frozen`, read from `split_assignment`), quality tier. Rows are never updated after creation.
- **Consent / permission gate:** `import_batch.training_use` is `unknown` by default (also per division through `app_setting`). Only batches with `allowed` can enter an exported dataset. Who may grant it (the department, for forest-department images) is [UNKNOWN]. Restricted/person/vehicle captures are excluded by default. A README in each export states the provenance and licences and that the data may need the department's permission before leaving its machines.
- **Invalidation and revocation:** a dataset version is immutable, including its manifest. If an item later becomes invalid (undo, a corrected label, a second reviewer disagreeing, a revoked permission, a restricted flag set), record it in the append-only `dataset_item_invalidation` ledger (item, reason, who, when). Existing versions stay as they were for reproducibility; all **future** versions, evaluations and exports exclude invalidated items, and the model owner is told which earlier versions contain them.
- **Splits (group-level, persisted).** Four splits: `train`, `val` (for the model owner's tuning), `calibration` (Navin's score and threshold tuning, never used for training) and `test_frozen` (final report only, never trained on, never used to fit anything). Leakage rules: (1) the **whole event** always goes to one split; (2) items with the **same content hash** always go to the same split, even across cameras or seasons; (3) groups are formed as connected components: events of the same camera that are within `split_buffer_hours` of each other, including across a month boundary, and any events sharing a content hash, merge into one group (default `split_buffer_hours` is a config, [UNKNOWN] value, set generously for bursts); (4) each group is assigned to a split once, by a deterministic seeded hash of the group key, and the result is stored in `split_assignment`. **Later dataset versions reuse the stored assignment**; they never re-hash, so an item cannot move from test to train between versions. New groups get new assignments. Moving a group between splits is a logged exception that also invalidates affected evaluations. The frozen test set is never exported for training and never used to tune thresholds.
- Class imbalance and rare species: record per-class counts and flag classes with too few confirmed examples for fine-tuning (threshold in config, [UNKNOWN]); report per-class, not just overall metrics.

### 7A.6 Candidate evaluation, activation and rollback
- Navin's `vanam compare-models --a active --b candidate --test frozen` outputs: per-class and overall metrics on the frozen local test set, species accuracy, detector-related missed-animal measures where relevant, confusion table of top confusions, performance by camera, calibration diagnostics (reported on the frozen test set only, and **never fitted or tuned there**; fitting uses the `calibration` split), and any regressions against the active model. A candidate must be **no worse on missed animals** and meet the agreed targets (targets are [UNKNOWN], set with the division and Navin; do not invent them).
- Model registry: `candidate_model` (package id, hashes, dataset version, status `proposed|evaluating|passed|failed|active|retired`), `evaluation_result` (metrics JSON, set used), `model_activation` (which model is active per component, who activated, when, previous model for instant rollback). Activation requires a range officer or admin and writes an audit row. **Rollback is one action** that restores the previous active model; keep the previous package on disk until a retention decision exists (nothing is auto-deleted).
- Fine-tuning must not use `test_frozen`. The model owner reports the training procedure, data used (dataset version id), seed and any hyperparameters so the run is reproducible.
- Licence caution: if a candidate starts from a model whose weights are non-commercial (for example IND-ADS-v1, CC BY-NC 4.0, evaluation only in the deck), the candidate may inherit that restriction. The model owner must state the licence chain in `LICENSE_NOTES.md`; Navin blocks activation of a candidate with an unclear licence chain.

### 7A.7 Tables added to the baseline (summary; included in the section 6 SQL)
`event_rejection`, `dataset_version`, `dataset_item`, `dataset_item_invalidation`, `split_assignment`, `split_group_member`, `candidate_model`, `evaluation_result`, `model_activation`, plus `reject` in `review_action.action`, `import_batch.training_use`, and `event_observation.quality_tier` support via a computed view.

### 7A.8 What may be claimed
"Ranger corrections are captured and, after review, can be used to train a candidate model that is only adopted if it beats the current model on held-out local data" is a design statement. "The model improves from feedback" is a claim only after a candidate has passed those gates on real data, and then only with the measured numbers and their uncertainty.

---

## 8. Test fixtures and mock data

`tests/fixtures/`: about 30 small synthetic or public-domain images with clear licences, 2 short videos, a corrupt JPEG, a truncated file, identical content under different names, **identical content that is placed on two different cameras**, files with missing or odd EXIF. No real department data and no images of identifiable people in the repo.

## 9. Repository layout and project folders

### 9.1 Repo ([RECOMMENDED])
```
vanam/
  pyproject.toml   LICENSE (Apache-2.0)   README.md   NOTICE
  docs/ DECISIONS.md  CONTEXT.md (this file)  RUNBOOK.md
  src/vanam/
    cli.py
    config.py
    db/ (migrations/001_baseline.sql from section 6, repo.py)
    ingest/ (scan.py, copy.py, hash.py, exif.py, resume.py)
    video/ (probe.py, frames.py)
    events/ (grouping.py, fusion.py)
    models/ (api.py, mock.py, stock.py, package.py, manifest.schema.json)
    calibrate/
    review/ (queue.py, actions.py)
    archive/ (policy.py, audit_sample.py)
    export/ (camtrap_dp.py, report.py, retrain_set.py)
    privacy/ (restrict.py, access.py)
    app/ (api.py FastAPI, static/ or web/ frontend, i18n/)
  tests/ (unit, integration, fixtures)
```

### 9.2 Project root on disk (per division)
```
<project>/
  vanam.toml
  vanam.sqlite
  originals/<sha256[0:2]>/<sha256>.<ext>      # immutable, read-only permissions where OS allows
  frames/<media_id>/<n>.jpg                    # derived, regenerable
  exports/<date>/...
  calibration/
  logs/
  backups/
```
Archived frames are **not moved or deleted**; "archived" is a state in the DB that hides them from the main queue. This keeps archive trivially reversible.

---

## 10. Pipeline spec, stage by stage

### Step 1. Ingest ([DECIDED] behaviors, [RECOMMENDED] algorithm)
`vanam ingest --source /media/card --camera CODE --label "..."`

1. Create `import_batch` (`running`) and a `job`. Scan the source recursively; for each entry write an `ingest_file` row (`seen`) with `src_size` and `src_mtime_ns`. Unsupported types become `skipped_type`.
2. Per file: stream-hash SHA-256 from the source (`hashed`). If the source file cannot be read, set `source_unreadable` with the error. This is why the ledger is separate from `media`: failed files have no hash and no `media` row. Continue with the next file.
3. If `media.sha256` already exists: create a **new `capture` row** for this occurrence (this camera, this batch, this original name, this timestamps) pointing to the existing `media`, with `was_duplicate_content=1`, and mark the `ingest_file` `duplicate`. Do not copy the bytes again. **Do not collapse the occurrence.** The same bytes on two cameras or in two seasons stay two captures, because camera and time belong to the occurrence and an event is built from captures. Flag content-identical captures at different cameras for operator attention (possible mislabelled card), but keep both.
4. If new: copy to a unique temp file **in the same filesystem directory as the destination** (`originals/<aa>/.<sha>.<pid>.tmp`), `fsync`, re-hash the copy and compare with the source hash. Re-`stat` the source: if size or mtime changed during the copy, mark `source_changed`, discard the temp file, retry once, else leave it flagged. On match, atomic `rename` to `originals/<aa>/<sha>.<ext>` (if the destination already exists with the same hash because of a race or a crash before the DB write, verify its hash and reuse it), then insert `media` and `capture` and mark the `ingest_file` `copied_verified`, all in one DB transaction. Mismatch gives `hash_mismatch`, temp deleted (only temp files are ever deleted by Vanam).
5. **Crash and resume:** a killed process leaves the batch `interrupted`. Rerunning ingest for the same source resumes using `ingest_file` states; on start, scan `originals/` for stray `.tmp` files and for content files with no `media` row (crash between rename and DB write), re-verify their hash, and adopt or quarantine them. No partial files are ever treated as complete.
6. Final batch status: `complete` only if every file is `copied_verified`, `duplicate` or `skipped_type`; otherwise `partial` with counts. **Partial batches show a banner and are excluded from reports until a user acknowledges them** (acknowledgement is audited). Never silently merge.
7. Originals are made read-only where the OS allows. Vanam never modifies or wipes the source card.
8. **Second copy:** `--backup-to PATH` writes and hash-verifies the same files on a second disk and records the result per file. Until that has been run and verified, the UI must say "no verified second copy". The deck names single-disk transport as an operational risk; the existence of this option is not a safety claim.

Test targets: kill mid-copy and resume; ingest the same card twice; same content different filenames; same filename different content (both kept); identical bytes on two cameras (two captures, one media); source file changing mid-copy; unreadable source file; crash after rename but before DB insert; hash mismatch.

### Step 2. Timestamps ([DECIDED] behaviors)
- Read capture time from EXIF `DateTimeOriginal` (images) or container metadata via `ffprobe` (video). Store the raw string in `capture.captured_raw`. If absent, fall back to file mtime with `timestamp_quality='fs_fallback'`, else `unknown`. A fallback is never presented as a true capture time; the UI and reports show the quality.
- EXIF has no timezone: interpret it in the project timezone (`vanam.toml`, default `Asia/Kolkata`, [RECOMMENDED]) and store UTC.
- Clock drift: the operator enters an offset per camera (optional date range) with a reason, sees a before/after preview, and must explicitly confirm. Stored in `clock_offset`; `capture.captured_corrected_utc` is set; raw values are never overwritten. Reports state when an offset was applied. Vanam may suggest a drift (for example implausible dates) but never applies one automatically.

### Step 3. Video to frames
Extract still frames with ffmpeg at a configurable interval (default 1 frame per second [RECOMMENDED] placeholder; [UNKNOWN] the right value, to be tested on real clips in Phase 0), always including the first and last frame. Record the rule in `frame.extract_rule`. Wider sampling can miss brief appearances (the deck says so). Frames are derived files and can be regenerated. Do not claim video-native detection.

### Step 4. Inference
`vanam analyze` creates a `model_run` (components, versions, weights hashes, params, hardware, `is_mock`) and runs `Detector` over all unanalyzed frames, then `Classifier` over each animal detection above `classify_min_conf` (config). Results are written per frame and are shared across all captures of the same content. Resume-safe. Per-file failures are logged and counted, never fatal. Default `country="IND"` for geographic filtering [RECOMMENDED], stated in config and in reports.

### Step 5. Event grouping and fusion
Events are built from **captures**, not from media.
- Per camera, order captures by corrected time, else raw time. A new event starts when the gap to the previous capture exceeds `event_gap_seconds`. The deck says only that a stated time-gap rule groups events and that the value is to be set with the division. Its speaker notes mention 30 minutes purely as an example. **The value is [UNKNOWN]: make it a required config with no silent default in production; for development use 300 s and label it a dev placeholder.** Every report prints the gap used.
- Captures from one video belong to one event. Captures with `unknown` timestamps are **never** grouped by time or import order: each becomes its own singleton event with `time_unknown=1` and a visible flag.
- Events belong to a `grouping_run`. **Regrouping rule:** once any event in a grouping run has a review action, that run is frozen (`has_reviews=1`) and cannot be regrouped. To use a different gap, the operator creates a **new grouping run** for the batch, which starts with no reviews (earlier decisions stay in the old run and remain readable and exportable as that run). Never remap reviews across runs.
- Fusion (`fuse_v1`, [RECOMMENDED]; the deck says frame fusion exists but not the rule): person or vehicle in any frame above `protection_conf` flags the event (surface on any, not on consensus). For animals, compute for each distinct label the score-weighted evidence across frames, and write **all labels above `suggest_min_score`** to `event_suggestion` (ranked, each with `event_suggestion_evidence` rows pointing to the detections that support it). A single-species top-1 is just the common case. Events with several species or low agreement are marked `uncertain`. Version rules as `fuse_v2` etc., never edit in place. A fused score is not a probability of correctness.
- An event is "empty" only if every frame qualifies under the archive rule.
- Counts are detection events, never animals.

### Step 6. Triage, queue and auto-archive
Queue order ([DECIDED] direction): `protection` (person/vehicle), `uncertain`, `normal`, `low`.
Auto-archive ([DECIDED] concept): a frame is archivable if the detector reports nothing above `empty_max_conf`. An event is `archived_auto` only if all its frames qualify. Archive is a DB state; files stay where they are; restore is one logged action.
**Safety default [RECOMMENDED]: auto-archive is disabled until a local calibration exists and a range officer enables it.** The deck's numeric miss-rate budget is not specified. Its speaker notes give "under 0.5%" only as an example of a design target; treat the budget as [UNKNOWN] and set it with the division. Never present any default threshold as validated.
Audit: `vanam audit-sample` draws a random sample of archived frames (size configurable) for human check and writes the results to `archive_decision`. The report states the count and the result with uncertainty. **This estimates misses within the archived set only. It does not measure the overall miss rate across all animals, and it does not measure grouping errors.** Overall recall needs a labelled sample drawn across all frames (see `calibrate`).

### Step 7. Review (Accept / Correct / Skip)
- Event card: representative frames with boxes, machine suggestions (all ranked labels with scores as hints), time (raw and corrected, quality flagged), camera, and flags (person/vehicle, time unknown, partial batch).
- **Accept (yes)** confirms the suggested labels the ranger ticks; **Reject (no)** says a suggestion is wrong and immediately asks "What is it?" (give the correct label, choose "can't tell", or leave it rejected-only; see 7A.3); **Correct** edits the whole label set (add, remove, change species, optional counts, optional link to a detection box); **Skip** defers; **Mark empty** records that nothing is there. Each save is a new `review_action` with its `event_observation` rows; **Undo** is a new action that supersedes the previous. Nothing is overwritten.
- Multi-species events are first-class: the UI shows one row per label, and reports keep per-species event counts (an event with two species contributes one event to each, and the report says so).
- Keyboard shortcuts, large buttons, works at 1366x768, prefetch the next event.
- Roles per `app_user.role` as in section 6. Species picker is searchable in English and Tamil. Unmapped model labels show the raw string.

### Step 8. Privacy and access control ([DECIDED] commitments; mechanics [RECOMMENDED])
- A capture with a person detection (and optionally vehicle) is `restricted`. Restricted media is hidden or blurred for roles without permission and is excluded from routine exports. Reports count person/vehicle events but include no images. No face detection or recognition is built.
- **No deletion feature.** The deck commits to never deleting originals, and retention policy is [UNKNOWN]. This scope contains no purge command, no retention job and no delete endpoint. If the department later sets a retention policy, that is a separate, manually approved, future decision outside this document.
- **Security model for the local web app.** Binding to `127.0.0.1` is not an access-control boundary, since any local user or process can reach it. So: (a) every endpoint that serves an original, thumbnail, frame, video or export checks the caller's role and the capture's `restricted` flag on the server; (b) originals are served only through an authenticated API route, never as an open static directory; (c) users have passwords stored with argon2id or scrypt, login rate limiting and lockout (`failed_attempts`, `locked_until`); a PIN alone is not accepted; (d) session cookies are `HttpOnly` and `SameSite=Strict`, state-changing requests require a CSRF token and an `Origin`/`Host` check against the local address; (e) exports are written under `exports/` with access checks on download. Caveat to state in the runbook: anyone with operating-system access to the project folder can read the files directly; OS-level permissions and disk encryption are the department's responsibility and Vanam's role checks do not replace them.

### Step 9. Export and reports
- **Range report:** per camera and period: detection-event counts per species (with the gap rule stated; multi-species events counted once per species and noted), person/vehicle event counts (no images), time-unknown events, archive stats (archived, restored, audited, audit results with uncertainty), and the model versions, thresholds, offsets and grouping run used. Format: CSV + HTML first. Footer: "Counts are detection events grouped by a time gap, not numbers of animals." Refuse to export from mock runs.
- **Camtrap DP export:** `datapackage.json` + `deployments.csv` + `media.csv` + `observations.csv` per the current spec at camtrap-dp.tdwg.org (read the version at build time). Map cameras to deployments, captures to media, and `event_observation` rows to observations (human classification as `human`, machine suggestions as `machine` with model and score). Missing required fields (coordinates, times) produce a checklist, not guesses. M-STrIPES compatibility is unvalidated and must not be claimed.

---

## 11. Other contracts and behaviors

### 11.1 CLI surface (build incrementally)
`vanam init`, `camera add`, `user add`, `ingest`, `offset set`, `analyze`, `group`, `calibrate`, `audit-sample`, `serve`, `export camtrap-dp|report|retrain-set`, `compare-models`, `verify`, `backup`, `benchmark`.

### 11.2 `vanam verify`
Re-hash originals against the DB and report missing or changed files. Runs for recent imports at `serve` startup and on demand for all. Corruption is reported loudly, never auto-repaired.

### 11.3 Audit
Every state change writes `audit_log` (actor, before, after). Reports can print an event's audit trail.

### 11.4 Retraining export (for Sutharshan) ([DECIDED] concept: curated corrections, gated)
`vanam export dataset --name ds-NNNN [--since DATE]` creates an immutable `dataset_version` per section 7A and writes a folder; it sends nothing. (`export retrain-set` is an alias.) Everything below applies in addition to section 7A.
- Only from review actions that are human-confirmed. Exclude skipped events and anything restricted, person or vehicle by default.
- **Label granularity matters.** A human label belongs to the *event* unless the ranger linked it to a specific detection (`event_observation.detection_id`). The export therefore has two files: `event_labels.csv` (event-level, with the frames and the human label set; usable for event-level evaluation and as weak labels) and `crop_labels.csv` containing **only** detections that the human explicitly tied to a label. **Never copy an event's label onto every frame or crop** (multi-species events, empty frames in the event, and the wrong animal in a frame would all be mislabelled).
- Include machine suggestion, model versions, camera, image licences, and the persisted split assignment (section 7A.5 rules).
- A README says that forest-department data **may need the department's permission before it leaves their machines** [UNKNOWN: data-ownership terms].
- Gate ([DECIDED]): a candidate model is adopted only if it beats the active one on a held-out local set under agreed metrics, including miss rate relevant to archiving. `vanam compare-models --a ACTIVE --b CANDIDATE --test frozen` produces the comparison; adoption is a manual, logged decision. No automatic retraining or switching. Corrections can make a model worse, so raw accepted suggestions are not ground truth unless confirmed by a human.

### 11.5 Performance and hardware
[UNKNOWN] range-office hardware. Batch size, workers and device (`cpu`/`cuda`) are config. Timings per stage are recorded in `model_run.hardware_json`. `vanam benchmark --folder DIR` measures throughput on the current machine. Quote no speed until it is measured on real hardware.

---

## 12. Validation, release gates and honest claims

### 12.1 Gates per milestone
Each gate is a checklist in `docs/RUNBOOK.md`, passing means tests pass, not that the product is validated.

- **G1 Ingest:** unit/integration tests for interrupted-resume, duplicate content, same-name different-content, corrupt source file, hash mismatch on copy, read-only originals, partial-batch banner. `vanam verify` clean.
- **G2 Timestamps:** tests for EXIF present/missing/odd, tz handling, offset preview and confirm, raw preserved.
- **G3 Video/events:** deterministic tests for gap grouping on fixtures, video frame extraction (first/last included), time-unknown handling.
- **G4 Models:** contract tests for the `Detector` and `Classifier` interfaces run against the mock adapters, the stock adapters (smoke test on fixtures, skipped if weights are absent) and any package from Sutharshan; manifest JSON Schema validation; weights-hash check; per-item error handling; same-machine repeatability within the stated tolerance.
- **G5 Triage and archive:** auto-archive disabled without calibration (test it), reversible restore, audit sampling math, audit_log entries for each change.
- **G6 Review app:** Accept/Correct/Skip/Undo flows, protection-first ordering, restricted-image hiding by role, Tamil and English rendering, keyboard use, runs fully offline (test with network disabled).
- **G7 Export:** Camtrap DP output validates against the spec's validator; range report states gap rule and event-not-animal wording; mock runs refuse export.
- **G7A Learning loop:** tests that reject-only items never enter crop training, event labels are never copied to all crops, undo records an invalidation (never edits an existing dataset) and excludes the item from new datasets, whole events and same-content-hash items never cross splits, split assignments persist across dataset versions, calibration is never fitted on `test_frozen`, `training_use != 'allowed'` blocks export, the frozen test set is never in `train`/`val`/`calibration`, datasets are immutable and reproducible from `rules_json`, activation requires role and writes audit, rollback restores the previous model, and a candidate with an unclear licence chain cannot be activated.
- **G8 Pilot readiness (Phase 0 data required):** real-data calibration done, miss-rate measured on a labelled sample drawn from all frames with a confidence interval, audit procedure documented, hardware benchmark recorded, ranger usability check done with at least a few real users. **Only after G8 may anyone talk about reliability, and only with the measured numbers and their uncertainty.**

### 12.2 What may be claimed, and what may not
**May say (with source):** the proposed design and its status as a proposal; publisher-reported figures labelled as the publisher's (MegaDetector 82.9% animal recall on its validation data, IND-ADS-v1 97.3% as reported by its developers, SpeciesNet about 30,000 images/day as a publisher figure for SpeciesNet alone); licences as listed.
**May not say, until measured on local data:** that Vanam is accurate, how accurate, how fast, how much time it saves, that it misses fewer than 0.5% of animals, that it works for Indian forest departments, that it beats AddaxAI/HabiDATA/CaTRAT, that anyone is using it, that Camtrap DP/M-STrIPES integration works, or any combination of different models' accuracy figures into one "Vanam accuracy".

### 12.3 The deck's impact slide, handled correctly
The deck's "about 83 h to about 11 to 14 h" is **illustrative arithmetic only**: 100,000 images x 3 s = 83 h versus about 13,000 checks x 3 to 4 s. It assumes (a) 70% blanks, (b) 60% of blanks clear the threshold, (c) the remaining frames group into about 12,000 events at about 5 frames per event, (d) review at 3 to 4 s per check. Assumptions (b), (c), (d) are **unproven**. The about 1,000-frame audit of archived frames does not measure overall missed animals nor grouping errors. Review labour only; processing, storage and QA time excluded. Do not put these numbers in the app, README or reports as results. Phase 0 replaces them with measurements.

---

## 13. Build order (milestones)

Each milestone ends in something Navin can run and see.

1. **M0 Skeleton:** repo, config, SQLite schema + migrations, `vanam init`, `docs/DECISIONS.md`, CI (lint + tests), fixtures.
2. **M1 Safe ingest:** step 1, `vanam verify`, `vanam backup`. Gate G1.
3. **M2 Timestamps + cameras:** step 2, offset workflow. Gate G2.
4. **M3 Mock model + analyze:** `Detector`/`Classifier` interfaces, mock adapters, `analyze`, `model_run`. Gate G4 (mock part).
5. **M4 Video frames + events + fusion:** steps 3 and 5. Gate G3.
6. **M5 Review app v0:** FastAPI + minimal UI listing events, Accept/Correct/Skip/Undo, mock banner, English only first. Gate G6 partial.
7. **M6 Triage, archive, audit:** step 6 with calibration-gated archive, audit sample tool. Gate G5.
8. **M7 Stock models:** stock adapters with MDV6-apa-rtdetr-e + SpeciesNet; resolve the video/detector-combination question from section 4; benchmark script. Gate G4.
9. **M8 Privacy + roles + Tamil/English UI.** Tamil strings flagged for human review. Gate G6.
10. **M9 Export:** range report (CSV/HTML) and Camtrap DP. Gate G7.
11. **M10 Calibrate + feedback loop (section 7A): reject action and relabel prompt, dataset export with consent gate and frozen test set, compare-models, candidate registry, activation and rollback:** section 7.4 and 11.4. Integrate Sutharshan's model package when available through a package loader that Navin writes, re-run G4 contract tests on it.
12. **M11 Phase 0 pack:** benchmark/calibration/audit procedures ready to run on real division data. Gate G8 is passed only with real data and people, not by code.

Packaging (installer, autostart, desktop shortcut) and any network/multi-user sync are **out of scope** until M11 is done and Navin asks.

---

## 14. Open unknowns (do not guess, make them config or Phase 0 work)

1. What exactly Sutharshan is fine-tuning, with what data, in what format, and by when. The model package format in 7.3 is a proposal Sutharshan has been asked to review, not an agreed format.
2. Whether SpeciesNet's ensemble can take MDV6-apa-rtdetr-e detections directly, and how videos are handled; PytorchWildlife licence.
3. Correct event time gap, video frame sampling rate, detection/archive thresholds, fusion rule quality: all need real data.
4. Range-office hardware (CPU/GPU, RAM, OS) and operating system for the app.
5. Tamil species names and UI strings: need a verified source and native review.
6. Retention policy and data-ownership/permission rules for forest-department images; what retention rule, if any, applies. Nothing in this scope deletes files.
7. Whether a ranger app should run on a shared office machine with several users or one user per machine.
8. Whether to fork or reuse any AddaxAI code. The deck **declares** AddaxAI (MIT) as a component for the competition but gives no integration plan. Do not assume it is the app base, and do not copy code without checking its current licence and repository. Default here: build Vanam's layer independently and read AddaxAI/HabiDATA only as public product references for features.
9. Real user needs: no forest staff have been interviewed. UX decisions here are hypotheses.
10. Camtrap DP version and exact required fields: read the spec at build time.

---

## 15. Source list (for your reference; verify live)

- Team deck "Vanam", Team Mavericks, Next Horizon 2026 (10 slides, source for all [DECIDED] items): provided by Navin.
- SpeciesNet: https://github.com/google/cameratrapai ; https://research.google/blog/where-wild-things-roam-identifying-wildlife-with-speciesnet/
- MegaDetector model zoo: https://microsoft.github.io/MegaDetector/model_zoo/
- IND-ADS-v1: https://huggingface.co/Addax-Data-Science/IND-ADS-v1
- AddaxAI: https://addaxdatascience.com/addaxai/ ; https://github.com/PetervanLunteren/AddaxAI
- HabiDATA: https://www.habidata.in/
- Wildlife Insights: https://www.wildlifeinsights.org/pricing
- Camtrap DP: https://camtrap-dp.tdwg.org
- NTCA AITE 2022 summary: https://ntca.gov.in/assets/uploads/Reports/AITM/Summary_report_AITE_2022.pdf
- NTCA camera-trap protocol (duplicate filenames warning): https://ntca.gov.in/assets/uploads/Reports/AITM/Phase_III_CT%20Manual.pdf
- M-STrIPES: https://ntca.gov.in/our-work-m-stripes/
- WILDLABS camera-trap data management survey (2023, 126 responses, early-adopter lean, few Asia-focused respondents, not formally published): https://wildlabs.net/en/discussion/camera-trap-data-management-survey-results

End of context file.
