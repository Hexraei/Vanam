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

// --- The routes the app calls ---------------------------------------------------------------

export interface GetRoutes {
  '/api/status': { res: Status }
  '/api/imports/cards': { res: CardsOut }
  '/api/imports': { res: { jobs: ImportJob[] } }
  '/api/imports/{job_id}': { params: { job_id: number }; res: ImportJob }
  '/api/home': { query: { week?: string | null }; res: HomeOut }
  '/api/notices': { res: Notice[] }
}
export interface PostRoutes {
  '/api/login': { body: LoginBody; res: LoginOut }
  '/api/logout': { res: undefined }
  '/api/imports': { body: ImportBody; res: { job: ImportJob; created: boolean } }
  '/api/imports/{job_id}/retry': { params: { job_id: number }; res: ImportJob }
  '/api/import/stop': { res: StartedOut }
  '/api/import/batches/{batch_id}/recheck': { params: { batch_id: number }; res: StartedOut }
  '/api/import/batches/{batch_id}/backup': { params: { batch_id: number }; body: { backup_id: string }; res: StartedOut }
  '/api/import/batches/{batch_id}/acknowledge': { params: { batch_id: number }; body: { reason: string }; res: unknown }
}
/** TODO-B: remove a path here once schema.d.ts has it; the type test then checks it like the rest. */
export type PendingRoute =
  | '/api/home' | '/api/notices' | '/api/import/stop' | '/api/import/batches/{batch_id}/recheck'
  | '/api/import/batches/{batch_id}/backup' | '/api/import/batches/{batch_id}/acknowledge'

// --- Archive (D-090 to D-095). These declarations merge with the route tables above. ---
export interface ArchiveRow {
  event_id: number; start_utc: string | null; camera: string | null; chips: string[]
  thumb_frame_id: number | null; frame_ids: number[]
}
export interface CandidatesOut {
  total: number; rows: ArchiveRow[]
  /** Left out: events whose photos are not all analysed. */
  not_fully_analysed: number
  /** Left out for rangers: no real model has checked the photos yet, so they cannot be opened. */
  photos_not_checked: number
}
export interface ArchivedRow extends ArchiveRow {
  archive_id: number | null; archived_at: string | null; archived_by: string | null
  /** False when `vanam archive --apply` archived it; then an officer has to restore it. */
  manual: boolean
  can_restore: boolean
}
export interface ArchiveSettings {
  /** Null: not configured. There is no default. */
  audit_sample_photos: number | null
  miss_rate_limit: number | null
}
export interface ArchivePolicy extends ArchiveSettings { state: 'off' }
export type AuditResult = 'empty_confirmed' | 'animal_found' | 'person_found' | 'vehicle_found'
export interface AuditSample {
  id: number; drawn_at: string; population: number; drawn: number; answered: number; mock: boolean
  /** Null until every drawn photo has an answer. */
  counts: Record<AuditResult, number> | null
  found: number | null
  interval: { low: number; high: number } | null
  /** Null: no limit configured, or not finished. True only when the whole interval is within it. */
  limit_shown_met: boolean | null
}
export interface AuditItem { id: number; frame_id: number; event_id: number | null; archived_by_you: boolean }
export interface AuditOut extends ArchiveSettings {
  not_drawn_yet: number; samples: AuditSample[]; todo: AuditItem[]
}
export interface ArchiveRef { event_id: number; archive_id: number }
interface PageQuery { limit?: number; offset?: number }
export interface GetRoutes {
  '/api/archive/candidates': { query: PageQuery; res: CandidatesOut }
  '/api/archive/events': { query: PageQuery; res: { total: number; rows: ArchivedRow[] } }
  '/api/archive/policy': { res: ArchivePolicy }
  '/api/archive/audit': { res: AuditOut }
}
export interface PostRoutes {
  '/api/archive/events': { body: { event_ids: number[] }; res: { archived: ArchiveRef[] } }
  '/api/archive/restore': {
    body: { items: ArchiveRef[] }
    res: { restored: number[]; refused: { event_id: number; error: string }[] }
  }
  '/api/archive/audit': { res: AuditOut }
  '/api/archive/audit/{decision_id}/result': {
    params: { decision_id: number }; body: { result: AuditResult }; res: AuditOut
  }
}
