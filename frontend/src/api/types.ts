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
