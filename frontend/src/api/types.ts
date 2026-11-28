export type Role = 'ranger' | 'protection' | 'range_officer' | 'admin'
export type Lang = 'en' | 'ta'

export interface User { id: number, name: string, role: Role }
export interface Session { user: User, csrf: string }
export interface Status { mock: boolean, pending: number, user: User & { ui_lang: Lang } }
export interface Catalog { messages: Record<string, string>, ta_reviewed: boolean }
