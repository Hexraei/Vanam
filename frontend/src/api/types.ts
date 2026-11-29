export type Role = 'ranger' | 'protection' | 'range_officer' | 'admin'
export type Lang = 'en' | 'ta'

export interface User { id: number, name: string, role: Role }
export interface Session { user: User, csrf: string }
export interface Status { mock: boolean, pending: number, user: User & { ui_lang: Lang } }
export interface Catalog { messages: Record<string, string>, ta_reviewed: boolean }

export interface LabelView { key: string, common: string | null, scientific: string | null, raw: string }
export type Priority = 'protection' | 'uncertain' | 'normal' | 'low'
export type QueueState = 'pending' | 'skipped' | 'second_review'
export interface QueueRow {
  event_id: number
  priority: Priority
  start_utc: string | null
  camera: string | null
  top: LabelView | null
  chips: string[]
  thumb_frame_id: number | null
}

export interface Box { detection_id: number, category: string, conf: number, bbox: number[] }
export interface Frame { id: number, t_offset_s: number | null, boxes: Box[] }
export interface Suggestion { id: number, rank: number, score: number, label: LabelView }
export interface EventDetail {
  id: number
  priority: Priority
  camera: string | null
  start_utc: string | null
  end_utc: string | null
  review_state: string
  chips: string[]
  blind: boolean
  mode: 'review' | 'second_review'
  frames: Frame[]
  suggestions: Suggestion[]
  standing: { id: number, action: string, labels: string[] } | null
  next_event_id: number | null
}
export type DecisionKind = 'confirm' | 'cant_tell' | 'empty' | 'skip'
export interface DecisionBody {
  kind: DecisionKind
  labels: string[]
  wrong_ids: number[]
  counts?: Record<string, number>
  detection_id?: number
  expected_action_id?: number | null
}
export interface DecisionResult { action_id: number, next_event_id: number | null }

export type TriageKind = 'empty' | 'species'
export interface TriagePage { total: number, rows: QueueRow[] }
export interface TriageSummary { empty: number, species: { raw: string, count: number, label: LabelView }[] }
export interface TriageSaved { event_id: number, action_id: number }
export interface TriageResult { saved: TriageSaved[], refused: { event_id: number, error: string }[] }
