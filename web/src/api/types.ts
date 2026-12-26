// What the server answers. Its routes return plain dicts, so the generated schema.d.ts knows the
// paths and the request bodies but not the responses; those are written by hand here, next to the
// table of routes the app uses. client.typetest.ts checks the table against schema.d.ts.

export type Role = 'ranger' | 'range_officer' | 'protection' | 'admin'
export interface User { id: number; name: string; role: Role }

export interface LoginBody { name: string; password: string }
export interface LoginOut { user: User; token: string }
export interface Status {
  /** True once any analysis in this project used the mock models. */
  mock: boolean
  pending: number
  user: User & { ui_lang?: string | null }
  /** Not sent by the server yet; the sidebar shows the project's name when it is. */
  project_name?: string | null
}

export type StepName = 'copy' | 'frames' | 'analyse' | 'group'
export type StepState = 'pending' | 'running' | 'done' | 'skipped' | 'problem' | 'failed'
/** `done` and `total` (copy step) count files LOOKED AT, skipped and failed ones included. */
export interface ImportStep { name: StepName; state: StepState; done?: number; total?: number; problems?: number }
export interface ImportSummary {
  copied: number; already_had: number
  /** Files left out: not a photo or video, or a link that was not followed. */
  not_media: number
  problems: number
  /** Copied, but could not be opened for analysis. */
  not_processed: number
  partial: boolean
  new_events: number; events_in_review: number; events_not_fully_analysed: number
  /** Left out for rangers. */
  protection_events?: number
}
/** `error` is internal text that may hold paths: never show it, only look for known codes. */
export interface ImportProblem { file: string; state: string; error: string }
export interface ImportJob {
  id: number
  /** 'cancelled' is allowed by the database; TODO-B: the result of Stop. */
  state: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  source: string
  camera: string | null
  label: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  error: string | null
  waiting: string | null
  batch_id: number | null
  steps: ImportStep[]
  summary: ImportSummary | null
  problems: ImportProblem[]
  can_retry: boolean
  // TODO-B: optional fields that go with the stop, second copy, re-check and acknowledge routes.
  // While the server does not send one, the page says so or leaves the matter out; it never guesses.
  can_stop?: boolean
  stopping?: boolean
  needs_acknowledgement?: boolean
  second_copy?: SecondCopy | null
  recheck?: RecheckSummary | null
  /** A second copy or a re-check of this import that is running now. */
  activity?: 'backup' | 'recheck' | null
}
export interface Card { path: string; label: string }
export interface CardsOut {
  import_enabled: boolean
  cards: Card[]
  /** TODO-B: the disks a second copy may go to. */
  backup_targets?: BackupTarget[]
}
export interface ImportBody { source: string; camera?: string | null; label?: string | null }

// --- Review and grid triage ---

/** How a species label is shown. `common` and `scientific` are null for a label the project does not know. */
export interface LabelView { key: string; common: string | null; scientific: string | null; raw: string }
export type Priority = 'protection' | 'uncertain' | 'normal' | 'low'
export type QueueState = 'pending' | 'skipped' | 'second_review'
export type EventChip =
  | 'no_images_yet' | 'time_unknown_chip' | 'clock_fallback' | 'partly_analysed' | 'second_review_chip'
export interface QueueRow {
  event_id: number; priority: Priority; start_utc: string | null; camera: string | null
  top: LabelView | null; chips: EventChip[]; thumb_frame_id: number | null
}
/** `bbox` is [left, top, width, height] in fractions of the photo. */
export interface Box { detection_id: number; category: string; conf: number; bbox: number[] }
export interface Frame { id: number; t_offset_s: number | null; boxes: Box[] }
export interface Suggestion { id: number; rank: number; score: number; label: LabelView }
export type StandingAction = 'accept' | 'correct' | 'reject' | 'skip' | 'mark_empty' | 'restore_from_archive'
export interface EventDetail {
  id: number; priority: Priority; camera: string | null
  start_utc: string | null; end_utc: string | null
  chips: EventChip[]
  /** True while the event has no photo to judge: only Set aside is possible. */
  blind: boolean
  mode: 'review' | 'second_review'
  frames: Frame[]; suggestions: Suggestion[]
  standing: { id: number; action: StandingAction; labels: string[] } | null
  next_event_id: number | null
}
export type DecisionKind = 'confirm' | 'cant_tell' | 'empty' | 'skip'
export interface DecisionBody {
  kind: DecisionKind; labels: string[]; wrong_ids: number[]
  counts?: Record<string, number>; detection_id?: number
  /** The decision this one replaces (null: none). The server refuses when it is another one by now. */
  expected_action_id: number | null
}
export type TriageKind = 'empty' | 'species'
export interface TriageSummary { empty: number; species: Array<{ raw: string; count: number; label: LabelView }> }
export interface TriageSaved { event_id: number; action_id: number }
export interface TriageRefused { event_id: number; error: string }

// --- TODO-B: routes that main does not have yet. The shapes are the ones the app already used. ---

export interface CameraPoint {
  id: number; code: string; name: string | null; lat: number | null; lon: number | null
  band: 'day' | 'week' | 'older' | 'unknown' | 'none'
  last_photo_local: string | null; time_quality: string | null
}
export interface SpeciesRow {
  label: string; scientific_name: string | null; events: number; last_location: string | null
  last_seen_local: string | null; time_quality: string
}
export interface LatestPhoto {
  camera_code: string; camera_name: string | null; last_photo_local: string; time_quality: string
}
export interface HomeOut {
  day: string | null
  events_available: boolean
  totals: {
    events: number | null; events_time_unknown: number | null; species_labels: number | null
    cameras_with_photos: number; cameras_registered: number
  }
  species: SpeciesRow[]
  week: {
    iso_week: string; label: string; total_events: number | null
    days: Array<{ date: string; weekday: string; events: number | null }>
  }
  cameras: CameraPoint[]
  latest_photos: LatestPhoto[]
}
export interface Notice {
  kind: 'partial_batch' | 'mock_run' | 'no_verified_copy' | 'verify_problems'
  severity: 'warning' | 'info'
  count: number
}
export interface BackupTarget { id: string; label: string; display_path: string; kind: 'removable' | 'folder' }
export interface SecondCopy {
  verified: number; total: number; target_label: string | null; skipped_reason: string | null
}
export interface RecheckSummary { at: string; checked: number; problems: number }
export interface StartedOut { kind: 'import' | 'backup' | 'recheck'; batch_id: number | null; job_id: number | null }

// --- Model checks ---
export type ModelRole = 'detector' | 'classifier'
export interface ModelName { id: number; name: string; version: string }
export interface ModelInUse {
  role: ModelRole
  /** 'registered': switched on in the registry; the rest is what vanam.toml names. */
  kind: 'mock' | 'stock' | 'package' | 'registered' | 'unknown'
  candidate: ModelName | null
  previous: ModelName | null
  activated_at: string | null
  activated_by: string | null
  /** Stock models only: whether a place for the weights is set. */
  weights_configured: boolean | null
  last_run: { name: string; version: string | null; is_mock: boolean; at: string | null } | null
}
export interface ComparisonResult {
  events: number; matched: number; ci95: [number, number]
  labelled_events: number; labelled_events_missed: number
}
export interface ModelComparison {
  id: number; at: string | null; test_set: string
  passed: boolean; withdrawn: boolean; trusted: boolean
  baseline: ModelName | null
  targets: { min_match: number; max_drop: number }
  baseline_result: ComparisonResult
  candidate_result: ComparisonResult
  per_label: Array<{ label: string; found: number; missed: number; extra: number }>
}
export interface CandidateModel extends ModelName {
  role: ModelRole; active: boolean; licence_reviewed: boolean; registered_at: string | null
  evaluation: ModelComparison | null
  /** Why it cannot be activated now; empty when an admin may try. */
  blockers: string[]
}
export type Calibration = { state: 'none' | 'unreadable' } | {
  state: 'ok'; limit: number; model: string; version: string; approved_by: string; approved_at: string | null
  sample_size: number; sample_misses: number; ci95: [number, number] | null
}
export interface TimingRecord {
  at: string | null; is_mock: boolean; images: number; crops: number; platform: string
  load_seconds: number; detect_seconds: number; classify_seconds: number
  detect_errors: number; classify_errors: number; detector: string; classifier: string
}
export interface ModelChecksOut {
  in_use: ModelInUse[]
  test_events: number
  candidates: CandidateModel[]
  calibration: Calibration
  benchmarks: TimingRecord[]
  benchmarks_unreadable: number
  /** null: not set in vanam.toml. Shown as "Not configured", never filled in. */
  settings: {
    event_gap_seconds: number | null; split_buffer_hours: number | null
    split_test_frozen: number | null; split_calibration: number | null
    classify_min_conf: number | null; archive_empty_max_conf: number | null
    placeholders_accepted: boolean
  }
}
export interface ActiveModelOut { role: ModelRole; active_candidate_id: number }

// --- The routes the app calls ---------------------------------------------------------------

export interface GetRoutes {
  '/api/status': { res: Status }
  '/api/imports/cards': { res: CardsOut }
  '/api/imports': { res: { jobs: ImportJob[] } }
  '/api/imports/{job_id}': { params: { job_id: number }; res: ImportJob }
  '/api/queue': {
    query: { state?: QueueState; camera?: string | null; limit?: number; offset?: number }; res: QueueRow[]
  }
  '/api/queue/cameras': { res: string[] }
  '/api/events/{event_id}': {
    params: { event_id: number }; query: { mode?: EventDetail['mode']; camera?: string | null }; res: EventDetail
  }
  '/api/species': { query: { q?: string; limit?: number }; res: LabelView[] }
  '/api/triage': { res: TriageSummary }
  '/api/triage/events': {
    query: { kind: TriageKind; label?: string | null; limit?: number }; res: { total: number; rows: QueueRow[] }
  }
  '/api/home': { query: { week?: string | null }; res: HomeOut }
  '/api/notices': { res: Notice[] }
  '/api/model-checks': { res: ModelChecksOut }
}
export interface PostRoutes {
  '/api/login': { body: LoginBody; res: LoginOut }
  '/api/logout': { res: undefined }
  '/api/imports': { body: ImportBody; res: { job: ImportJob; created: boolean } }
  '/api/imports/{job_id}/retry': { params: { job_id: number }; res: ImportJob }
  '/api/events/{event_id}/decision': {
    params: { event_id: number }; query: { camera?: string | null }; body: DecisionBody
    res: { action_id: number; next_event_id: number | null }
  }
  '/api/events/{event_id}/undo': { params: { event_id: number }; body: { action_id: number }; res: { action_id: number } }
  '/api/events/{event_id}/second-review': {
    params: { event_id: number }; body: { labels: string[] }; res: { agrees: boolean; next_event_id: number | null }
  }
  '/api/triage/decide': {
    body: { kind: TriageKind; label?: string; event_ids: number[] }
    res: { saved: TriageSaved[]; refused: TriageRefused[] }
  }
  '/api/triage/undo': { body: { actions: TriageSaved[] }; res: { undone: number[]; refused: TriageRefused[] } }
  '/api/import/stop': { res: StartedOut }
  '/api/import/batches/{batch_id}/recheck': { params: { batch_id: number }; res: StartedOut }
  '/api/import/batches/{batch_id}/backup': { params: { batch_id: number }; body: { backup_id: string }; res: StartedOut }
  '/api/import/batches/{batch_id}/acknowledge': { params: { batch_id: number }; body: { reason: string }; res: unknown }
  '/api/model-checks/candidates/{candidate_id}/activate': {
    params: { candidate_id: number }; body: { evaluation_id: number }; res: ActiveModelOut
  }
  '/api/model-checks/rollback': { body: { role: ModelRole; active_candidate_id: number }; res: ActiveModelOut }
}
/** TODO-B: remove a path here once schema.d.ts has it; the type test then checks it like the rest. */
export type PendingRoute =
  | '/api/home' | '/api/notices' | '/api/import/stop' | '/api/import/batches/{batch_id}/recheck'
  | '/api/import/batches/{batch_id}/backup' | '/api/import/batches/{batch_id}/acknowledge'
