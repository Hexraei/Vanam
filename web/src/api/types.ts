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

// --- Visits (src/vanam/web/api/visits.py). Merged into the route tables above. ---
export interface VisitsJob {
  id: number; state: ImportJob['state']
  /** The step that is running or failed. */
  step: StepName | null
  waiting: boolean
}
export interface VisitsBatch {
  id: number; label: string | null; camera: string | null; started_at: string; status: string
  files: number
  /** Only the visits this role may see. */
  visits: number
  videos_waiting: number
  needs_prepare: boolean
  /** Why "Prepare visits" cannot start now; null when it can. */
  blocked: 'running' | 'copy_unfinished' | 'nothing_to_prepare' | 'settings_missing' | null
  job: VisitsJob | null
}
export interface VisitsBatchesOut {
  /** `missing` names settings of vanam.toml that have no value; there is no default for them. */
  settings: { missing: string[]; country: string; admin1: string | null }
  video: { ready: boolean; reason: 'ffmpeg_missing' | 'interval_missing' | null }
  batches: VisitsBatch[]
}
export type DetectionCategory = 'animal' | 'person' | 'vehicle'
/** x, y, width and height as parts (0 to 1) of the picture. */
export type Bbox = [number, number, number, number]
export interface VisitSuggestion {
  id: number; score: number; rule: string
  label: { key: string; common: string | null; scientific: string | null; raw: string }
}
/** `viewable: false`: this role may not open the photo (yet). Asking for it would be a 404. */
export interface VisitFrame { frame_id: number; viewable: boolean; label_score: number | null }
export interface VisitRow {
  event_id: number; number: number; camera: string | null
  start_local: string | null; time_unknown: boolean; time_estimated: boolean
  review_state: string; photos: number; videos: number
  /** Photos and pictures from videos no model has looked at; an unread video counts as one. */
  unchecked: number
  animal: boolean; no_animal: boolean; uncertain: boolean
  suggestions: VisitSuggestion[]
  /** The first few only. */
  frames: VisitFrame[]
  best: { frame_id: number; viewable: boolean; category: DetectionCategory; score: number; bbox: Bbox | null } | null
  /** Left out for rangers. */
  has_person?: boolean; has_vehicle?: boolean
}
export type VisitsShow = 'all' | 'detected' | 'suggested'
export interface VisitsOut {
  batch_id: number
  /** Visits that match `show`; the summary is always over all of them. */
  total: number
  summary: {
    visits: number; files: number; animal: number; no_animal: number; unchecked: number; suggested: number
    person?: number; vehicle?: number
  }
  gap_seconds: number | null
  models: { detector: string | null; classifier: string | null; mock: boolean }
  rows: VisitRow[]
}
export interface VisitDetail {
  event_id: number
  frames: Array<{
    frame_id: number; viewable: boolean; t_offset_s: number | null
    boxes: Array<{ category: DetectionCategory; score: number; bbox: Bbox }>
  }>
}
export interface GetRoutes {
  '/api/visits/batches': { res: VisitsBatchesOut }
  '/api/visits': { query: { batch_id: number; limit?: number; offset?: number; show?: VisitsShow }; res: VisitsOut }
  '/api/visits/{event_id}': { params: { event_id: number }; res: VisitDetail }
}
export interface PostRoutes {
  '/api/visits/batches/{batch_id}/prepare': { params: { batch_id: number }; res: { job_id: number } }
}
