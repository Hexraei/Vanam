// What the server answers. The older routes (login, status, imports) return plain dicts, so the
// generated schema.d.ts has no response for them and they are written by hand here. Home, notices
// and the import actions have response models: their types below come from schema.d.ts itself.
// client.typetest.ts checks the table of routes against schema.d.ts.
import type { components } from './schema'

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
  /** 'cancelled' is what Stop leaves behind. */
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
  // Not sent by /api/imports: filled in from GET /api/import/batches/{id} (see mergeStatus in
  // import/data.ts). While that is missing, the page says so or leaves the matter out.
  can_stop?: boolean
  stopping?: boolean
  needs_acknowledgement?: boolean
  second_copy?: SecondCopy
  recheck?: RecheckSummary | null
  /** A second copy or a re-check of this import that is running now. */
  activity?: 'backup' | 'recheck' | null
}
export interface Card { path: string; label: string }
export interface CardsOut {
  import_enabled: boolean
  cards: Card[]
}
export interface ImportBody { source: string; camera?: string | null; label?: string | null }

// --- From the generated schema ---------------------------------------------------------------

type Schemas = components['schemas']
export type HomeOut = Schemas['HomeOut']
export type CameraPoint = Schemas['CameraPoint']
export type SpeciesRow = Schemas['SpeciesRow']
export type LatestPhoto = Schemas['LatestPhoto']
export type Notice = Schemas['Notice']
/** A folder a second copy may go to. `kind` is always 'folder' for now. */
export type BackupTarget = Schemas['SourceOut']
export type SecondCopy = Schemas['SecondCopy']
export type RecheckSummary = Schemas['RecheckSummary']
export type StartedOut = Schemas['StartedOut']
/** One import as the batch route sees it: progress, second copy, re-check, what is needed next. */
export type ImportStatus = Schemas['ImportStatus']

// --- The routes the app calls ---------------------------------------------------------------

export interface GetRoutes {
  '/api/status': { res: Status }
  '/api/imports/cards': { res: CardsOut }
  '/api/imports': { res: { jobs: ImportJob[] } }
  '/api/imports/{job_id}': { params: { job_id: number }; res: ImportJob }
  '/api/home': { query: { week?: string | null }; res: HomeOut }
  '/api/notices': { res: Notice[] }
  '/api/import/backup-targets': { res: BackupTarget[] }
  '/api/import/batches/{batch_id}': { params: { batch_id: number }; res: ImportStatus }
}
export interface PostRoutes {
  '/api/login': { body: LoginBody; res: LoginOut }
  '/api/logout': { res: undefined }
  '/api/imports': { body: ImportBody; res: { job: ImportJob; created: boolean } }
  '/api/imports/{job_id}/retry': { params: { job_id: number }; res: ImportJob }
  '/api/import/stop': { res: StartedOut }
  '/api/import/batches/{batch_id}/recheck': { params: { batch_id: number }; res: StartedOut }
  '/api/import/batches/{batch_id}/backup': { params: { batch_id: number }; body: { backup_id: string }; res: StartedOut }
  '/api/import/batches/{batch_id}/acknowledge': { params: { batch_id: number }; body: { reason: string }; res: ImportStatus }
}
