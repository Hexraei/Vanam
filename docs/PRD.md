# Vanam: Product Requirements Document

> Subtitle: An offline review desk for forest camera-trap photos and videos
> Version: 1.0 draft for owner review
> Date: 2026-12-27
> Repository state described: branch `main`, commit 1522910 (and the `prd` branch built on it)
> Status of the product: early code and a proposal. Not field-tested. Not validated on any department's cameras.

## How to read this document

This PRD describes what Vanam is, who it is for, what it must do, how it is built, what has and has not been measured, and what is still open. It is written from the repository itself (README, `docs/`, source, tests, CI) and from a short round of public web research.

Every statement carries one of three labels, stated or implied by its context:

- **Observed or built**: true of the code in this repository today, checked against source or tests.
- **Measured**: a number produced by a documented run. Each such number has its n and its caveats next to it. None of them is a result on a forest department's cameras.
- **Assumed or proposed**: a plan, a guess or a sizing assumption. These are labelled "assumption", "proposed" or "to be measured in pilot".

Market facts that come from outside the repository are numbered `[S1]`, `[S2]` and so on and listed in Appendix D. Where a fact could not be confirmed it is marked **unverified**. No market figure in this document is invented: where real figures were not found, the sizing logic is given with its assumptions and the people who must supply the values are named.

Ground rules that apply to the product and to this document (from `docs/CONTEXT.md` section 12, `docs/PHASE0.md`, README "Honest limits"): counts are detection events, never counts of animals; the repository makes no claim about recognition quality, speed, time saved or adoption by any forest department.

## 1. Executive summary

**What it is.** Vanam is an offline desktop review desk for forest camera-trap photos and videos. A ranger or range officer puts in an SD card; Vanam copies it into a project folder with checksums, groups photos taken close together into *detection events*, runs two published open models (MegaDetector MDV6-apa-rtdetr-e to find animal, person and vehicle boxes, and SpeciesNet 4.0.3b to suggest a species), and presents a review queue in which a person accepts, changes, marks empty or sets aside each event. Every decision is appended to a log and can be undone. Reports and Camtrap DP 1.0.2 tables are produced from the human decisions.

**The problem it addresses.** Camera-trap programmes produce far more photographs than staff can look at. For scale, the 2022 all-India tiger survey reported about 47 million photographs from roughly 32,600 camera locations [S1][S2] (secondary reports; the primary NTCA report was not read for this document, see Appendix D). Range-level staff often work on one laptop, with no reliable network, with images that can show people and vehicles. Existing review tools are mostly cloud services or generic desktop tools that were not designed around those conditions (section 5).

**What exists today (observed).** The Python backend (FastAPI, SQLite in WAL mode, 14 migrations) and the React web app (the only UI, D-067) are built and tested: 1,216 Python tests are collected, about 312 web unit-test cases and 77 Playwright cases are present in source. Import, visits, review queue with keyboard flow and Undo, bulk grid triage, archive with random audit, range report and Camtrap DP export, model checks with candidate models and rollback, four roles with restricted imagery, server-side sessions and a security header set are in the code. A hosted static demo with a mock API runs at https://vanam-demo.vercel.app with real licensed wildlife photos and fake model output.

**What is not done (observed).** Four sidebar screens (Detection history, Camera traps, Field guide, Invite) are placeholders. There has been no test on a real SD card, no usability session with rangers, no calibration on a department's footage, and no licence review of the GPL/AGPL packages that the optional stock-model extra installs. Tamil is out of scope for now (D-067).

**What has been measured.** One public proxy evaluation (`vanam eval`, 2,024 public images, 2026-12-27, `docs/MODEL_EVAL.md`) and a few smaller observations. The proxy set is mostly daytime iNaturalist photos plus camera-trap frames from Indonesia, Laos, Kenya, Madagascar and Bolivia. It is not a validation for any Indian camera. Section 8 reproduces the results with n and caveats; this PRD claims no accuracy figure for the product.

**What this PRD asks the owner to decide** (section 13): the pilot partner and data authority, the licence route for distribution (D-043, D-068), operating limits (session times, thresholds, audit size), who reviews the local species list and any Tamil text, and the commercial model, if any.

## 2. Problem and context

### 2.1 The review backlog

Camera traps in forest ranges collect images continuously for weeks. A card holds thousands of captures, most of which show nothing of interest: wind, grass, heat, or an animal passing at the edge of frame. Someone has to look at them to find the events that matter (a tiger, a leopard, an elephant, a person where nobody should be) and to turn the rest into a record. This is the review backlog. Its size is a function of cameras, deployment length and trigger sensitivity; section 5.3 gives the sizing logic and the figures that real programmes must supply.

### 2.2 Operating conditions (from the repository's design brief)

| Condition | What it means for the product |
|---|---|
| Field laptops, often one per range | One machine, one project folder, one user at a time. No server, no cluster. |
| Little or no network | Vanam is offline after the one-time install and model download. The web app is served from the same machine on loopback and loads no external fonts, scripts or images (checked by a Playwright test and by `scripts/check_dist.py`). |
| Cards are the transport | The first step is copying an SD card, so the card must never be modified and an interrupted copy must resume. |
| Windows is the working platform | Windows is the primary supported platform (tested on Windows 11 and in CI); CI also runs Ubuntu. |
| Images show people | Photos of villagers, staff or poachers appear. Those frames are sensitive and are restricted by role (section 7.6, section 9). |
| Records matter | Decisions feed reports. History must not be rewritten: originals and decisions are append-only. |
| Models are imperfect | The models make confident errors (section 8.5). Nothing may be hidden or accepted without a person, except through explicit, reversible, off-by-default rules. |

### 2.3 What goes wrong with the usual approaches (observation, not a survey)

These are design inputs recorded in the repository, not findings from user research. User research has not been done (section 10, section 13).

- Reviewing in a file browser gives no grouping, no decision log and no undo.
- Sending photos to a cloud platform needs network and data-sharing permission that a range may not have, and exposes person photos.
- Running a detector alone gives boxes but no review workflow, no roles and no report.
- Applying a model's label automatically hides its confident mistakes (for example, Phase 0 notes insist the archive stays off until a local miss rate is measured).

## 3. Users and personas

Roles are real (`src/vanam/users.py`: `ranger`, `range_officer`, `protection`, `admin`). The personas below are working descriptions derived from the role definitions and the README. **They are assumptions pending pilot interviews**, not research output.

| Persona | Role in Vanam | Main jobs to be done | What the product gives them | What it withholds from them |
|---|---|---|---|---|
| Field ranger | `ranger` | Bring cards in from the field; copy them; look through wildlife events and say what is in them. | Import from a configured folder or card reader; wildlife-only review queue; keyboard flow; Undo. | Events and photos with a person or vehicle (answered as 404, indistinguishable from a missing id). |
| Range officer | `range_officer` | Review everything; confirm imports; make second copies; produce the range report; run the audit. | All events including people and vehicles (D-065); reports and Camtrap DP export; archive, restore and audit. | User and settings management (admin only). |
| Protection staff | `protection` | Look at people and vehicle detections for poaching and intrusion evidence. | All events including restricted imagery; protection events first in the queue. | Import and reports (D-066, D-101). |
| Administrator | `admin` | Create users; set limits; switch the active model; manage the project. | Everything, plus the model-activation control (D-111). | Nothing, but user creation is CLI-only today. |
| Second reviewer | any role that is sampled | Independently re-judge a sampled event without seeing the first answer. | Blind second review from a persisted, append-only sample (event page "second review" mode). | The first reviewer's labels, including in event history (D-132). |

**Jobs to be done, in one list** (each is a candidate research question for the pilot):

1. Get a card's contents into the project without losing, altering or duplicating anything.
2. See, first, the events that may matter to protection.
3. Make a decision on an event in a few seconds, by keyboard, and take it back if wrong.
4. Skip through empty and repetitive footage in groups, without losing the ability to look at any one photo.
5. Show a supervisor what was imported, reviewed and set aside, in a report that says what it leaves out.
6. Hand data to researchers in a standard format (Camtrap DP) without exposing restricted imagery.
7. Know which model said what, and revert a model change.

## 4. Product vision, goals, non-goals and anti-goals

### 4.1 Vision

A review desk that a ranger can run on one laptop with no network, whose every output states what it is (a detection event, a model suggestion, a person's decision) and what it leaves out, and in which a person is always the decision maker.

### 4.2 Goals

| ID | Goal |
|---|---|
| G1 | Turn a card into a review-ready worklist of detection events without modifying the card or losing a file. |
| G2 | Keep people and vehicle imagery restricted by role, on the server, including direct URLs. |
| G3 | Make review decisions fast to give and cheap to reverse, with a complete append-only history. |
| G4 | Produce reports and Camtrap DP exports that refuse mock output and state their limits. |
| G5 | Show which models produced suggestions and allow a controlled change (candidate, comparison, manual activation, rollback). |
| G6 | Make every threshold an explicit, owner-set value, with development placeholders clearly labelled. |
| G7 | Be honest in the UI, docs and release process: no claim about quality, speed, savings or adoption. |

### 4.3 Non-goals (not planned)

- Live or real-time monitoring, alerts, or a networked sensor feed.
- Tamil or any language other than English for now (D-067, D-044: no Tamil text is shipped).
- Face detection or recognition, individual animal identification, or counting individual animals.
- Cloud hosting of department data. The hosted demo contains only public photos and mock output.
- Training or fine-tuning inside the app (candidate models are built elsewhere and registered).

### 4.4 Anti-goals (things the product must never do)

- Report a count of animals or a population estimate. Counts are *detection events*, meaning photos grouped by time (D-083, D-221).
- Claim accuracy, speed, time saved, or adoption anywhere in code, UI copy, README or reports. A copy lint (`web/src/i18n/copy-lint.ts`, run by `npm test`) rejects overclaiming words in UI strings.
- Delete, move or overwrite an original or a decision. Archive, set-aside and "nothing there" are database states.
- Silently substitute fake models for real ones. Without weights, analysis stops and names the file and command that fixes it (D-170). Mock output is labelled, banner-marked, and refused by Reports.
- Accept or archive on a guess. Auto-archive is off by default and needs a local calibration file (D-039, D-041).
- Bind to a non-loopback address (D-063).
- Distribute an installer before a licence review (D-068).

## 5. Market and landscape

This section is a framework with sourced facts, not a market study. Where a figure was not found it is not supplied (5.3).

### 5.1 Context: camera trapping in India

- **National survey scale.** The 2022 All-India Tiger Estimation reported camera traps at roughly 32,600 locations and about 47 million photographs, 97,399 of them of tigers, with phase-1 data collection on the M-STrIPES Android application [S1][S2]. The sources disagree slightly on locations (32,588 vs 32,803) and sites (174 vs 175). Both come from news summaries and a search-engine digest; the primary NTCA report was **not opened**, so treat every number here as **unverified** until checked against it.
- **Institutions.** The National Tiger Conservation Authority (NTCA), the Wildlife Institute of India (WII) and state forest departments run tiger-reserve monitoring [S1][S2]. Their internal tooling and data-handling rules were not researched here; whether any of them would accept an external review tool is **unverified**.
- **Species priority.** `eval/SPECIES_PRIORITY.md` ranks Indian species by how often they are captured, from per-reserve studies (J. Threatened Taxa 2023 papers, WWF-India and NTCA reports); it says no pooled national ranking was found, so the ranking is a synthesis, not a measurement.

### 5.2 Existing tools

| Tool | What it is | Offline use | Review workflow | Roles and privacy | India species | Cost / licence | Camtrap DP |
|---|---|---|---|---|---|---|---|
| **Vanam** (this product) | Local web app on loopback + CLI | Yes after install and model download (observed) | Queue, keyboard flow, Undo, grid triage, second review | 4 roles, restricted imagery by role, server-side checks | SpeciesNet with `IND` geofence plus a 77-species local list, not expert-reviewed | Own code Apache-2.0; stock-model extra pulls GPL/AGPL packages, review pending | Export of 1.0.2 tables, validated with frictionless |
| **Wildlife Insights** | Cloud platform from Google and partners; AI predictions, review, download [S3][S6] | No: cloud-based [S6] | Yes (AI predictions and review) [S6] | Unverified | Unverified (global model) | Listed as free [S6] | Mixed evidence; **unverified** [S9] |
| **AddaxAI / EcoAssist** | Desktop GUI wrapping MegaDetector with regional classifiers [S5][S6] | Described as fully offline after install by a secondary commentary [S5] | Limited as a standalone tool; pairs with Timelapse [S7] | Unverified | Depends on chosen classifier; unverified | Free [S6] | Unverified |
| **Timelapse (Timelapse2)** | Desktop tool to review image sets and record observations [S6][S7] | Desktop [S6] | Yes; reads AddaxAI recognition files [S7] | Unverified | Not model-specific | Free [S6] | Unverified |
| **MegaDetector / PytorchWildlife** | Detector model and framework for animal, person, vehicle [S6][S8] | Local model | None (detector only) | None | None (no species) | Code MIT; weight licence varies by variant [S8] | n/a |
| **SpeciesNet** | Species classifier from Google, used with MegaDetector [S3][S4] | Local model | None | None | Global label set; geofence by country | Apache-2.0 [S3] | n/a |
| **Camelot** | Open-source camera-trap data management, desktop with web interface [S10] | Desktop | Data and label management; not AI inference per [S13] | Unverified | Unverified | Open source; licence not confirmed here | Unverified |
| **TRAPPER** | Web platform for camera-trap projects [S11] | Unverified | Unverified | Unverified | Unverified | Unverified | Docs claim support [S11] |
| **Agouti** | Web platform from the Netherlands (Wageningen) [S12] | Unverified | Unverified | Unverified | Unverified | Unverified | Docs list a Camtrap DP export [S12] |
| **eMammal, Zooniverse, Conservation AI, SMART** | Named in the brief | **Not assessed**: no source was read for them in this study. | | | | | |

How to read the table: "unverified" means no source was read that states it. A blank competitor cell is not a claim that a feature is absent. A proper competitive review needs hands-on trials of each tool and conversations with their maintainers.

### 5.3 Market sizing: logic, assumptions, and who supplies the numbers

No market-size figure is given, because none was found in sources. The logic below is how a defensible figure would be built.

**Demand unit.** A camera-trap review workload at one forest range, per year:

> photos per year = (cameras deployed) x (days deployed per camera) x (photos per camera-day)

Reviewer time scales with *detection events*, not photos, and depends on the trigger setting and on how events are grouped. Vanam's grouping gap (`event_gap_seconds`) is a project setting with no default.

**Serviceable units.** Ranges (or tiger reserves) with an annual camera-trap programme and a laptop-level IT environment.

| Input | Value | Who must supply it |
|---|---|---|
| Number of ranges / reserves running camera traps, by state | Not found. Assumption: unknown. | NTCA, WII, state forest departments |
| Cameras per range and deployment length | Not found | Department field staff |
| Photos per camera-day, by camera model and trigger setting | Not found | Department field staff, camera vendors |
| Reviewer hours per 1,000 photos today | Not measured | Pilot (section 10) |
| Willingness to pay, procurement route and budget | Not found | Department finance and procurement; NGO partners |

**One sourced anchor.** The 2022 tiger survey figures give the order of magnitude of a national phase: about 47.08 million photographs over about 32,600 locations (S1, S2). Dividing gives roughly 1,400 photographs per location *per survey phase* (derived arithmetic, not a sourced figure; the survey phase length was not confirmed). This says only that individual locations produce thousands of photographs; it does not size a market.

**Honest conclusion.** The addressable market is not quantified in this document. The first pilot should record the inputs in the table above as part of its exit report.

### 5.4 Go-to-market options (proposed, not validated)

| Route | Why it may fit | Obstacles to check |
|---|---|---|
| State forest departments (range or division level) | Own the cards and the review backlog | Procurement and data-authority rules; IT policy on installing software; the licence gate (D-068) |
| NGOs working with forest departments (for example WWF-India, WCS-India, NCF) | Often run camera-trap surveys and have staff and laptops | Whether they already use other tools; data-sharing agreements. Their current practices were **not researched here** (unverified). |
| Research institutes (for example WII) | Methods authority; standards (Camtrap DP) | Their review needs may be about individual identification (a stated non-goal) |
| Individual researchers | Quick to start a pilot | Smaller reach |

### 5.5 Licensing and sustainability options (proposed)

- **Current position (observed).** Vanam's own code is Apache-2.0 (`LICENSE`; third-party credits in `NOTICE`). The optional stock-model extra installs ultralytics (AGPL-3.0) and yolov5 (GPL-3.0) as hard dependencies of PytorchWildlife and speciesnet; Vanam's detector path avoids importing them, but the classifier path imports yolov5 at runtime (D-043). The MDV6 weights are listed as CC BY 4.0 on Zenodo (D-043 treats this as the working assumption until verified). One optional dataset component (IND-ADS-v1, CC BY-NC 4.0) is non-commercial and for evaluation only (README).
- **Rule (D-043, D-068).** No installer, image or bundle containing the stock extra is distributed before a licence review. This is a process gate. **No legal conclusion is claimed anywhere in this document.**
- **Options for the licence question** (none decided): source-only distribution with notices (the simplest route named in D-043); replacing the AGPL/GPL chain by vendoring the Apache-licensed detector subtree and loading the classifier weights directly (named in D-043 as real work, unevaluated); or an alternative runtime such as sparrow-engine (named in D-043, its dependency closure and licence unverified).
- **Revenue and sustainability options** (proposed, for discussion): grant-funded development with NGO or research partners; paid support and training for departments; a hosted demo that stays free and public-data only. The repository does not define any pricing, and this document does not either.

### 5.6 Risks of adoption

Covered in section 12: authority for data, trust in models, licence gate, no field test, English-only interface, single-maintainer risk, and over-reading of model output.

## 6. Product scope and requirements

Priorities use MoSCoW (Must, Should, Could, Won't for now). Status was checked against the code and tests at commit 1522910: **built** (present and tested), **partial** (some of it present), **not built**. "Built" means the automated tests pass; it does not mean validated in the field.

### 6.1 Functional requirements

**Import and ingest**

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-01 | Copy a card or folder into the project with streaming SHA-256; store originals read-only under content-derived names (`originals/<aa>/<sha>.<ext>`); never modify the source card. | Must | Built | `src/vanam/ingest/`, HANDOFF M1, D-003 |
| FR-02 | Log every directory entry in a ledger (`ingest_file`), including unreadable files; copy through a temp file with fsync, re-hash, atomic rename. | Must | Built | D-008, D-016, D-071 |
| FR-03 | Do not store duplicate content twice; a re-import of the same occurrence creates nothing new. "Already in the project" needs the stored original. | Must | Built | D-003, D-072, D-077 |
| FR-04 | Resume an interrupted import, and only for the same card (same volume). Crash leftovers are adopted, deleted (temp files only) or quarantined. | Must | Built | D-008, D-070, D-076; tests with simulated crash and a killed process |
| FR-05 | Flag a partial import loudly; keep it out of reports until a range officer or admin acknowledges it. Links on a card are listed, never followed. | Must | Built | D-075, D-078, D-121 |
| FR-06 | Web import only from folders listed in `[app] import_roots`; no list turns folder import off. Browser upload staged then imported, capped at 500 files, 64 MiB per file and 512 MiB total. | Must | Built | D-066, `web/api/imports.py` |
| FR-07 | Second copy to another disk, hash-checked, plus a database snapshot; `vanam verify` re-hashes and reports without repairing. Available from the web app (the README gives this to range officers); the web app does not check that the target is another disk (D-120). | Must | Built | D-004, D-012, D-120 |
| FR-08 | Capture time from EXIF `DateTimeOriginal` or video container time, stored as UTC with a quality label and the raw string; clock offsets by explicit, password-confirmed, previewed action; raw values never overwritten. | Must | Built (CLI only for offsets) | D-019 to D-025 |
| FR-09 | Video: extract frames at a set interval with ffmpeg/ffprobe taken from PATH only. | Should | Built | D-028, D-079; needs ffmpeg installed |

**Detection events and review**

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-10 | Group photos and video stills of one camera taken close together into one *detection event*; the time gap is a project setting with no default. Conservative when the camera is unknown. | Must | Built | D-035, D-036, D-037, D-080 |
| FR-11 | Fuse per-frame model output into event suggestions (`fuse_v1` default; `fuse_v2` mean log-probability with abstain limit is opt-in). | Must | Built | D-035, D-058 |
| FR-12 | Review queue ordered with people and vehicle events first for those who may see them; states pending, skipped, needs a label, decided, model says empty, second review; counts per role; camera filter. | Must | Built | D-133, D-137, `web/api/review.py` |
| FR-13 | Event page actions: Accept, Change species, Nothing there, Set aside; keyboard: A/Enter accept, C or / change, R not this, E empty, S set aside, U or Ctrl+Z undo, B boxes, Z zoom, arrows browse, ? help, Esc back. Nothing is pre-ticked; scores are shown as "model score, not a probability". | Must | Built | `web/src/review/EventPage.tsx`, G6 in RUNBOOK |
| FR-14 | Undo of any decision, as a new append-only record. | Must | Built | D-038, D-132 |
| FR-15 | Optional note (up to 500 characters) with a decision; full event history, oldest first. | Should | Built | D-131, D-132 |
| FR-16 | Bulk grid triage for likely-empty events and single-species bursts, with decide and undo. | Should | Built | D-054, D-091 |
| FR-17 | Blind second review from a persisted, append-only sample; the second reviewer never sees the first reviewer's labels. | Should | Partial | API and event-page mode built (D-132); the README lists a dedicated second-review screen as not built |
| FR-18 | Each suggestion carries a "Confident suggestion" or "Needs a careful look" chip from a species-level label with score and margin at or above 0.60 (development placeholders); optional sort of careful ones first. Routing never decides. | Should | Built | D-210, D-211, D-212 |
| FR-19 | Optional local species suggestions (off by default) when the model answers only a family or genus; a short pick-list of Indian species. Never changes the model's own label. | Could | Built | D-200 to D-204; list of 77 species, not expert reviewed |
| FR-20 | Optional empty-frame rule (off by default): photos the model says are empty leave the default queue and counts, stay under "Model says empty", can be put back and undone; photos with a person or vehicle are never marked. | Could | Built | D-190, D-220, D-221, migration 014 |
| FR-21 | Decisions only on events whose photos the caller may open; refused ones answer 404. | Must | Built | D-130 |

**Archive and audit**

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-22 | Manual archive of events as a database state, restore at any time; files are never moved or deleted. Rangers, range officers and admins may archive; protection reads only. | Must | Built | D-090, D-092 |
| FR-23 | Random audit of archived photos: logged seed and frame, one open sample at a time, answers saved once; an animal, person or vehicle found returns the event to review. Result shown with an exact 95% interval rounded outwards; the limit counts as met only if the upper end is within it. | Should | Built | D-093 to D-095; sample size and limit are "Not configured" until the division sets them |
| FR-24 | Automatic archive from the CLI, off by default, requiring a local calibration file and an officer's explicit enablement. | Could | Built (disabled by design) | D-039, D-041; policy page is read-only and shows "Off" |

**Reports and export**

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-25 | Range report preview with CSV and HTML output; uses the latest human decision; separates archives by a person from automatic ones; footer says "detection events, not animals"; lists missing fields. | Must | Built | D-074, D-100 to D-103, D-141 |
| FR-26 | Camtrap DP 1.0.2 tables (Deployments, Media, Observations) validated with frictionless against vendored schemas; restricted media excluded; events the model says are empty get no machine species observation. | Should | Built | `src/vanam/export/camtrap_dp.py`, D-220 |
| FR-27 | Reports refuse mock-model output and say why; CSV cells that start like spreadsheet formulas are neutralised. | Must | Built | D-103, D-160 |
| FR-28 | Report period filter (a date range). | Should | Not built | no period parameter in the reports API |

**Models**

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-29 | Real models by default (`detector = "stock"`, `classifier = "stock"`); `vanam models fetch` downloads once, resumable, sha256-checked; if weights are missing, `serve` and `analyze` exit 1 naming the file and the command; mock is opt-in and labelled. | Must | Built | D-170, RUNBOOK |
| FR-30 | Hash the detector weights before loading them. | Must | Built | D-161 |
| FR-31 | SpeciesNet country filter (default `IND`) and whole-frame classification as the default input. | Must | Built | D-180 |
| FR-32 | Opt-in speed settings: device (`cpu`, `cuda`, `auto`), batching, crop caps per frame or burst, burst reuse gate (off by default). | Could | Built | D-056, D-057 |
| FR-33 | Model checks page: which models ran, whether real, cached sample or mock; candidate models, manual activation by admin only, rollback; evaluation of candidates from trusted prediction sets only. | Should | Built (candidate building and comparison are CLI) | D-048, D-110, D-111; no real candidate package has been received |
| FR-34 | Optional sample data with cached real-model results for the demo cards, labelled as cached. | Could | Built | D-171 |

**Access, accounts and shell**

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-35 | Four roles with the visibility rules in section 7.6, including restricted imagery. | Must | Built | D-065, D-066, D-082, D-092, D-101 |
| FR-36 | Local accounts: scrypt hashes; 5 failed sign-ins lock an account for 15 minutes (recommended values, to be revisited); a locked account answers like a wrong password; idle and maximum session times are required settings with no default. | Must | Built | D-011, D-064 |
| FR-37 | Home: detection events per day and week, camera map, latest photos, notices, counts that say what they leave out. | Should | Built | D-122, D-221 |
| FR-38 | User, camera and project creation inside the app. | Should | Not built | CLI only (`vanam user add`, `camera add`, `init`) |
| FR-39 | Detection history screen. | Should | Not built | placeholder (`NotBuilt`) |
| FR-40 | Camera traps screen. | Should | Not built | placeholder |
| FR-41 | Field guide screen. | Could | Not built | placeholder |
| FR-42 | Invite teammate. | Could | Not built | placeholder |
| FR-43 | Hosted static demo: mock API in the browser, real licensed photos, credits page, Vercel headers. | Could | Built | `web/src/hostdemo/`, `web/vercel.json`, D-143 |
| FR-44 | Tamil or any second interface language. | Won't (for now) | Out of scope | D-067; `ta.json` holds English placeholders (D-044) |

### 6.2 Non-functional requirements

| ID | Requirement | Status and evidence |
|---|---|---|
| NFR-01 | **Offline.** After install and model download nothing needs a network. The built bundle contains no external URLs or fonts. | Built. `scripts/check_dist.py` rejects external `src`/`href`/`url()`; a Playwright test checks for no external requests. No explicit network-disabled end-to-end run is recorded (HANDOFF). |
| NFR-02 | **Loopback only.** `vanam serve` accepts only `127.0.0.1` or `localhost`; every request must carry exactly one `Host` equal to those names and the served port (400 otherwise); forwarded headers are never believed. | Built (D-062, D-063). |
| NFR-03 | **Security headers on every response, including errors:** CSP `default-src 'self'` with no inline script or style, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`; `/api` responses `no-store`; unexpected errors give a plain 500 with no details. | Built (D-063). |
| NFR-04 | **Writes need three things:** the session cookie, the `X-Vanam-Token` returned once at sign-in, and `X-Vanam-Request: 1`, from the app's own origin. Sessions live on the server and end on sign-out, idle time or maximum time. | Built (D-064). Known limit: reads need only the cookie, so a stolen cookie can read what that user may read until the session ends. |
| NFR-05 | **Role-based media access.** Every image, frame, thumbnail, video and export route checks the caller's role on the server. A refused photo answers exactly like a missing id (404). | Built (D-065, D-130); property and crawl tests exist (`test_restricted_properties.py`, `test_api_restricted_crawl.py`). |
| NFR-06 | **Performance budgets** (for the developer machine; CI multiplies time budgets by 3). Home on a project of 200,000 captures answers in under 0.9 s for a range officer and for a ranger; choosing the Home day on a project with 40% future-dated captures takes at most 3 SQL statements and under 0.5 s; query counts do not grow with the number of events. Queue lookups are indexed for a card-scale 20,000 events (migration 009). | Built as automated tests (`tests/integration/test_api_home_perf.py`, `test_api_scaling.py`). These are software budgets on one machine, not field-hardware results; the hardware benchmark is an open Phase 0 task. |
| NFR-07 | **Reliability and integrity.** Originals and human decisions are append-only: SQL triggers block update and delete on originals, captures, ledger rows, model outputs and decisions; decisions are saved in real transactions; nothing is auto-deleted; an interrupted job resumes. | Built (migrations 001 to 014; D-006, D-073). |
| NFR-08 | **Accessibility.** Semantic labels and keyboard use; axe scans at 1366x768. | Partial. axe finds `color-contrast` failures on Home and Import that are deliberately left open because the owner wants the app to match the Figma design exactly (no colour changes). Only invisible fixes (accessible names, labels) are allowed. |
| NFR-09 | **Copy rules and language.** UI text is plain, factual English; a copy lint rejects overclaiming words; text lives in a catalogue so a second language could be added later. | Built for English. No second language (D-067). |
| NFR-10 | **Windows supportability.** Python 3.11 via `uv`; `tzdata` for `Asia/Kolkata`; CPU works, CUDA optional (a CUDA 12.8 build of torch is documented for RTX 50xx cards); CLI output plain ASCII; exit codes 0 ok, 2 partial or per-file errors, 1 failure; project lock tolerates Windows file-lock timing (D-033). | Built. Tested on one Windows 11 laptop and in CI on Windows and Ubuntu. |
| NFR-11 | **Reproducibility.** Locked dependencies (`uv.lock`), stock extra pinned (PytorchWildlife 1.3.1, speciesnet 5.0.6), weights pinned by sha256 in RUNBOOK. | Built. |
| NFR-12 | **No data leakage through counts.** A ranger's totals count only what that ranger may see; restricted-waiting counts are null for roles that cannot view them. | Built (D-066, D-082, D-133). |
| NFR-13 | **Release hygiene.** The packages contain the web bundle and no node modules, screenshots, databases or `.claude` folders; the sdist stays under 5 MiB; no `figma.com` strings in the bundle. | Built (`scripts/check_dist.py`, D-140, D-143). |

## 7. Technical architecture

### 7.1 Component view

{{diagram:architecture}}

Figure 1. Everything runs on one machine. The browser talks to the FastAPI app over loopback; the app reads and writes one SQLite database and the originals folder inside the project. Model weights live outside the project in a per-user folder. The hosted demo is a separate static build with a mock API in the browser.

**Stack.** Python 3.11 (`requires-python >=3.11,<3.15`), FastAPI and uvicorn, Typer CLI, Pillow, SQLite (WAL) with plain-SQL migrations, frictionless and jsonschema for Camtrap DP validation. Web: React 19, React Router 7, TanStack Query, Vite, TypeScript, Vitest, Playwright, axe-core. Fonts are bundled (Geist, Inter), not fetched.

**Package layout (`src/vanam/`).**

| Area | Where |
|---|---|
| Ingest (scan, copy, hash, resume, lock, EXIF) | `ingest/` |
| Video frames | `video/` |
| Timestamps and clock offsets | `timestamps.py`, `offsets.py`, `timeutil.py` |
| Events: grouping and fusion | `events/` |
| Analysis pipeline and models | `analyze.py`, `models/` (api, mock, stock, package, registry, weights, local species) |
| Review, triage, confidence, empty rule | `review.py`, `triage.py`, `confidence*.py`, `empty_rule.py`, `empty_frames.py`, `species.py` |
| Archive and audit | `archive/` |
| Reports and export | `export/` (report, Camtrap DP, CSV safety, schemas) |
| Learning loop and evaluation | `calibration.py`, `splits.py`, `datasets.py`, `predictions.py`, `second_review.py`, `model_control.py`, `evaluate.py`, `benchmark.py` |
| Users, backup, verify | `users.py`, `backup*.py`, `verify.py`, `batches.py`, `cameras.py` |
| Web API and guards | `web/` (`app.py`, `guards.py`, `session.py`, `thumbs.py`, `api/*`, `i18n/`) |
| Database | `db/` with migrations 001 to 014 |
| Config | `config.py` (project template and keys) |

### 7.2 Pipeline

{{diagram:pipeline}}

Figure 2. The pipeline. Each stage writes its own tables; later stages read stored output, so re-running a step does not repeat earlier ones.

Stage notes:

1. **Ingest.** Copy, hash, ledger. Cards from the web app run as one resumable "prepare" job (migration 010).
2. **Frames.** One still frame per unique image content, so results are shared by every capture of the same content (D-026). Videos get sampled frames.
3. **Detect.** MegaDetector MDV6-apa-rtdetr-e stores every box it returns, including very weak ones (14,400 boxes on 48 demo photos, `docs/STOCK_MODEL_RUN.md`). Detections are immutable.
4. **Classify.** Animal boxes at or above `classify_min_conf` (0.1, placeholder) go to SpeciesNet; by default the whole frame is classified once and its label goes to the animal boxes (D-180). Burst crop caps and the reuse gate are opt-in.
5. **Fuse.** `fuse_v1` sums detector score times classifier score per label across an event; `fuse_v2` is opt-in. Person or vehicle at or above `protection_conf` (0.2, placeholder) flags protection priority. A suggestion needs `suggest_min_score` (0.2, placeholder).
6. **Events.** Grouping by camera and time gap; grouping runs are frozen after review.
7. **Review.** Decisions are rows in `review_action`; the newest standing decision wins in reports (D-074).
8. **Report.** Range report and Camtrap DP, from human decisions, never from mock runs.

### 7.3 Data model

SQLite with write-ahead logging. Migrations are plain SQL in `src/vanam/db/migrations/`:

| No. | Adds |
|---|---|
| 001 | Baseline schema: cameras, import batches, ingest ledger, media, captures, clock offsets, frames, model runs, detections, classifications, species and label maps, grouping runs, events, suggestions and evidence, review actions, observations, rejections, dataset and split tables, candidate models, evaluation results, activations, archive decisions, audit log, app settings, users, backup copies; the append-only triggers; no-delete triggers on capture, import batch, ingest file and backup copy |
| 002 | `capture.time_note` |
| 003 | `frame_analysis`; model outputs never deleted |
| 004 | Per-event coverage marking |
| 005 | Logged split moves |
| 006 | Second review |
| 007 | User language |
| 008 | Second-review assignment (persisted sample) |
| 009 | Queue indexes |
| 010 | Import jobs |
| 011 | Burst reuse provenance (`frame_reuse`, `detection_copy`) |
| 012 | Import volume identity |
| 013 | Import actions (stop, second copy, re-check) |
| 014 | Empty-frame rule (`frame_empty_rule`, `empty_decision`) |

A grep finds 46 distinct tables across the migrations (the `job` table is rebuilt in 010) and 52 `CREATE TRIGGER` statements. Migration tests prove that every trigger fires and that an old database upgrades cleanly. Three design principles from the baseline: content (media) is separate from occurrence (capture); originals are immutable; every human or model decision is a new row that supersedes, never an update.

### 7.4 Models

| Item | Value |
|---|---|
| Detector | MegaDetector MDV6-apa-rtdetr-e (animal, person, vehicle boxes). Loaded from the Apache-licensed RT-DETRv2 subtree directly, memory-mapped and offline (D-042). Weights file sha256 `8017129225455b...` (full value in RUNBOOK), about 1.2 GB. |
| Classifier | SpeciesNet 4.0.3b (`speciesnet==5.0.6`). Classifier file sha256 `da4a3010e5d47c...`. The two models together are about 1.7 GB to download (README). |
| Species scope | SpeciesNet's own label set, filtered by `country` (default `IND`; optional `admin1`, a US state code). Blocked species roll up to a genus or family label. |
| Input | `classify_input = "frame"` (whole photo, default) or `"crop"` (each box, the earlier behaviour); results of the two are kept apart. |
| Mock models | Fake outputs keyed on file content, for tests and trials; runs flagged `is_mock=1`; banner on every page; Reports refuse them; they never produce a "blank". |
| Weights location | `%LOCALAPPDATA%\vanam\weights` on Windows, `~/.local/share/vanam/weights` elsewhere, or `VANAM_WEIGHTS_DIR`; never in the project or the repository. |
| Devices | `cpu` (default), `cuda` (refused if absent), `auto`. Results are said to match across devices; only speed changes. |
| Candidate packages | `package:<path>` with manifest schema `models/manifest.schema.json`; `vanam model scaffold`, `preflight`, `register`, `predict`, `compare-models`, `licence-approve`, `activate`, `rollback`. |
| Main config keys | `[model]` detector, classifier, country, classify_input, classify_min_conf, local_species, empty_rule, device, max_crops_per_*; `[fusion]` protection_conf, suggest_min_score, rule; `[review]` confident_score, confident_margin; `[archive]` enabled, empty_max_conf; `[events]` event_gap_seconds; `[acceptance]` placeholder_thresholds_accepted; `[app]` session_idle_minutes, session_max_hours, import_roots, backup_roots. |

All thresholds shipped in the template are development placeholders; the pipeline commands that use them refuse to run until `placeholder_thresholds_accepted = true` is set.

### 7.5 Web stack and API

The built bundle is served by the same FastAPI process (`src/vanam/web/static/`, generated and git-ignored; `scripts/check_bundle.py` checks it exists before `uv build`). Screens in the route table: Home, Import (start, progress, attention, history, settings), Visits, Review queue, Event page (and second-review mode), Grid triage, Archive (list, audit, policy), Reports (range and Camtrap DP preview, saved reports), Model checks (records, active, candidates, release). Placeholders: Detection history, Camera traps, Field guide, Invite.

The API is 58 routes found by grep of the router decorators (33 GET, 24 POST, 1 PUT), plus the single-page-app fallback. TypeScript types are generated from the OpenAPI document (`npm run gen:api`), and CI fails if the generated file differs from the committed one.

| Group | Routes (examples) |
|---|---|
| Session | `POST /api/login`, `POST /api/logout`, `GET /api/session`, `GET /api/status`, `PUT /api/me/lang`, `GET /api/i18n/{lang}` |
| Home and notices | `GET /api/home`, `GET /api/notices`, `GET /api/mock` |
| Import | `GET/POST /api/imports`, `POST /api/imports/upload`, `GET /api/imports/cards`, `POST /api/imports/{job}/retry`, `/api/import/batches/{id}` (status, acknowledge, backup, recheck), `POST /api/import/stop` |
| Visits | `GET /api/visits`, `/api/visits/{event}`, `/api/visits/batches`, `POST /api/visits/batches/{id}/prepare` |
| Review | `GET /api/queue`, `/api/queue/counts`, `/api/queue/cameras`, `GET /api/events/{id}`, `.../history`, `POST .../decision`, `.../undo`, `.../second-review`, `.../put-back`, `.../put-back/undo`, `GET /api/species` |
| Grid | `GET /api/triage`, `/api/triage/events`, `POST /api/triage/decide`, `/api/triage/undo` |
| Media | `GET /api/frames/{id}`, `/api/frames/{id}/thumb` |
| Archive | `GET /api/audit`, `/api/policy`, `POST /api/audit`, `/api/audit/{id}/result`, `POST /api/restore`, archive actions |
| Reports | `GET/POST /api/reports`, `GET /api/reports/preview`, `GET /api/reports/{id}`, `GET /api/reports/{id}/files/{name}` |
| Model checks | `GET /api/model-checks`, `GET /api/candidates`, `POST /api/model-checks/candidates/{id}/activate`, `POST /api/model-checks/rollback` |

### 7.6 Security and privacy model

{{diagram:review-flow}}

Figure 3. The decision flow. A decision is a new row; Undo is another new row that names what it reverses. Nothing is edited or removed.

**Role visibility** (README, D-065, D-066, D-082, D-092, D-101, D-111):

| Capability | ranger | range_officer | protection | admin |
|---|---|---|---|---|
| See wildlife events | yes | yes | yes | yes |
| See people and vehicle events and photos | no (404) | yes | yes | yes |
| Review and decide | yes (own visible events) | yes | yes | yes |
| Import a card | yes | yes | no | yes |
| Second copy, acknowledge a partial import | no | yes | no | yes |
| Archive and restore own archives | yes | yes | read only | yes |
| Draw and answer audit sample | no | yes | no | yes |
| Reports and Camtrap export | no | yes | no | yes |
| Switch active model | no | no | no | yes |
| Manage users and settings | no | no | no | yes (CLI today) |

The permission policy is provisional and is still to be agreed with the department (README). Additional rules: a ranger cannot open a frame until a real model has finished a detection pass on it (D-065); a pass by mock models does not count, so rangers see no photos in a mock-only project; a person the detector misses is not restricted (stated limit).

**What the model does not cover (stated limits).** Anyone with operating-system access to the project folder can read its files. Disk encryption and OS permissions are the department's responsibility. Sessions are held in memory, so restarting `vanam serve` signs everyone out. D-066 recorded a known gap (the copy step followed links inside an allowed folder); D-078 closed it by listing links as skipped and checking each file's real path, with one remaining gap that needs write access to the source while an import runs. The app does not check that a `backup_roots` folder is on another disk (D-120).

### 7.7 Testing and CI

| Layer | Content | Count (as of 2026-12-27) |
|---|---|---|
| Python | pytest: unit, integration (API, ingest faults, archive, export, restricted-access properties, performance budgets) and contract suites | 1,216 tests collected; stock-weight contract tests skip without weights |
| Web unit | Vitest and Testing Library, including the copy lint | about 312 `it`/`test` cases in source (counted by grep; a run was not repeated for this document) |
| End to end | Playwright specs for review, grid, archive, reports, import, model checks, home, a11y (axe at 1366x768), plus a demo spec | about 77 cases in source (grep count) |
| Static checks | ruff, mypy on `src`, eslint, `tsc --noEmit` | run in CI |
| Release checks | `scripts/check_bundle.py` before build; `scripts/check_dist.py` after `uv build` (one sdist and one wheel; bundle present; no forbidden files; sdist at most 5 MiB; no external URLs; no `figma.com`) | CI steps |

CI (`.github/workflows/ci.yml`) runs on Ubuntu and Windows with Python 3.11 and Node 24: `uv sync --locked`, web lint/typecheck/tests, API-type drift check, web build, bundle check, `uv build`, dist check, ruff, mypy, pytest (time budgets multiplied by 3), and on Ubuntu the offline Playwright run. Actions are pinned by commit SHA. Tests use generated synthetic fixtures; no real camera data is committed.

### 7.8 Deployment

- **Field install (observed procedure).** `uv sync --python 3.11 --extra stock`; `npm --prefix web ci` and `npm --prefix web run build` (once); `vanam models fetch` (about 1.7 GB, needs network once); `vanam init`, `vanam user add`, `vanam serve`. No installer exists, by decision (D-068).
- **Hosted demo.** A static build (`npm run build:demo`) on Vercel at https://vanam-demo.vercel.app. The mock API runs in the browser; the photos are 57 resized public photos with credits on a Photo credits page; nothing is stored on a server; `web/vercel.json` sets a CSP, nosniff, frame denial and no-referrer, and rewrites photo routes. The sign-in logins are public mock data documented on the demo sign-in page.

## 8. AI and machine-learning

### 8.1 What the models do, and what they do not

| The models do | The models do not |
|---|---|
| MegaDetector draws boxes labelled animal, person or vehicle on each frame, with a score. | Identify species (MegaDetector has no species output) or individual animals. |
| SpeciesNet suggests a species, genus, family or "blank" label for a frame, with a score, after a country filter. | Know what is true. Its scores are not probabilities; on field photos the top score is a poor guide (section 8.3). |
| Vanam fuses these into per-event suggestions and a "Confident suggestion" or "Needs a careful look" chip. | Decide anything. Every event goes to a person; the chip is a hint (D-212). |
| An optional rule can mark events "Model says empty" and a local list can offer Indian species. | Delete, archive or accept anything without a human act, unless an officer turns on a rule that is off by default. |
| Face detection or recognition | **Not built.** No face model exists in the product. |

The published models are used unmodified. Nobody has measured how they do on the owner's cameras or species. The stock-model contract suite (26 tests when last recorded, HANDOFF 29 Nov) checks the adapters, not model quality.

### 8.2 Evaluation method

`vanam eval` runs the stock detector and classifier over a labelled public set and scores each photo against its label. It needs no project folder (RUNBOOK, "Evaluate on a labelled set").

- **Set.** 2,024 images, 39 species classes plus 300 empty frames (`eval/MANIFEST.csv`; `eval/ATTRIBUTION.md` gives author, licence and source for each). 704 camera-trap frames from WCS Camera Traps (Indonesia, Laos, Kenya, Madagascar, a few Bolivia; not India) and 1,320 daytime iNaturalist field photos (mostly one animal, mostly well framed). Licences: CC-BY-4.0 1,220; CDLA-Permissive-1.0 704; CC0-1.0 100.
- **Split.** `tune` 1,025 photos and `test` 999 (849 animal, 150 empty). Splits are deterministic and leak-free: whole groups go to one side (field photos by author and date; camera traps by site). The `test` split is locked: never used to choose a setting; reported once.
- **Variants.** `baseline` classifies a crop of each box with no country filter (behaviour before D-180); `fixed` classifies the whole frame with the country filter (the current default). The two changes moved together, so a gain cannot be credited to either one.
- **Outcomes.** *exact* (top-1 is the species; SpeciesNet's split labels count), *rolled-up* (top-1 is a genus, family or order containing the species, for example "cervidae family" for a chital), *wrong*, *blank*, *no detection*. Rolled-up is not a species answer.
- **Exclusions audit.** On the owner's request, bad rows were removed and the existing results re-scored without re-running a model (`--rescore --exclude eval/EXCLUDED.csv`). 430 of 2,024 rows (21.2%) were excluded: not_the_animal 166, tiny_or_partial 161, dead_animal 83, mislabelled 13, not_empty 6, duplicate_or_leak 1. One reviewer (an AI assistant, not a domain expert) looked at thumbnails; subtle mislabels were not caught. The reviewer picked folders to scrutinise first from species the earlier run flagged, so exclusions are weighted toward species that scored badly. Both before and after tables are kept because excluding rows can make numbers look better.
- **No headline number.** The report deliberately gives no single accuracy figure.
- **Hardware.** RTX 5050 Laptop GPU (CUDA), country `IND`, classify floor 0.1, run 2026-12-27.

### 8.3 Measured results (observation on a public proxy set)

All figures are from `docs/MODEL_EVAL.md`. They are **not** validation for any Indian camera, and none is an accuracy claim. n is the number of photos. No confidence intervals were computed; per-species n is small (about 12 camera-trap and 25 field photos per species per split).

**(a) Animal photos, `fixed` against `baseline`, all rows (before exclusions).**

| Split | Source | n | baseline exact | fixed exact | baseline exact or rolled-up | fixed exact or rolled-up |
|---|---|---|---|---|---|---|
| tune | camera trap | 207 | 83 (40.1%) | 154 (74.4%) | 83 (40.1%) | 168 (81.2%) |
| tune | field photo | 668 | 47 (7.0%) | 82 (12.3%) | 57 (8.5%) | 323 (48.4%) |
| test | camera trap | 197 | 66 (33.5%) | 139 (70.6%) | 67 (34.0%) | 153 (77.7%) |
| test | field photo | 652 | 33 (5.1%) | 93 (14.3%) | 39 (6.0%) | 308 (47.2%) |

Most of the field-photo "exact or rolled-up" gain is family-level answers, not species answers. Per photo, `fixed` gained 177 camera-trap and 549 field photos that `baseline` missed and lost 6 and 14.

**(b) After removing the 430 excluded rows.**

| Split | Source | Variant | n after | exact after | exact or rolled-up after |
|---|---|---|---|---|---|
| tune | camera trap | baseline | 177 | 78 (44.1%) | 78 (44.1%) |
| tune | camera trap | fixed | 177 | 141 (79.7%) | 154 (87.0%) |
| tune | field photo | baseline | 482 | 45 (9.3%) | 55 (11.4%) |
| tune | field photo | fixed | 482 | 76 (15.8%) | 292 (60.6%) |
| test | camera trap | baseline | 168 | 65 (38.7%) | 66 (39.3%) |
| test | camera trap | fixed | 168 | 130 (77.4%) | 141 (83.9%) |
| test | field photo | baseline | 473 | 33 (7.0%) | 39 (8.2%) |
| test | field photo | fixed | 473 | 86 (18.2%) | 284 (60.0%) |

{{diagram:eval-bars}}

Figure 4. Exact recall of `fixed` on the locked `test` split, before and after exclusions, from the tables above. Proxy set; not accuracy for any camera.

**(c) Empty frames (all camera-trap, one source: WCS forest frames).** An animal false alarm is any animal detection at or above 0.5.

| Split | Empty frames | False alarm | Classifier then named an animal (baseline / fixed) | Person >= 0.5 | Vehicle >= 0.5 |
|---|---|---|---|---|---|
| tune | 150 | 81 (54.0%) | 1 / 7 | 5 | 0 |
| test | 150 | 74 (49.3%) | 0 / 3 | 4 | 0 |

About half of empty frames carry an animal box at or above 0.5. Ten of them were opened and are truly empty forest frames. The cause is real detector hits on forest clutter (median box 0.75% of the frame, median score 0.63 against 0.96 for animals, D-190); a letterbox variant gave the same numbers on `tune` (56.0% against 54.0%). After exclusions the six empty frames that contain an animal were removed; the false-alarm rate was essentially unchanged (54.8% and 49.3%).

**(d) Empty-frame rule (D-190, eval only; chosen on `tune`, `test` run once).** Rule: an animal box at or above 0.4 counts, unless the whole-frame classifier's top-1 is blank at 0.9 or more and the highest-scoring box is below 0.7.

| Split | Source | Empty n | False alarms before | after | Animal n | Found before | Found after |
|---|---|---|---|---|---|---|---|
| tune | camera trap | 150 | 54.0% (81) | 28.0% (42) | 207 | 99.5% (206) | 98.6% (204) |
| tune | field photo | 0 | n/a | n/a | 668 | 90.7% (606) | 88.9% (594) |
| test | camera trap | 150 | 49.3% (74) | 24.0% (36) | 197 | 99.0% (195) | 98.0% (193) |
| test | field photo | 0 | n/a | n/a | 652 | 90.8% (592) | 90.2% (588) |

"Found" means any animal box counts, not species correctness. The four rule values were fitted on 150 `tune` empties. Against the old floor (any box at or above 0.1) recall was 100% camera trap and 99.0% field photo on `tune`, so the loss against that floor is larger than shown. A sanity run through the app path (D-220, 112 `tune` photos, one event each) marked 26 of 50 empties "model says empty" and none of 50 animal photos; it checks the wiring, not the rule, because the rule values were chosen on those photos.

**(e) Local species suggestions (D-200 to D-204).** For photos whose top-1 is a rolled-up label (`tune` 229, `test` 209): hit means the true species is in the pick-list.

| Split | Rolled-up n | Full list hit (mean length) | First 3 hit (mean length) | First 5 hit (mean length) |
|---|---|---|---|---|
| tune | 229 | 229 (100.0%) (7.0) | 199 (86.9%) (2.8) | 221 (96.5%) (4.6) |
| test (run once) | 209 | 209 (100.0%) (7.2) | 193 (92.3%) (2.8) | 206 (98.6%) (4.4) |

The 100% full-list hit is by construction, not a finding: the list of 77 species was written by hand knowing which species the set holds, and has not been reviewed by a wildlife expert. Species missing from the list can never be suggested. Class-level answers produced lists up to 71 species, so the cap matters.

**(f) Confidence routing (D-210).** Rule: species-level label, top-1 score at least 0.60, margin at least 0.60 (placeholders chosen on `tune`).

| Split | Source | Answered | Confident | Coverage | Exact among confident | Exact among the rest |
|---|---|---|---|---|---|---|
| tune | camera trap | 177 | 138 | 78.0% | 92.8% (128) | 33.3% (13/39) |
| test | camera trap | 168 | 130 | 77.4% | 88.5% (115) | 39.5% (15/38) |
| tune | field photo | 482 | 79 | 16.4% | 50.6% (40) | 8.9% (36/403) |
| test | field photo | 473 | 86 | 18.2% | 52.3% (45) | 10.6% (41/387) |

On camera traps the top-1 score is a rough guide (the 0.95 to 1.00 bin was exact 76 to 80% of the time); on field photos it is not (exact 16 to 17% in the top bin). Of 153 empty-frame false alarms the rule marks 2 and 0 as confident.

**(g) Small observations.**

- *12-photo sanity run (D-180, `docs/MODEL_EVAL_SANITY.md`).* Chosen because they were mislabelled in the demo, so selection-biased. The two night leopard frames moved from jaguar to leopard; a peacock from "human" to Indian peafowl; one leopard frame did not improve (whole frame said blank 0.31, while the detector still found 3 boxes), showing that whole-frame classification can lose a small animal. 12 whole frames classified in 1.4 s on the GPU after load.
- *Stock run on the 48 demo photos (CPU, one laptop, `docs/STOCK_MODEL_RUN.md`).* Analysis took 537.6 s, about 11 s per photo on CPU in the older crop mode. No photo came back with zero detections; the nine "empty" US photos still received animal boxes at 0.4 to 0.8. Not accuracy.
- *Timing in `vanam eval` (GPU, excluding model load).* `baseline` 30.7 min (0.91 s per photo, about 23 boxes classified per photo, cold file cache); `fixed` 3.2 min (0.095 s per photo). One machine, one run.
- *Burst settings (`docs/MEASURE.md`).* A script compares policy variants on a US sample (LILA Caltech Camera Traps); the config comments report that classifying the highest-scoring 2 boxes per burst was about 9 times quicker with no species accuracy lost on 150 bursts. This was not re-run for this document and is not validated for Indian cameras, so the setting stays off. A peer-reported fine-tuned detector scored AP 0.735 against 0.740 for stock on one frozen 2,000-image set and was not adopted; that result was not reproduced here (HANDOFF).

### 8.4 Known failure patterns (`fixed`, from opening about 10 images per pattern)

| # | Pattern | Cause class |
|---|---|---|
| 1 | Non-animal "field photos": dung, pellets, quills, a pen or GPS unit; porcupine and chinkara rows near zero exact recall for this reason | Data-set problem (removed in the exclusions audit) |
| 2 | Dead animals; tiny or far animals | Data-set problem, partly; some live animals were also wrong (a jungle cat answered "lion" or "domestic cat") |
| 3 | Domestic goat and sheep returned as wild goat (15 of 20 test camera-trap goats, 7 of 22 sheep) | Model limit and label ambiguity |
| 4 | Gaur and wild water buffalo returned as domestic cattle (43 of 100 photos) | Model limit |
| 5 | Look-alikes: grey junglefowl as red junglefowl (9 of 25 test), bonnet macaque as long-tailed macaque, Indian fox as red fox; the country filter turns blocked species into family answers (chital becomes "cervidae family" because the top pick was white-tailed deer) | Model limit |
| 6 | Camera-trap flare, close-ups, partial bodies; leopard frames are all exact or rolled-up, only about half exact (`baseline` said jaguar for all 25; under the filter that becomes "cat family") | Data and hardware |
| 7 | Species that are not model classes (Indian hare, blackbuck, Indian fox, chinkara) can never be exact | By design |
| 8 | Empty-frame false alarms from the detector: about half of empty frames | Detector |

Species never exact in either split: rhesus macaque, jungle cat, nilgai, sloth bear, wild water buffalo, smooth-coated otter, bonnet macaque, mongoose, plus the four non-classes and the smallest-n species. Rows with small kept n (porcupine 4, rusty-spotted cat 6, small Indian civet 9, black bear 3) are anecdotes, not estimates.

### 8.5 ML roadmap (proposed)

1. **Collect the first real evidence (Phase 0).** Frame-labelled calibration and an independent frozen test sample on the department's own data, with uncertainty (PHASE0 sections 3, 4). Without it, no threshold is anything but a placeholder.
2. **Fine-tuning on ranger decisions.** The repository already exports a dataset from permission-allowed, unrestricted events (`vanam export dataset`), keeps event labels weak, and keeps frozen test labels local. A fine-tuned candidate package would enter through registration, trusted prediction sets, an offline comparison and manual activation with rollback. No candidate package has been received or contract-tested.
3. **Expert review of the local species list** (77 species) and of the species priority list (`eval/SPECIES_PRIORITY.md`).
4. **Uncertainty routing.** Replace placeholder limits (0.60 score and margin) with limits set on local labelled frames; consider `fuse_v2` with temperature and abstain limit fitted on labelled bursts (`scripts/research_eval.py`).
5. **Detector behaviour on dense forest.** The empty-frame false-alarm rate is a detector issue; options named in the repository are the empty-frame rule (built, off) and a detector better matched to tropical forest. Neither has local evidence.
6. **Replace the GPL/AGPL chain** if the licence review requires it (D-043).

## 9. Data governance, privacy and ethics

| Topic | Position in the repository | Open point |
|---|---|---|
| People photos | Frames with a person or vehicle detection are restricted and hidden from `ranger` on the server, including direct URLs; refused ones answer 404. No face detection or recognition exists. | The person detector can miss a person; such a frame is not restricted (stated limit, D-065). Who may see restricted imagery is to be agreed with the department. |
| Protection events | People and vehicle events go first in the queue for roles that may see them. | Operating threshold `protection_conf` (0.2) is a placeholder. |
| Authority over data | An `allowed` flag is a recorded permission state, not proof of legal authority (PHASE0). | The department must record who owns images, who may view restricted imagery, who may approve training use and whether any export may leave the machine. |
| Data location | All data stays in the project folder on the local machine. The app is loopback only. | Disk encryption and OS permissions are the department's job. Second copies go to another disk. |
| Training use | Only permission-allowed, unrestricted events enter a dataset export. Nothing is sent to anyone without separate department permission. | Not exercised with real data. |
| Exports | Camtrap DP and reports exclude restricted media. | A Camtrap DP package can still reveal locations and times; who may share it is the department's decision. |
| Evaluation data | Only public images with licences on a whitelist (CC0, CC-BY, CC-BY-SA, public domain, CDLA-Permissive); the images are not committed; attribution is generated per image (`eval/ATTRIBUTION.md`). | Label quality was not independently audited (section 8.2). |
| Demo data | 57 resized public photos with authors, licences and links in `demo-data/MANIFEST.csv`, `demo-data/ATTRIBUTION.md` and the demo's Photo credits page; model output in the hosted demo is mock. | CC BY-SA images carry share-alike terms; keep credits attached to any reuse. |
| Dataset licences | LILA WCS Camera Traps: CDLA-Permissive-1.0 (704 images). GBIF/iNaturalist field photos: CC BY 4.0 or CC0 (1,320 images). One optional component (IND-ADS-v1, CC BY-NC 4.0) is non-commercial and for evaluation only. | Keep the non-commercial caveat whenever the stack is described as open. |
| Model licences | Code and weight licences differ by component; MDV6 weights are listed as CC BY 4.0 on Zenodo (D-043 treats it as the working assumption until verified); SpeciesNet is Apache-2.0 [S3]. | Licence review before any distribution (D-068). No legal conclusion is drawn here. |
| Ethics of automation | Nothing is hidden or accepted for the reviewer; mock output is labelled; counts say what they leave out (D-221). | The "Model says empty" rule moves events out of the default queue; a ranger who never opens that tab will not see a missed animal (D-220 states this trade). |

## 10. Success metrics (proposed, all to be measured in pilot)

No target is claimed as achieved, and no target value is proposed here: targets must be set with the division after a baseline is measured. Each metric below has a measurable definition.

| ID | Metric | Definition | Data source | Status |
|---|---|---|---|---|
| M-01 | Time to first review-ready list | Minutes from inserting a card to the first event appearing in the review queue, per card size, recorded with machine and hardware details | `import_batch`, `job` and event timestamps; `vanam benchmark` JSON | To be measured in pilot |
| M-02 | Import integrity | Share of cards where every source file has a ledger row and, after `vanam verify`, a matching hash | Ledger, `verify_run` | To be measured in pilot (the design aims at 100%; unproven on real cards) |
| M-03 | Share of events reviewed | Events with a standing human decision divided by all detection events, per week and per camera | `review_action` | To be measured in pilot |
| M-04 | Reviewer time per event | Seconds from opening an event to a decision, with Undo rate (decisions undone divided by decisions) | Usability timing sheet (`docs/usability/g6-timing-sheet.csv`), `review_action` | To be measured in pilot |
| M-05 | Reviewer agreement | Agreement between first and second review on the blind sample, with its interval | `second_review` | To be measured in pilot |
| M-06 | Suggestion acceptance | Share of decisions that accept the top suggestion, split by chip (confident or careful) | `review_action`, `confidence_band` | To be measured in pilot; not a quality measure |
| M-07 | False-empty rate observed in audits | Animal, person or vehicle found in the random audit of archived photos, with the exact 95% interval and the audit's denominator; reported for the archived subset only | `audit_log`, `archive_decision` | To be measured in pilot; sample size and limit must first be set (D-093) |
| M-08 | Model-says-empty reversals | Events put back from "Model says empty" divided by events listed there | `empty_decision` | To be measured in pilot, only if the rule is turned on |
| M-09 | Miss rate on a labelled local frame sample | Missed-animal frames over animal frames on an independent frozen sample drawn independent of model confidence, with a Wilson or exact interval and clustering caveats | Phase 0 sample and `vanam calibrate` outputs | To be measured in pilot |
| M-10 | Office capacity | Import, extraction, analysis, review and backup times on the department's hardware | `vanam benchmark` | To be measured in pilot |
| M-11 | Adoption signals | Number of ranges with a working project, active users per month, cards imported per month | Pilot logs | To be measured in pilot; no claim now |
| M-12 | Usability | Task success and errors for rangers on representative tasks; Tamil is not tested because it is out of scope | Usability pack in `docs/usability/` | Pack ready; session not run |

Reporting rules for these metrics: always give the denominator; separate the archived subset from overall misses; say when a figure comes from the mock models (not valid); never describe a pilot figure as accuracy or as a saving unless the baseline was measured the same way.

## 11. Roadmap

Phases reflect the real state of the repository. Owners and dates are **TBD**; they need the owner's decision.

{{diagram:roadmap}}

Figure 5. Phases and dependencies.

| Phase | Item | Depends on | Owner |
|---|---|---|---|
| **Now** (in the repository) | Core workflow built: import, visits, review, grid, archive and audit, reports, Camtrap DP, model checks, roles, sessions, hosted demo | none | done |
| Now | Keep README, docs and demo consistent with this PRD; record owner decisions in `DECISIONS.md` | owner review of this PRD | TBD |
| **Next** | Licence review of the stock extra's GPL/AGPL packages and weights; decide the distribution route (D-043, D-068) | legal advice | TBD |
| Next | Set real values: `session_idle_minutes`, `session_max_hours`, event gap, audit size and limit, thresholds | department decisions and Phase 0 data | TBD |
| Next | Real SD-card and card-reader hardware tests (imports so far use folders and a synthetic card) | access to cards and readers | TBD |
| Next | Phase 0 trial: authority and consent, frame sample, calibration, hardware benchmark, ranger usability session (`docs/PHASE0.md`, `docs/usability/`) | authorised data and people | TBD |
| Next | Report period filter (not built) | none | TBD |
| Next | Build the four placeholder screens (Detection history, Camera traps, Field guide, Invite) and a dedicated second-review screen; in-app user, camera and project creation | design from Figma; permission policy agreed | TBD |
| Next | Expert review of the 77-species local list | a wildlife expert | TBD |
| **Later** | Fine-tuning on ranger decisions with a registered candidate, trusted evaluation, manual activation | Phase 0 data and permission to train | TBD |
| Later | Replace the GPL/AGPL chain if the licence review requires it | licence review result | TBD |
| Later | Second interface language (Tamil is out of scope now) | native review and an owner decision | TBD |
| Later | Installer or packaged distribution | licence review (D-068) | TBD |
| Declined | Colour and contrast fixes to the Figma design: the owner chose to keep the design exact, so axe `color-contrast` findings on Home and Import stay as a documented baseline | n/a | owner decision |

Browser upload already has caps (500 files, 64 MiB per file, 512 MiB per upload); they are code constants, and whether they suit real programmes is unverified.

## 12. Risks and mitigations

| ID | Risk | Likelihood / impact (judgement) | Mitigation in place or proposed |
|---|---|---|---|
| R-01 | A reviewer trusts a confident wrong suggestion (confident errors are common: goat as wild goat, gaur as cattle) | High / High | Nothing pre-ticked; scores labelled as not probabilities; routing never decides; training and the pilot should measure agreement (M-05, M-06). |
| R-02 | Missed animals through the empty-frame rule or auto-archive | Medium / High | Both off by default; rule keeps events reachable and reversible; audit of archived photos; calibration gate. Still no local evidence. |
| R-03 | Person or vehicle not detected, so imagery is not restricted | Medium / High | Restriction depends on the detector; consider a lower `protection_conf` (the placeholder is 0.2); OS permissions; a department review of the permission policy. |
| R-04 | Licence conflict (GPL/AGPL chain, weight licences) blocks distribution | Medium / High | No installer (D-068); source-only with notices; study of alternatives (D-043). |
| R-05 | No field test: SD-card readers, real Windows environments, large cards, power and heat | High / Medium | Hardware tests and Phase 0 benchmark are in the roadmap. |
| R-06 | Models perform worse on Indian forest cameras than on the proxy set (night infrared, dense cover, species not in the model) | High / High | Public proxy numbers are labelled as such; local calibration is required before any operating limit. |
| R-07 | Data authority and consent are unclear; images cannot be used | Medium / High | Phase 0 step 1 records authority before any work. |
| R-08 | Interface is English only; rangers may prefer another language | Medium / Medium | Tamil deferred by decision (D-067); catalogue structure allows later work with native review. |
| R-09 | Single-maintainer and bus-factor risk; sustainability unclear | High / Medium | Documentation and decision log; open source licence; funding options in section 5.5 are not decided. |
| R-10 | Sessions held in memory and loopback-only: no multi-user server; a second user needs the same machine | Medium / Low | Design choice; revisit only if pilots ask for shared use. |
| R-11 | Over-reading of outputs (counts read as animal counts or as quality claims) | Medium / High | "Detection events" wording everywhere; copy lint; report footer; counts say what they leave out. |
| R-12 | Accessibility gaps (contrast) remain by owner choice | Certain / Low to medium | Documented baseline; revisit if a department requires WCAG conformance. |
| R-13 | Dependency drift or breakage (PytorchWildlife, speciesnet, torch for new GPUs) | Medium / Medium | Pinned versions and lock file; weights pinned by hash; CUDA 12.8 note for RTX 50xx. |
| R-14 | Market assumptions are wrong (competing tools or an official platform already used) | Unknown / Medium | Competitive review is incomplete (section 5.2); discovery interviews before investment. |

## 13. Open questions and decisions needed from the owner

1. **Pilot partner and data authority.** Which department or organisation, which range, who signs the data authority record (PHASE0 section 1)?
2. **Licence route.** Source-only, replace the GPL/AGPL chain, or another route? Who obtains legal advice? (D-043, D-068)
3. **Operating values.** Session idle and maximum times; event gap; audit sample size and miss-rate limit; whether `protection_conf`, `suggest_min_score` and the 0.60 confidence limits stay as they are until local calibration.
4. **Permission policy.** Confirm or change the role table in section 7.6, especially who may see people photos and who may run second copies.
5. **Empty-frame rule.** Should the pilot turn it on? The proxy-set trade is about one point of recall on camera traps for roughly halving false alarms (section 8.3d).
6. **Local species list.** Who reviews the 77 species? Which states first?
7. **Tamil.** Remain out of scope? If it returns, who is the native reviewer?
8. **Commercial model.** Is Vanam to stay free and open, or to fund support through grants or paid services? No pricing exists in the repository.
9. **Unbuilt screens.** Which of Detection history, Camera traps, Field guide, Invite and a dedicated second-review screen come first for the pilot?
10. **Report scope.** Is a period filter needed before the first pilot report?
11. **Contrast.** Keep the Figma design exact even if a department requires accessibility conformance?
12. **Market inputs.** Who supplies the numbers in section 5.3 (ranges, cameras, photos per camera-day, reviewer hours)?
13. **Branch state.** The older handoff note (`docs/HANDOFF.md`, 29 Nov) describes unmerged feature branches; since then `main` became the trunk (D-067). Archive or update that note so it does not mislead.

## 14. Glossary

| Term | Meaning |
|---|---|
| Camera trap | A motion-triggered field camera that records photos or video. |
| Card | An SD card from a camera trap; the unit of import. |
| Capture | One occurrence of a file on a card: a media item at a path, camera and time. |
| Frame | One still image to analyse; a video yields several. |
| Detection | A box with a class (animal, person, vehicle) and a score from the detector. |
| Detection event (visit) | Photos and video stills of one camera taken close together, grouped by a time gap. A count of these is not a count of animals. |
| Suggestion | The model's proposed label for an event, never a decision. |
| Review action | A person's decision (accept, change, empty, set aside, undo); append-only. |
| Restricted | Events or photos with a person or vehicle, hidden from roles without permission. |
| Archive | A database state that moves an event out of the default view; files never move. |
| Audit | A random sample of archived photos re-examined by a person. |
| Rolled-up label | A genus, family or order label returned when the model cannot or may not name a species. |
| Geofence | SpeciesNet's country filter for which species may be named. |
| Mock model | Fake, opt-in model used for tests and trials; labelled and refused by reports. |
| Camtrap DP | Camera Trap Data Package, an open exchange standard with Deployments, Media and Observations tables [S9]. |
| MegaDetector / MDV6 | The detector model family; MDV6-apa-rtdetr-e is the variant in use. |
| SpeciesNet | Google's species classifier, version 4.0.3b in use. |
| Proxy set | The public evaluation set; stands in for field data and is not the owner's cameras. |
| Tune / test | The two evaluation splits; `test` is locked. |
| Phase 0 | The planned supervised local trial that gathers real-data evidence. |
| G8 | The Phase 0 gate; not passed. |
| M-STrIPES | Mobile application used in India's tiger monitoring (named in [S1]). Vanam makes no interoperability claim. |
| D-number | A numbered entry in `docs/DECISIONS.md`. |

## 15. Appendices

### Appendix A. Decision index

Source: `docs/DECISIONS.md`. Numbers D-059 to D-061 were used on open draft branches and do not appear. Entries are grouped by theme with a one-line paraphrase of each title; read the entry for its reasons and limits. D-numbers in the 001 to 058 range were written during the original build and some were later narrowed by later entries (for example D-009 by D-070).

| Theme | Decisions |
|---|---|
| **Ingest and integrity** | D-001 repo layout at the root. D-002 `tzdata` for Windows time zones. D-003 what "the same card imported twice" means (flagged). D-004 `backup_copy` table. D-005 media identity immutable, probe fields fill once. D-006 extra no-delete triggers. D-008 crash leftovers adopted, deleted (temp only) or quarantined. D-009 resume identity. D-010 concurrency and dead-process detection. D-012 batch-scoped verify and backup. D-013 audit granularity. D-014 fixtures are generated. D-016 ingest does not decode media. D-017 directory fsync on POSIX only. D-018 CLI exit codes. D-033 lock waits briefly (Windows). D-070 an import resumes only the same card. D-071 a bad file is a problem, never a stop or a skip. D-072 "already in the project" needs the stored original. D-073 decisions saved in real transactions. D-075 unfinished imports stay out of reports. D-076 same card proven only by finished photos on the same volume. D-077 a duplicate is a claim about stored content. D-078 links on a card are listed, never followed. D-079 ffprobe and ffmpeg from PATH only, local files only. |
| **Time and clocks** | D-007 timestamps deferred to M2. D-019 capture time stored with provenance. D-020 only `DateTimeOriginal` for images. D-021 accepted EXIF formats. D-022 video container time is UTC by default. D-023 `fs_fallback` uses card mtime. D-024 clock-offset rules. D-025 camera assignment after ingest. |
| **Analysis and models** | D-015 tools missing on the dev machine. D-026 `frame_analysis` table. D-027 what "unanalysed" means. D-028 analysis unit and video. D-029 pipeline enforces the model contract. D-030 mock adapters. D-031 `classify_min_conf` must be set. D-032 `model_run.adapter`. D-034 frame recovery regenerates files, never removes rows. D-040 stock model adapters. D-042 detector loads the Apache RT-DETRv2 subtree directly. D-051 and D-052 crop semantics and the always-crop baseline. D-056 burst reuse gate (off, flagged). D-057 opt-in speed options. D-058 `fuse_v2` with abstain (off). D-161 detector weights hash-checked before load. D-170 real models are the default, mock is opt-in. D-171 sample data is a separate, optional path with cached results. D-180 country filter and whole-frame input. |
| **Events and review** | D-035 event grouping and `fuse_v1`. D-036 grouping conservatism and placeholder gate. D-037 unknown-camera conservatism and coverage marking. D-038 review app v0 mechanics. D-053 review UI returns to React plus JSON API. D-054 grid triage. D-055 a new card only adds events. D-080 to D-083 Visits page (shows detection events, "Prepare visits", ranger limits, counts visits and files not animals). D-130 a decision needs photos the caller may open. D-131 note with a decision. D-132 event history. D-133 queue states and counts. D-134 "all frames agree". D-135 model name on suggestions. D-136 "Visit N of M". D-137 photo count on queue rows. |
| **Archive and audit** | D-039 auto-archive policy. D-041 auto-archive hardening. D-090 manual archive as an event state. D-091 what counts as a possible empty. D-092 roles in the archive. D-093 audit sample size and limit not configured until the division sets them. D-094 random audit. D-095 exact interval compared at its upper end. |
| **Reports and export** | D-074 reports use the latest human decision. D-100 Reports screen calls existing exports. D-101 who uses reports. D-102 where web reports live. D-103 no report on mock results. D-141 range report separates person archives from automatic ones. D-160 spreadsheet formulas neutralised in CSV. D-163 report downloads keep the session token. |
| **Security and access** | D-011 users, scrypt, acknowledgement. D-062 only requests addressed to the app itself. D-063 loopback only and security headers. D-064 server-side sessions and a second secret for writes. D-065 who may open a photo. D-066 web imports only from configured folders; rangers may import. D-082 what a ranger's Visits page may give away. D-162 what a browser may be told and who may stop an import. |
| **Import actions in the web app** | D-120 second copy and check. D-121 stop and acknowledge. D-122 what Home and notices count. D-142 import list carries a second-copy summary. |
| **Learning loop and evaluation** | D-045 persisted split groups and conservative invalidation. D-046 label datasets, frozen labels stay local. D-047 frame-labelled calibration. D-048 candidate registry, offline comparison, manual activation. D-049 Phase 0 pack and measured benchmark. D-050 box labels and independent review. D-110 Model checks shows records and their limits. D-111 only an admin switches models. D-190 empty-frame false alarms and the eval-only blank rule. D-200 to D-204 optional local species suggestions (list, when and what, ordering, eval). D-210 confidence routing rule. D-211 `confidence_band`, badge and order. D-212 routing never decides. D-220 empty-frame rule in the app. D-221 counts say what they leave out. |
| **Product line, licence, language** | D-043 AGPL and GPL exposure of the stock extra; distribution unknown. D-044 Tamil strings stay English until native review. D-067 one product line; Figma web app is the only UI; Tamil out of scope for now. D-068 no installer before a licence review. D-140 release checks are real CI steps. D-143 packages contain the web bundle. D-150 the old `frontend/` is removed. |

### Appendix B. Evaluation tables

**B.1 Per species, `fixed` variant, tune and test pooled: n and exact or rolled-up recall, before and after exclusions.** Source: `docs/MODEL_EVAL.md` ("After removing bad rows"). Small kept n are anecdotes, not estimates.

| Species | n (before to after) | Exact before to after | Exact or rolled-up before to after |
|---|---|---|---|
| Asian elephant | 50 to 38 | 32.0% to 42.1% | 56.0% to 73.7% |
| Blackbuck | 50 to 44 | 0.0% to 0.0% | 58.0% to 65.9% |
| Bonnet macaque | 50 to 45 | 0.0% to 0.0% | 54.0% to 60.0% |
| Chinkara | 50 to 22 | 0.0% to 0.0% | 42.0% to 77.3% |
| Chital | 50 to 43 | 10.0% to 11.6% | 86.0% to 93.0% |
| Common palm civet | 50 to 19 | 6.0% to 0.0% | 12.0% to 10.5% |
| Dhole | 50 to 44 | 62.0% to 70.5% | 70.0% to 79.5% |
| Gaur | 50 to 44 | 30.0% to 31.8% | 32.0% to 34.1% |
| Golden jackal | 50 to 39 | 4.0% to 5.1% | 66.0% to 74.4% |
| Grey junglefowl | 50 to 44 | 2.0% to 2.3% | 16.0% to 15.9% |
| Grey langur | 50 to 45 | 44.0% to 48.9% | 76.0% to 80.0% |
| Indian grey mongoose | 50 to 41 | 0.0% to 0.0% | 56.0% to 68.3% |
| Indian hare | 50 to 25 | 0.0% to 0.0% | 40.0% to 72.0% |
| Indian peafowl | 50 to 41 | 28.0% to 34.1% | 64.0% to 73.2% |
| Indian crested porcupine | 50 to 4 | 4.0% to 50.0% | 6.0% to 50.0% |
| Jungle cat | 50 to 33 | 0.0% to 0.0% | 24.0% to 27.3% |
| Leopard | 50 to 34 | 38.0% to 55.9% | 72.0% to 100.0% |
| Muntjac (barking deer) | 50 to 40 | 68.0% to 77.5% | 92.0% to 97.5% |
| Nilgai | 50 to 40 | 0.0% to 0.0% | 26.0% to 32.5% |
| Red junglefowl | 50 to 37 | 38.0% to 48.6% | 64.0% to 78.4% |
| Rhesus macaque | 50 to 48 | 0.0% to 0.0% | 32.0% to 33.3% |
| Sambar | 50 to 46 | 64.0% to 67.4% | 84.0% to 87.0% |
| Sloth bear | 50 to 33 | 0.0% to 0.0% | 58.0% to 87.9% |
| Smooth-coated otter | 50 to 43 | 0.0% to 0.0% | 70.0% to 79.1% |
| Tiger | 50 to 42 | 78.0% to 92.9% | 78.0% to 92.9% |
| Wild boar | 50 to 46 | 88.0% to 89.1% | 92.0% to 93.5% |
| Wild water buffalo | 50 to 46 | 0.0% to 0.0% | 30.0% to 32.6% |
| Domestic dog | 49 to 42 | 89.8% to 95.2% | 93.9% to 97.6% |
| Striped hyena | 48 to 36 | 66.7% to 77.8% | 77.1% to 88.9% |
| Domestic cattle | 46 to 41 | 97.8% to 100.0% | 97.8% to 100.0% |
| Indian fox | 46 to 37 | 0.0% to 0.0% | 54.3% to 56.8% |
| Domestic sheep | 44 to 36 | 54.5% to 58.3% | 54.5% to 58.3% |
| Domestic goat | 40 to 28 | 2.5% to 3.6% | 5.0% to 3.6% |
| Small Indian civet | 38 to 9 | 18.4% to 11.1% | 26.3% to 33.3% |
| Clouded leopard | 27 to 20 | 63.0% to 75.0% | 81.5% to 95.0% |
| Rusty-spotted cat | 13 to 6 | 0.0% to 0.0% | 46.2% to 33.3% |
| Four-horned antelope | 11 to 8 | 0.0% to 0.0% | 9.1% to 12.5% |
| Indian pangolin | 8 to 8 | 0.0% to 0.0% | 37.5% to 37.5% |
| Asiatic black bear | 4 to 3 | 0.0% to 0.0% | 75.0% to 100.0% |

**B.2 Rows excluded by reason** (430 of 2,024): not_the_animal 166; tiny_or_partial 161; dead_animal 83; mislabelled 13; not_empty 6; duplicate_or_leak 1. By split and source: test camera trap 31, test field photo 179, tune camera trap 34, tune field photo 186. Per-species exclusion counts are in `docs/MODEL_EVAL.md`.

**B.3 Confidence routing on camera-trap `tune` photos, by score limit** (D-210; 175 to 118 photos, depending on limit).

| Score limit | n | Coverage | Exact | Rolled-up | Wrong |
|---|---|---|---|---|---|
| 0.30 | 175 | 98.9% | 80.6% | 7.4% | 12.0% |
| 0.50 | 168 | 94.9% | 81.0% | 7.7% | 11.3% |
| 0.70 | 152 | 85.9% | 82.2% | 8.6% | 9.2% |
| 0.90 | 118 | 66.7% | 82.2% | 11.0% | 6.8% |
| 0.50, species-level only | 154 | 87.0% | 88.3% | 0 | 11.7% |
| 0.70, species-level only | 138 | 78.0% | 90.6% | 0 | 9.4% |
| 0.90, species-level only | 104 | 58.8% | 93.3% | 0 | 6.7% |

### Appendix C. Repository map

| Path | Content |
|---|---|
| `src/vanam/` | Python package: CLI, ingest, events, analysis, models, review, archive, export, FastAPI app |
| `src/vanam/db/migrations/` | Migrations 001 to 014 |
| `src/vanam/data/` | Local species list (77 species), species names, evaluation species map |
| `web/` | React and TypeScript web app, Vitest unit tests, Playwright e2e, demo build (`hostdemo/`, `vercel.json`) |
| `tests/` | pytest: unit, integration, contract; generated fixtures |
| `docs/` | `DECISIONS.md`, `RUNBOOK.md`, `HANDOFF.md`, `CONTEXT.md`, `PHASE0.md`, `DEMO.md`, `MEASURE.md`, `MODEL_EVAL.md`, `MODEL_EVAL_SANITY.md`, `STOCK_MODEL_RUN.md`, `usability/`, `superpowers/` (spec, plan, notes), this PRD |
| `eval/` | Manifest, exclusions, attribution and species priority for the public evaluation set (images not committed) |
| `demo-data/` | Demo cards, manifest, attribution, cached stock-model results |
| `models/` | Model manifest JSON schema |
| `scripts/` | Evaluation and measurement scripts, synthetic card, release checks (`check_bundle.py`, `check_dist.py`), this document's build script |
| `.github/workflows/ci.yml` | CI on Ubuntu and Windows |

### Appendix D. Sources and unverified facts

Fetched or searched on 2026-12-27. "Opened" means the page was fetched and read; "search result" means only the search engine's summary was seen. Nothing below was independently checked beyond that.

| Ref | Source | Used for | Status |
|---|---|---|---|
| S1 | https://pib.gov.in/PressReleasePage.aspx?PRID=1943922 (Ministry of Environment, Forest and Climate Change press release) | 2022 tiger survey scale | Search result only; the page returned 403 when fetched. **Unverified.** |
| S2 | https://ntca.gov.in/assets/uploads/Reports/AITM/status_of_tiger-copredators-2022.pdf (NTCA/WII report) and news summaries (Deccan Herald, National Herald, DT Next, Udayavani) | Camera locations (32,588 or 32,803), sites (174 or 175), about 47,081,881 photographs, 97,399 tiger photographs, M-STrIPES use | Search result only; sources disagree. **Unverified until the primary report is read.** |
| S3 | https://github.com/google/cameratrapai | SpeciesNet (Apache-2.0, works with MegaDetector, cloud systems named) | Search result only |
| S4 | https://blog.google/company-news/outreach-and-initiatives/sustainability/speciesnet-open-source-ai-wildlife/ ; https://research.google/blog/where-wild-things-roam-identifying-wildlife-with-speciesnet/ | SpeciesNet background; label breadth | Search result only |
| S5 | https://the-field-company-www.pages.dev/blog/camera-trap-software-comparison | Commentary that AddaxAI runs offline after install | Search result only; third-party commentary. **Unverified.** |
| S6 | https://microsoft.github.io/MegaDetector/camera-trap-software/ | Wildlife Insights (cloud, free), AddaxAI/EcoAssist (desktop GUI, free), Timelapse2 (desktop, free) | Opened. The page does not mention TRAPPER, Camelot, Zooniverse, Agouti, eMammal, Conservation AI, SMART or Camtrap DP. |
| S7 | https://timelapse.ucalgary.ca/imagerecognition/ | Timelapse uses AddaxAI recognition files | Search result only |
| S8 | https://microsoft.github.io/MegaDetector/model_zoo/ ; https://microsoft.github.io/MegaDetector/faq/ | MegaDetector code and PytorchWildlife MIT; weight licence varies by variant | Search result only. A Zenodo CC BY 4.0 listing for MDV6 weights was **not confirmed** by search; it is recorded in D-043 from the project's own check. |
| S9 | https://dx.doi.org/10.32942/X2BC8J (Camtrap DP paper, Remote Sensing in Ecology and Conservation 2024) and TDWG/GBIF material | Camtrap DP design: Deployments, Media, Observations; managed in TDWG | Search result only. Platform support for Wildlife Insights is **unverified** (mixed evidence). |
| S10 | https://camelot-project.readthedocs.io/en/stable/introduction.html ; https://gitlab.com/camelot-project/camelot | Camelot is open-source camera-trap data management | Search result only; **licence not confirmed**. |
| S11 | https://trapper-project.readthedocs.io/en/v2/overview.html | TRAPPER v2 docs claim Camtrap DP support | Search result only |
| S12 | https://www.wur.nl/en/research/products-services/agoutieu ; https://docs.agouti.eu/ | Agouti, Camtrap DP export option | Search result only |
| S13 | https://arxiv.org/pdf/2601.15813 | Description of Camelot as storing images and metadata, with AddaxAI for inference | Search result only |
| S14 | https://lila.science/datasets/wcscameratraps | Source of the evaluation camera-trap frames; CDLA-Permissive-1.0 | From `eval/ATTRIBUTION.md`; not re-opened |

**Facts that could not be verified for this PRD**

- All primary national figures for the 2022 survey (locations, photographs, tiger photographs) and the number of physical cameras.
- Features, offline use, roles and privacy, India species coverage and licences of TRAPPER, Agouti, Camelot (licence), Wildlife Insights (roles, India coverage, Camtrap DP support), AddaxAI (Camtrap DP, review features) and Timelapse (Camtrap DP).
- EMammal, Zooniverse, Conservation AI and SMART: nothing was read; they are listed only because they were named in the brief.
- Any figure for the number of ranges, cameras, photos per camera-day, reviewer hours or budgets (not found; section 5.3).
- Current practice of WWF-India, WCS-India, NCF, WII and state forest departments regarding review tools.
- The Zenodo licence for the MDV6 weights (taken from D-043, which says to treat it as CC BY 4.0 until verified).
- Test counts for the web app were counted by grep of `it(` and `test(` calls in source; the web suites were not run for this document because dependencies were not installed in the build environment. The Python count (1,216) is from `pytest --collect-only` on commit 1522910.
