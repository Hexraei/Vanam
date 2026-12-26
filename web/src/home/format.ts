/** Formatting helpers. Times from the API are already in the project's time zone; the wall
 * clock in the string is shown as is (no browser time zone conversion). */
/** Document language; plain "en" is read as en-GB (day first, 24-hour clock) like the design. */
export const lang = () => {
  const l = document.documentElement.lang || 'en'
  return l === 'en' ? 'en-GB' : l
}

// Intl formatters are costly to build; keep one per language and option set.
const numberFormats = new Map<string, Intl.NumberFormat>()
const dateFormats = new Map<string, Intl.DateTimeFormat>()
function dateFormat(opts: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  const key = `${lang()}|${JSON.stringify(opts)}`
  let f = dateFormats.get(key)
  if (!f) dateFormats.set(key, f = new Intl.DateTimeFormat(lang(), opts))
  return f
}

export function formatNumber(n: number): string {
  const key = lang()
  let f = numberFormats.get(key)
  if (!f) numberFormats.set(key, f = new Intl.NumberFormat(key))
  return f.format(n)
}

const PARTS = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/

function wall(text: string | null | undefined): { date: Date; hasTime: boolean } | null {
  if (!text) return null
  const m = PARTS.exec(text)
  if (!m) return null
  const [y, mo, d, h, mi] = [+m[1], +m[2], +m[3], +(m[4] ?? 0), +(m[5] ?? 0)]
  const date = new Date(Date.UTC(y, mo - 1, d, h, mi))
  // Date.UTC rolls 2026-13-45 over to a real date; only accept what was actually written.
  const exact = date.getUTCFullYear() === y && date.getUTCMonth() === mo - 1
    && date.getUTCDate() === d && h < 24 && mi < 60
  return exact ? { date, hasTime: m[4] !== undefined } : null
}

export function formatDay(text: string | null | undefined): string | null {
  const w = wall(text)
  if (!w) return null
  return dateFormat({
    timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric',
  }).format(w.date)
}

/** "20 Dec, 18:36"; null when the text is absent or not a date-time. */
export function formatStamp(text: string | null | undefined): string | null {
  const w = wall(text)
  if (!w || !w.hasTime) return null
  return dateFormat({
    timeZone: 'UTC', day: 'numeric', month: 'short',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).format(w.date)
}

export function formatRange(from: string, to: string): string | null {
  const a = wall(from)
  const b = wall(to)
  if (!a || !b) return null
  return dateFormat({
    timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric',
  }).formatRange(a.date, b.date)
}

/** Weekday and date for a bar label, e.g. "Mon 14 Dec". */
export function formatWeekday(text: string): string | null {
  const w = wall(text)
  if (!w) return null
  return dateFormat({
    timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short',
  }).format(w.date)
}

/** Times from these sources are real clock readings; anything else is an estimate. */
export const isTrueTime = (quality: string | null | undefined) =>
  quality === 'exif' || quality === 'container'

/** ISO week string 'YYYY-Www' for a date; null outside years the API handles sensibly. */
export function isoWeekOf(d: Date): string | null {
  const t = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()))
  t.setUTCDate(t.getUTCDate() + 4 - (t.getUTCDay() || 7))
  const year = t.getUTCFullYear()
  if (!(year >= 1000 && year <= 9998)) return null
  const week = Math.ceil(((t.getTime() - Date.UTC(year, 0, 1)) / 86_400_000 + 1) / 7)
  return `${year}-W${String(week).padStart(2, '0')}`
}

/** The ISO week `delta` weeks after the week starting on `mondayIso` ('YYYY-MM-DD'). */
export function shiftWeek(mondayIso: string, delta: number): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(mondayIso)
  if (!m) return null
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3] + 7 * delta))
  return Number.isNaN(d.getTime()) ? null : isoWeekOf(d)
}

/** The ISO week containing the browser's current local date (the newest week with captures). */
export function currentIsoWeek(): string | null {
  const n = new Date()
  return isoWeekOf(new Date(Date.UTC(n.getFullYear(), n.getMonth(), n.getDate())))
}

/** The same moment as a wall-clock text of this computer, for server times that are in UTC. */
export function toLocal(utc: string): string {
  const d = new Date(utc)
  if (Number.isNaN(d.getTime())) return ''
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 19)
}
