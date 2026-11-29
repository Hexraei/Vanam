# UI Foundation and Review Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the server-rendered review pages with a React app (shell, login, queue, review screen, blind second review) on a FastAPI JSON API. These are Phases 1 and 2 of the design.

**Architecture:**
- **Backend:** FastAPI keeps the existing HMAC session cookie and moves CSRF to a header. JSON routes live under `/api` in `src/vanam/web/api/` and call the existing domain modules (`vanam.review`, `vanam.second_review`). A new `vanam.species` module gives label display, search and normalisation.
- **Frontend:** a Vite/React/TypeScript app in `frontend/`. It builds into `src/vanam/web/static/`, and FastAPI serves it with an SPA fallback.

**Tech Stack:**
- Python 3.11, FastAPI, SQLite, pytest.
- Node 24, Vite, React 19, TypeScript, React Router, TanStack Query.
- Tailwind CSS, Radix UI, Lucide, `@fontsource/noto-sans-tamil`.
- Vitest + Testing Library; Playwright + `@axe-core/playwright`.

**Spec:** `docs/superpowers/specs/2026-11-29-ui-ux-design.md`. Read it with this plan. The domain spec is `docs/CONTEXT.md`.

## Global Constraints
- **Where to work:** the worktree `D:\vanam-m4`, branch `ui-ux-design` (based on `m4-video-events`).
- **Commits:** as `Navin Venkatesan <228300548+Hexraei@users.noreply.github.com>`, with no co-author lines. No pushes to `main`, no merges, no PRs. Push only when Navin asks.
- **Quality bar before every commit:**
  - `uv run pytest -q && uv run ruff check src tests scripts && uv run mypy src`;
  - plus, from Task 4 on, `npm --prefix frontend run check && npm --prefix frontend test -- --run`.
- **Offline:** no CDN, network font or external URL in anything served. Fonts and icons are bundled.
- **Layout:** every screen works at **1366×768** with no horizontal scroll; click targets ≥ 44 px; AA contrast; colour never the only signal.
- **Colours** (Tailwind theme tokens):
  - `bg #F7F7F4`, `surface #FFFFFF`, `ink #1B1F1A`, `muted #5E655C`, `line #E3E5DF`;
  - `accent #1F6B3A`, `protect #B3261E`, `attn #8A5A00` on `attnBg #FFF4DB`, `imageBg #E6E6E3`.
  - Base font 16 px; Tamil line-height 1.6; motion at most 120 ms, none on decide→next.
- **Copy rules (CONTEXT §12):**
  - never show a score as a probability; the score tooltip is exactly `model score, not a probability`;
  - the mock strip shows on every page while any `model_run.is_mock=1` exists, can't be dismissed, and reuses the `mock_banner` catalogue string;
  - no paragraphs of instructions.
- **Tamil (D-044):** Tamil strings and `species.common_ta` are shown only where `ta_verified=1`. Until then the Tamil choice renders English, and the language menu says `Tamil text awaiting review`. `ta.json` stays ASCII; the existing test enforces this.
- **Restricted imagery:** only `review.RESTRICTED_VIEW_ROLES` (`protection`, `admin`) receive restricted events, frames or thumbnails. Other roles get **404** for those events and **403** for their images.
- **Review semantics (CONTEXT §7A.3, spec "Review screen"):**
  - nothing is pre-ticked;
  - only suggestions the reviewer actively marks Wrong become `event_rejection` rows;
  - "Can't tell" is `reject` with no labels;
  - box links are allowed only with `correct` and exactly one label.

## Review Focus
1. **Restricted event reached by direct URL or thumbnail by a ranger.** Expect 404 from `/api/events/{id}`, 403 from `/api/frames/{id}` and `/api/frames/{id}/thumb`, and the event absent from `/api/queue` and `/api/status` counts. Pinned in Task 8 and Task 9.
2. **Session expires mid-review.** The decision POST returns 401. The client sends the user to `/login?next=/review/{id}`, and after login they return to the same event with nothing saved twice. Pinned in Task 4 (client) and Task 13 (e2e).
3. **Double Enter or a double click while a save is in flight.** Exactly one `review_action` is written. Pinned in Task 12.
4. **Event with no frames** (video not extracted yet, or every frame errored). The review screen shows the `No images yet` chip and only Skip is enabled: Confirm, Wrong and Empty would be blind labels. Pinned in Task 8 (API returns `blind: true`) and Task 12.
5. **Last pending event decided.** Auto-advance lands on the queue's `All done` empty state, not an error, and Undo from that toast still reopens the event. Pinned in Task 13.

---

## Phase 1: Foundation

### Task 1: Session module, JSON auth API, CSRF header, decision record

**Files:**
- Create: `src/vanam/web/session.py`. Move `WebApp` here from `app.py` unchanged, plus `SESSION_COOKIE` and `SESSION_TTL_S`. `app.py` imports them from here.
- Create: `src/vanam/web/api/__init__.py`, `src/vanam/web/api/deps.py`, `src/vanam/web/api/auth.py`
- Modify: `src/vanam/web/app.py` (import from `session`; `app.include_router(build_api(web))`)
- Modify: `docs/DECISIONS.md` (add D-053)
- Test: `tests/integration/test_api_auth.py` (the fixture `webenv` moves to `tests/integration/webfixtures.py` so all API tests share it; `test_webapp.py` imports it from there)

**Interfaces:**
- Produces:
  - `build_api(web: WebApp) -> fastapi.APIRouter` (prefix `/api`).
  - `deps.get_user(request) -> sqlite3.Row | None`.
  - `deps.require_user` dependency, which raises `HTTPException(401)`.
  - `deps.require_csrf` dependency: checks the `X-CSRF-Token` header against `web.csrf_token(cookie)` and the existing Origin rule; raises 403.
  - Routes:
    - `POST /api/login {name, password}` → 200 `{user:{id,name,role}, csrf}`, and sets the cookie. 403 `{error}` on `AuthError`.
    - `POST /api/logout` (csrf) → 204, cookie cleared.
    - `GET /api/session` → 200 `{user, csrf}` or 401.

- [ ] **Step 1: Write the failing tests** in `test_api_auth.py`:
  - `test_session_requires_login`: `GET /api/session` gives 401.
  - `test_login_returns_user_and_csrf`: role `ranger`, `len(csrf) == 32`, and a `vanam_session` cookie is set.
  - `test_login_wrong_password_403_with_message`.
  - `test_lockout_after_five_failures_is_reported`: six failures; the sixth `error` contains `locked`.
  - `test_logout_requires_csrf_header`: 403 without the header, 204 with it, then `/api/session` gives 401.
  - `test_foreign_origin_rejected`: `Origin: http://evil.test` → 403.
- [ ] **Step 2: Run them and confirm they fail.** `uv run pytest tests/integration/test_api_auth.py -q`. Expected: 404s and failures.
- [ ] **Step 3: Implement.** Move `WebApp`; add `deps.py`, `auth.py` and `build_api`; register in `create_app`. Add D-053 to `docs/DECISIONS.md`: "Review UI returns to React + JSON API per CONTEXT §5; the M5–M8 server-rendered pages were an unrecorded deviation and are retired at parity (this plan, Task 14)."
- [ ] **Step 4: Run all tests.** `uv run pytest -q`. Expected: everything passes, including the unchanged `test_webapp.py`.
- [ ] **Step 5: Commit.** `feat(api): JSON session/login/logout with header CSRF; D-053`

### Task 2: Status, i18n and per-user language API

**Files:**
- Create: `src/vanam/db/migrations/007_user_lang.sql`: `ALTER TABLE app_user ADD COLUMN ui_lang TEXT NOT NULL DEFAULT 'en' CHECK(ui_lang IN ('en','ta'));`
- Create: `src/vanam/web/api/meta.py`
- Modify: `src/vanam/web/i18n/en.json` (add the keys listed below)
- Test: `tests/integration/test_api_meta.py`; update the version count in `tests/unit/test_migrations.py` only if it is hard-coded.

**Interfaces:**
- Consumes: Task 1 deps.
- Produces:
  - `GET /api/status` → `{mock: bool, pending: int, user:{id,name,role,ui_lang}}`. `pending` counts what *this* role can see (uses Task 7's `queue_events(role=...)`; until Task 7, count every pending event).
  - `GET /api/i18n/{lang}` → `{messages: {...}, ta_reviewed: false}`. Unknown lang → 404.
  - `PUT /api/me/lang {lang}` (csrf) → 204.
- New `en.json` keys (exact values):
  - `nav_review: "Review"`, `nav_home: "Home"`, `left: "{n} left"`;
  - `confirm: "Confirm"`, `wrong: "Wrong"`, `empty: "Empty"`, `skip: "Skip"`, `undo: "Undo"`;
  - `saved_undo: "Saved"`, `what_is_it: "What is it?"`, `cant_tell: "Can't tell"`, `add_species: "Add species"`;
  - `model_score_hint: "model score, not a probability"`;
  - `no_images_yet: "No images yet"`, `time_unknown_chip: "Time unknown"`, `clock_fallback: "Clock fallback"`, `partly_analysed: "Partly analysed"`, `second_review_chip: "Second review"`;
  - `all_done: "All done"`, `skipped_tab: "Skipped"`, `pending_tab: "To review"`;
  - `ta_awaiting_review: "Tamil text awaiting review"`, `login_title: "Log in"`.

- [ ] **Step 1: Write the failing tests:**
  - `test_status_reports_mock_and_pending`: `mock is True` (the fixture runs are mock); `pending == 2` for protection and `1` for ranger, once Task 7 lands. Until then, assert `pending >= 1`.
  - `test_i18n_en_has_new_keys`.
  - `test_i18n_ta_falls_back_and_is_not_reviewed`: `messages["confirm"] == "Confirm"` and `ta_reviewed is False`.
  - `test_put_lang_persists_per_user`: rani sets `ta`; perumal's status still shows `en`.
  - `test_put_lang_rejects_unknown`: 422 or 400.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement** the migration, `meta.py` (using `vanam.web.i18n.catalog`) and the catalogue keys. `ta.json` gets no new keys.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: everything passes, including the ta.json ASCII test.
- [ ] **Step 5: Commit.** `feat(api): status, i18n catalog and per-user language`

### Task 3: Serve the built SPA from FastAPI

**Files:**
- Modify: `src/vanam/web/app.py`: `create_app(project, static_dir: Path | None = None)`, defaulting to `Path(__file__).parent / "static"`.
- Modify: `pyproject.toml`: `[tool.hatch.build.targets.wheel] artifacts = ["src/vanam/web/static/**"]`.
- Modify: `.gitignore`: add `src/vanam/web/static/` and `frontend/node_modules/`.
- Test: `tests/integration/test_spa_serving.py`

**Interfaces:**
- Produces:
  - `GET /assets/*` serves files from `static_dir/assets`.
  - Any other non-`/api` GET returns `static_dir/index.html` with `Cache-Control: no-cache`.
  - If `index.html` is missing → 503 text `Frontend not built: run "npm --prefix frontend run build".`
  - `/api/*` 404s stay JSON.

- [ ] **Step 1: Write the failing tests.** Use a `tmp_path` static dir holding `index.html` and `assets/a.js`:
  - `test_spa_fallback_serves_index_for_client_routes`: `/review/5` gives 200 and the index body.
  - `test_assets_served`.
  - `test_api_404_is_json_not_index`.
  - `test_missing_build_gives_503_message`.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.** The old HTML routes `/`, `/login` and `/events/*` still win until Task 14, so mount the fallback last and test only paths the old app doesn't own (`/review/5`).
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: everything passes.
- [ ] **Step 5: Commit.** `feat(web): serve built SPA with client-route fallback`

### Task 4: Frontend scaffold, design tokens, shell and login

**Files:**
- Create `frontend/` with:
  - `package.json` (scripts: `dev`, `build` = `tsc -b && vite build`, `check` = `tsc -b --noEmit && eslint .`, `test` = `vitest`, `e2e` = `playwright test`);
  - `vite.config.ts`: `build.outDir: "../src/vanam/web/static"`, `emptyOutDir: true`; dev proxy `/api` → `http://127.0.0.1:8090`;
  - `tailwind.config.ts` with the Global Constraints tokens; `index.html`;
  - `src/main.tsx`, `src/api/client.ts`, `src/api/types.ts`, `src/i18n/useT.ts`;
  - `src/app/Shell.tsx`, `src/app/MockStrip.tsx`, `src/app/routes.tsx`;
  - `src/pages/Login.tsx`;
  - `src/ui/Button.tsx`, `src/ui/Chip.tsx`, `src/ui/Toast.tsx`;
  - tests next to each file (`*.test.tsx`).

**Interfaces:**
- Consumes: the Task 1 and Task 2 routes.
- Produces:
  - `api.get<T>(path)` and `api.send<T>(method, path, body?)`. Both add `X-CSRF-Token` from the cached session. On 401 they call `onUnauthorized(location.pathname)`, which navigates to `/login?next=<path>`.
  - `useSession()` → `{user, csrf} | null`; `useStatus()` → TanStack Query of `/api/status`, refetched every 15 s.
  - `useT()` → `(key, vars?) => string`.
  - `<Shell>`: left rail (only the routes the role may use; in this plan only Review exists), header (`left` count, language menu, user menu with Log out), `<MockStrip>` above everything when `status.mock`.
  - Landing: every role → `/review` (Home arrives in Phase 3).

- [ ] **Step 1: Scaffold.** `npm create vite@latest frontend -- --template react-ts`, then add the dependencies. Run `npm --prefix frontend run build`. Expected: `src/vanam/web/static/index.html` exists.
- [ ] **Step 2: Write the failing Vitest tests:**
  - `client.test.ts`:
    - `sends csrf header on send()`;
    - `401 redirects to /login?next=current path`.
  - `Shell.test.tsx`:
    - `mock strip visible when status.mock and has no close button`;
    - `rail shows Review for ranger`;
    - `language menu shows "Tamil text awaiting review" next to Tamil`.
  - `Login.test.tsx`:
    - `wrong password shows server error inline`;
    - `success navigates to next param`.
- [ ] **Step 3: Run them and confirm they fail.** `npm --prefix frontend test -- --run`.
- [ ] **Step 4: Implement** the components. Bundle Noto Sans Tamil via `@fontsource/noto-sans-tamil` and the Lucide icons. Login is one card holding the name field, the password field and a green `Log in` button, with no other text.
- [ ] **Step 5: Run** `npm --prefix frontend run check && npm --prefix frontend test -- --run`. Expected: everything passes.
- [ ] **Step 6: Commit.** `feat(frontend): scaffold, tokens, shell, mock strip, login`

### Task 5: CI for the frontend and a Playwright smoke test

**Files:**
- Create: `scripts/e2e_server.py`. It builds a throwaway project in a temp dir:
  - ingests `tests/fixtures/make_fixtures.build_card(seed=1)`;
  - runs `analyze`, `group_events`, `fuse_events` with the dev placeholders accepted;
  - adds users `rani/ranger`, `perumal/protection`, `oviya/range_officer` (password `<name>-password-1`);
  - serves on `127.0.0.1:8091`.
- Create: `frontend/playwright.config.ts` (`webServer: uv run python ../scripts/e2e_server.py`, viewport 1366×768), `frontend/e2e/smoke.spec.ts`.
- Modify: `.github/workflows/ci.yml`:
  - add `actions/setup-node@v7.1.0` (`node-version: 24`, npm cache on `frontend/package-lock.json`);
  - run `npm --prefix frontend ci`, `run check`, `test -- --run`, `run build`;
  - on Linux only, `npx --prefix frontend playwright install --with-deps chromium` then `npm --prefix frontend run e2e`;
  - change the ruff step to `ruff check src tests scripts`.

**Interfaces:** Consumes Tasks 1–4.

- [ ] **Step 1: Write `smoke.spec.ts`:**
  - `ranger logs in and lands on /review`;
  - `built page loads no external URLs`: listen to `page.on('request')` and assert every URL starts with `http://127.0.0.1:8091`;
  - `login page has no axe violations`.
- [ ] **Step 2: Run** `npm --prefix frontend run build && npm --prefix frontend run e2e`. Expected: all 3 pass. The `/review` route is a stub page until Task 11.
- [ ] **Step 3: Commit.**
  - Message: `ci: frontend checks, build and Playwright smoke`.
  - Push only if Navin asks. Otherwise note in the hand-back that CI is unverified until a push.

## Phase 2: Review loop

### Task 6: Species module (seed, display, search, canonical labels)

**Files:**
- Create: `src/vanam/species.py`
- Modify: `src/vanam/project.py`: `open_project` calls `ensure_seeded(conn)` after `migrate`.
- Test: `tests/unit/test_species.py`

**Interfaces:**
- Produces:
  - `ensure_seeded(conn) -> int`. Inserts `species_names.csv` rows (`scientific_name`, `common_en`, `common_ta=NULL`, `ta_verified=0`) with `INSERT OR IGNORE`, and returns the rows added.
  - `canonical_label(conn, label: str) -> str`:
    - a 7-part SpeciesNet string `uuid;class;order;family;genus;species;common` → `"genus species"`, lowercased and stripped, or the common name lowercased if genus and species are empty;
    - otherwise the input lowercased and stripped.
  - `@dataclass LabelView(key: str, common: str | None, scientific: str | None, raw: str)`.
  - `label_view(conn, label, lang) -> LabelView`: `key = canonical_label(...)`; `common` from `common_ta` only if `lang == "ta"` and `ta_verified`, else `common_en`; `None` and the raw string if unmapped.
  - `search_species(conn, q: str, *, limit: int = 20, local_first: list[str] = ()) -> list[LabelView]`: case-insensitive substring match over `scientific_name`, `common_en`, and verified `common_ta`. Keys in `local_first` sort first, then by name length.

- [ ] **Step 1: Write the failing tests:**
  - `test_seed_is_idempotent`: the first call returns 2498, the second returns 0.
  - `test_canonical_speciesnet_string`: `"5c7ce479-...;mammalia;cetartiodactyla;cervidae;axis;axis;chital"` → `"axis axis"`.
  - `test_canonical_mock_label_unchanged`: `"axis axis"` → `"axis axis"`.
  - `test_unmapped_label_shows_raw`: `common is None` and `raw == "Mystery Beast"`.
  - `test_tamil_hidden_until_verified`: set `common_ta='x'`, `ta_verified=0` → the English name is shown.
  - `test_search_local_first`: `q="deer"`, `local_first=["axis axis"]` → the first key is `"axis axis"`.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.** Read the CSV with `importlib.resources.files("vanam.data")`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: everything passes.
- [ ] **Step 5: Commit.** `feat(species): seed names, display, search, canonical labels`

### Task 7: Review domain changes (role-filtered queue, skipped, counts, canonical second review)

**Files:**
- Modify: `src/vanam/review.py`, `src/vanam/second_review.py`, `src/vanam/web/app.py` (use `event_is_restricted`)
- Test: `tests/integration/test_review_domain.py`

**Interfaces:**
- Produces:
  - `event_is_restricted(conn, event_id) -> bool`: true if `has_person` or `has_vehicle` is set, or any capture is restricted. This is the logic currently in `app._hidden_restricted`.
  - `queue_events(proj, *, state="pending", role: str | None = None, camera: str | None = None) -> list[QueueItem]`:
    - drops restricted events when `role` is not in `RESTRICTED_VIEW_ROLES`;
    - `state` accepts `pending` or `skipped`.
  - `record_review(..., counts: dict[str, int] | None = None)`: writes `count_note` for matching labels. A count < 1 raises `ReviewError`.
  - `record_second_review` compares `{canonical_label(...)}` sets on both sides.

- [ ] **Step 1: Write the failing tests:**
  - `test_ranger_queue_excludes_restricted`.
  - `test_protection_queue_has_restricted_first`.
  - `test_skipped_state_lists_skipped_events`.
  - `test_counts_saved_on_observation`: `count_note == 3`.
  - `test_zero_count_refused`.
  - `test_second_review_agrees_across_label_formats`: the primary accepted `"...;axis;axis;chital"`, the second reviewer picks `"axis axis"` → `agrees is True`.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: everything passes, including the existing review and second-review tests.
- [ ] **Step 5: Commit.** `feat(review): role-filtered queue, skipped list, counts, canonical second review`

### Task 8: Queue, event and decision API

**Files:**
- Create: `src/vanam/web/api/review.py`, `src/vanam/web/api/decisions.py`
- Test: `tests/integration/test_api_review.py`; `tests/unit/test_decisions.py`

**Interfaces:**
- Consumes: Task 6 (`label_view`, `canonical_label`), Task 7 (`queue_events`, `event_is_restricted`, `record_review`), `review.undo_last`.
- Produces:
  - `resolve_decision(kind: Literal["confirm","cant_tell","empty","skip"], suggestions: list[tuple[int, str]], labels: list[str], wrong_ids: list[int], detection_id: int | None) -> tuple[str, list[str], list[int]]`. It returns `(action, labels, rejected_ids)`:
    - `confirm` with every label in the suggestion labels (canonical comparison), no `wrong_ids` and no box → `accept`;
    - any other `confirm` → `correct`;
    - `cant_tell` → `reject` with labels `[]` (requires ≥ 1 `wrong_id`);
    - `empty` → `mark_empty`; `skip` → `skip`;
    - `confirm` with no labels raises `ReviewError("pick at least one species")`.
  - `GET /api/queue?state=pending|skipped&camera=` → `[{event_id, priority, start_utc, camera, top: LabelView|null, chips: [str], thumb_frame_id|null}]`.
  - `GET /api/events/{id}` → `{id, priority, camera, start_utc, end_utc, review_state, chips, blind: bool, frames: [{id, t_offset_s, boxes: [{detection_id, category, conf, bbox:[x,y,w,h]}]}], suggestions: [{id, rank, label: LabelView, score}], standing: {action, labels}|null, next_event_id|null, mode: "review"}`.
    - `blind` is true when there are no frames.
    - `chips` come from `time_unknown`, timestamp quality `fs_fallback`, `analysis_coverage != complete`.
    - `next_event_id` follows `PRIORITY_ORDER` within the role's queue.
    - Restricted for this role → 404.
  - `POST /api/events/{id}/decision {kind, labels, wrong_ids, counts?, detection_id?}` (csrf) → `{action_id, next_event_id}`. Returns 409 if `blind` and `kind != "skip"`.
  - `POST /api/events/{id}/undo` (csrf) → `{action_id}`.
  - Labels from the picker are canonical keys; labels from suggestions are sent back as the suggestion's raw label.

- [ ] **Step 1: Write the failing unit tests** for `resolve_decision`:
  - `test_confirm_suggestions_only_is_accept`;
  - `test_confirm_with_added_label_is_correct`;
  - `test_confirm_with_wrong_and_replacement_is_correct_with_rejection`;
  - `test_cant_tell_is_reject_without_labels`;
  - `test_cant_tell_needs_a_wrong_suggestion`;
  - `test_confirm_with_nothing_raises`;
  - `test_box_link_forces_correct`.
- [ ] **Step 2: Write the failing API tests:**
  - `test_queue_ranger_has_no_restricted`;
  - `test_event_404_for_ranger_on_restricted` (Review Focus 1);
  - `test_event_detail_shape_and_no_probability_words`: `"probab"` does not appear in the JSON text;
  - `test_untouched_suggestions_are_not_rejected`: confirm with one of two suggestions ticked → 0 `event_rejection` rows;
  - `test_wrong_then_species_writes_rejection_and_correct`;
  - `test_blind_event_only_allows_skip` (Review Focus 4: an event whose captures have no frame → `blind` and 409 on confirm);
  - `test_decision_requires_csrf`;
  - `test_undo_restores_pending`;
  - `test_next_event_id_follows_priority`.
- [ ] **Step 3: Run them and confirm they fail.**
- [ ] **Step 4: Implement.**
- [ ] **Step 5: Run** `uv run pytest -q`. Expected: everything passes.
- [ ] **Step 6: Commit.** `feat(api): queue, event detail, decisions and undo`

### Task 9: Frame and thumbnail API

**Files:**
- Create: `src/vanam/web/thumbs.py`, `src/vanam/web/api/media.py`
- Test: `tests/integration/test_api_media.py`

**Interfaces:**
- Produces:
  - `thumbnail_for(project, frame_id: int, source: Path) -> Path`. Writes `frames/thumbs/<frame_id>.jpg` once (Pillow, longest side 320 px, JPEG quality 80, EXIF-oriented) and returns it. Never writes under `originals/`.
  - `GET /api/frames/{id}` (full image) and `GET /api/frames/{id}/thumb`. Both use the role and restricted check from the current `/frames` route plus `event_is_restricted`, and send `Cache-Control: private, max-age=86400`.

- [ ] **Step 1: Write the failing tests:**
  - `test_thumb_created_once`: the second request leaves the file's mtime unchanged.
  - `test_thumb_max_side_320`.
  - `test_ranger_403_on_restricted_frame_and_thumb` (Review Focus 1).
  - `test_protection_gets_restricted_thumb`.
  - `test_thumbs_never_written_in_originals`.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: everything passes.
- [ ] **Step 5: Commit.** `feat(api): frame and cached thumbnail routes with restricted checks`

### Task 10: Persisted second-review sample and blind second-review API

**Files:**
- Create: `src/vanam/db/migrations/008_second_review_assignment.sql`:
  - `second_review_assignment(id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES event(id), drawn_by INTEGER REFERENCES app_user(id), drawn_at TEXT NOT NULL, seed INTEGER NOT NULL, UNIQUE(event_id))`;
  - no-delete and no-update triggers.
- Modify: `src/vanam/second_review.py`: add `draw_sample(p, *, size, seed, user_id) -> list[int]`, which persists the result of `sample_reviews`.
- Modify: `src/vanam/cli.py` `second-review-sample`: uses `draw_sample`.
- Modify: `src/vanam/web/api/review.py`.
- Test: `tests/integration/test_api_second_review.py`

**Interfaces:**
- Produces:
  - `GET /api/queue?state=second_review`: assigned events with no `second_review` row, a standing accept/correct by a different user, and visible to this role.
  - `GET /api/events/{id}?mode=second_review`: `mode: "second_review"`, with `suggestions: []` and `standing: null` (blind).
  - `POST /api/events/{id}/second-review {labels}` (csrf) → `{agrees}`. The UI never shows `agrees` to the reviewer; it advances.

- [ ] **Step 1: Write the failing tests:**
  - `test_draw_sample_persists_and_is_append_only`.
  - `test_second_review_queue_excludes_own_primary`.
  - `test_second_review_detail_hides_suggestions_and_primary`.
  - `test_second_review_post_records_agreement`.
  - `test_second_review_restricted_404_for_ranger`.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: everything passes.
- [ ] **Step 5: Commit.** `feat(second-review): persisted sample and blind review API`

### Task 11: Queue page

**Files:**
- Create: `frontend/src/pages/Queue.tsx`, `frontend/src/pages/Queue.test.tsx`, `frontend/src/review/LabelName.tsx`

**Interfaces:**
- Consumes: `GET /api/queue`; `LabelView` from `types.ts`.
- Produces:
  - `/review` shows the queue: tabs `To review` / `Skipped`, plus `Second review` when that queue isn't empty, a camera filter, and rows grouped by priority.
  - Each row: thumbnail (or a neutral placeholder), camera, local time, `<LabelName>` of the top suggestion, chips.
  - A green `Start` button opens the first event at `/review/{id}`.
  - `<LabelName label={LabelView}>` renders the common name above the scientific name in italics, or the raw string if unmapped.
- Empty state: `All done` only.

- [ ] **Step 1: Write the failing Vitest tests:**
  - `groups rows protection first`;
  - `empty queue shows All done and no Start button`;
  - `unmapped label shows raw string`;
  - `Second review tab hidden when empty`.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm --prefix frontend run check && npm --prefix frontend test -- --run`. Expected: everything passes.
- [ ] **Step 5: Commit.** `feat(frontend): review queue page`

### Task 12: Review screen (viewer, suggestions, decision keys)

**Files:**
- Create in `frontend/src/review/`:
  - `ReviewPage.tsx`, `ImageViewer.tsx`, `Filmstrip.tsx`, `SuggestionList.tsx`, `ActionBar.tsx`;
  - `decision.ts`, `keymap.ts`;
  - tests for each.

**Interfaces:**
- Consumes: Task 8 and Task 9 routes.
- Produces:
  - `/review/:id` with the layout of the spec's sketch: image about 70% wide on `imageBg`, right panel, action bar at the bottom.
  - `buildDecision(state: {ticked: Set<number>, wrong: Set<number>, added: string[], counts: Record<string, number>, detectionId?: number}, kind) -> DecisionBody`. Mirrors the server's `resolve_decision` inputs.
  - Keys: `1–9` tick suggestion n; `Enter` confirm (opens the picker if nothing is ticked); `R` mark the focused suggestion wrong and open the picker in "What is it?" mode; `E` empty; `S` skip; `U` / `Ctrl+Z` undo; `←` / `→` previous/next frame; `B` toggle boxes; `/` open the picker; `Esc` back to the queue.
  - Keys are ignored while focus is in a text input.
- The score shows as a muted 2-decimal number with the `model_score_hint` tooltip.
- Viewer: wheel or click zooms, drag pans when zoomed, boxes drawn from `bbox` fractions.
- When `blind`: the `No images yet` chip shows and only Skip is enabled.

- [ ] **Step 1: Write the failing Vitest tests:**
  - `decision.test.ts`:
    - `nothing ticked + Enter opens picker`;
    - `untouched suggestions never appear in wrong_ids`.
  - `keymap.test.ts`: `keys ignored inside text inputs`.
  - `ReviewPage.test.tsx`:
    - `no suggestion is pre-ticked`;
    - `double Enter while saving sends one request` (Review Focus 3: the button stays disabled and keys are ignored while the mutation is pending);
    - `blind event enables only Skip` (Review Focus 4);
    - `score tooltip says "model score, not a probability"`;
    - `restricted 404 shows queue, not an error page`.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm --prefix frontend run check && npm --prefix frontend test -- --run`. Expected: everything passes.
- [ ] **Step 5: Commit.** `feat(frontend): review screen with keyboard decisions`

### Task 13: Species picker, Wrong flow, counts, box link, undo toast, auto-advance, second-review mode

**Files:**
- Create in `frontend/src/review/`: `SpeciesPicker.tsx`, `UndoToast.tsx`, `useAdvance.ts`, plus tests.
- Create: `src/vanam/web/api/species.py` (`GET /api/species?q=&limit=` → `[LabelView]`, with `local_first` = labels already suggested in this project); `tests/integration/test_api_species.py`.
- Create: `frontend/e2e/review.spec.ts`.

**Interfaces:**
- Consumes: Tasks 6, 8, 10 and 12.
- Produces:
  - **`<SpeciesPicker mode="add"|"what_is_it" onPick(key, count?) onCantTell()>`**:
    - an inline combobox (Radix);
    - typing searches with a 120 ms debounce; `Enter` picks the first match;
    - a count stepper (default empty = no count);
    - `Can't tell` appears only in `what_is_it` mode;
    - in `add` mode, clicking a box on the image sets `detectionId`, and the picker then allows exactly one label.
  - **`useAdvance()`**:
    - after a successful decision, prefetch is done on load: TanStack `prefetchQuery` for `next_event_id`, plus an `Image()` preload of its first frame;
    - navigates to `next_event_id`, or to `/review` (the `All done` state) when it is null;
    - shows `<UndoToast>` "Saved · Undo" for 8 s. `U` or a click calls `/undo` for the previous event and navigates back to it.
  - **Second-review mode:** `?mode=second_review` hides suggestions, shows the `Second review` chip, and the picker's confirm posts to `/second-review`.
- [ ] **Step 1: Write the failing tests:**
  - `test_api_species.py`:
    - `test_species_search_local_first`;
    - `test_species_requires_login`.
  - Vitest:
    - `Wrong opens What is it? with Can't tell`;
    - `box click limits picker to one label`;
    - `undo after advance returns to previous event`;
    - `second review mode shows no suggestions`.
  - `review.spec.ts` (Playwright, 1366×768):
    - `ranger reviews five events by keyboard only, then undoes the last`: afterwards 4 of the 5 events have a non-null `standing` and the undone one is `pending` again, checked via `GET /api/events/{id}`;
    - `Wrong -> Can't tell saves reject`;
    - `last pending event leads to All done and Undo still works` (Review Focus 5);
    - `expired session mid-review returns to the same event after login` (Review Focus 2: clear the cookie, press Enter, log in, assert the URL is `/review/{id}` and only one action exists after re-confirming);
    - `ranger never receives restricted thumbnails`: assert no 403 responses for thumbs in the queue, and that the restricted event ID is not in the queue;
    - `review screen has no axe violations and no horizontal scroll at 1366x768`.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q && npm --prefix frontend test -- --run && npm --prefix frontend run build && npm --prefix frontend run e2e`. Expected: everything passes.
- [ ] **Step 5: Commit.** `feat(frontend): species picker, wrong flow, undo toast, auto-advance, second review`

### Task 14: Retire the server-rendered pages

**Files:**
- Modify: `src/vanam/web/app.py`:
  - delete the HTML routes (`/`, `/login`, `/logout`, `/lang/*`, `/events/*`, `/frames/*`) and `CSS`, `page()`, `_esc`;
  - keep `create_app` (session, `build_api`, SPA serving).
- Delete: `tests/integration/test_webapp.py`, after checking each of its 26 tests has an equivalent among the Task 1–13 API, Vitest or Playwright tests. List the mapping in the commit body. Port any test without an equivalent into `test_api_review.py` first.
- Modify: `README.md` and `docs/RUNBOOK.md`: `serve` now needs a built frontend (`npm --prefix frontend ci && npm --prefix frontend run build`, done once by a builder; users don't need Node).

- [ ] **Step 1: Write the mapping** (old test → new test) and port any gaps as failing API tests.
- [ ] **Step 2: Delete the old routes and `test_webapp.py`.**
- [ ] **Step 3: Run the full bar:** `uv run pytest -q && uv run ruff check src tests scripts && uv run mypy src && npm --prefix frontend run check && npm --prefix frontend test -- --run && npm --prefix frontend run build && npm --prefix frontend run e2e`. Expected: everything passes.
- [ ] **Step 4: Manual check.** Run `uv run python scripts/e2e_server.py`, open `http://127.0.0.1:8091` at 1366×768, and as rani, perumal and oviya:
  - review 3 events by keyboard;
  - Wrong → Can't tell; undo;
  - switch to Tamil and confirm the "awaiting review" note;
  - confirm the mock strip is on every page.
- [ ] **Step 5: Commit.** `refactor(web): retire server-rendered review pages (parity reached)`

---
Phases 3–6 (Cards/Home and the `prepare` job, Reports, Archive/Models/Data/People/Cameras, validation) get their own plan after this one ships.
