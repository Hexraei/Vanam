import type { DecisionBody, DecisionKind, Suggestion } from '../api/types'

/** A species the reviewer picked from the list or typed. */
export interface Added { key: string; name: string; count?: number }

/** What the reviewer has done on this event so far. Nothing starts ticked. */
export interface Draft {
  ticked: ReadonlySet<number>
  /** Suggestions marked "not this". */
  wrong: ReadonlySet<number>
  added: readonly Added[]
  detectionId?: number
}
export const emptyDraft: Draft = { ticked: new Set(), wrong: new Set(), added: [] }

const toggled = (set: ReadonlySet<number>, id: number): Set<number> => {
  const next = new Set(set)
  if (!next.delete(id)) next.add(id)
  return next
}

/** With a box chosen the answer names exactly one species, so a tick replaces the others. */
export function toggleTick(d: Draft, id: number): Draft {
  if (d.wrong.has(id)) return d
  if (d.detectionId === undefined) return { ...d, ticked: toggled(d.ticked, id) }
  return { ...d, ticked: d.ticked.has(id) ? new Set() : new Set([id]), added: [] }
}

export function toggleWrong(d: Draft, id: number): Draft {
  const ticked = new Set(d.ticked)
  ticked.delete(id)
  return { ...d, ticked, wrong: toggled(d.wrong, id) }
}

export function toggleBox(d: Draft, id: number): Draft {
  if (d.detectionId === id) return { ...d, detectionId: undefined }
  return { ...d, detectionId: id, ticked: new Set(), added: d.added.slice(-1) }
}

export function addSpecies(d: Draft, a: Added): Draft {
  if (d.detectionId !== undefined) return { ...d, ticked: new Set(), added: [a] }
  return { ...d, added: [...d.added.filter((x) => x.key !== a.key), a] }
}

export const removeSpecies = (d: Draft, key: string): Draft =>
  ({ ...d, added: d.added.filter((x) => x.key !== key) })

/**
 * The draft that Accept would save, or null when it is not clear what to accept. A single
 * suggestion is the one species named above the button, so Accept means that one; among several
 * the reviewer has to tick.
 */
export function acceptable(d: Draft, suggestions: readonly Suggestion[]): Draft | null {
  if (d.ticked.size > 0 || d.added.length > 0) return d
  const only = suggestions.length === 1 ? suggestions[0] : undefined
  return only && !d.wrong.has(only.id) ? { ...d, ticked: new Set([only.id]) } : null
}

export const NOTE_MAX = 500

/**
 * Only suggestions actively marked "not this" are sent as wrong; untouched ones mean nothing.
 * The note is kept with the decision, trimmed; blank is left out.
 */
export function buildDecision(d: Draft, kind: DecisionKind, suggestions: readonly Suggestion[],
  standingId: number | null, note = ''): DecisionBody {
  const text = note.trim().slice(0, NOTE_MAX)
  const base = { kind, expected_action_id: standingId, ...(text === '' ? {} : { note: text }) }
  if (kind === 'skip' || kind === 'empty') return { ...base, labels: [], wrong_ids: [] }
  const wrong_ids = suggestions.filter((s) => d.wrong.has(s.id)).map((s) => s.id)
  if (kind === 'cant_tell') return { ...base, labels: [], wrong_ids }
  const ticked = suggestions.filter((s) => d.ticked.has(s.id) && !d.wrong.has(s.id))
  const labels = ticked.map((s) => s.label.raw)
  const counts: Record<string, number> = {}
  for (const a of d.added) {
    // The same species may be ticked and picked: the server keeps one label, so send one.
    const label = ticked.find((s) => s.label.key === a.key)?.label.raw ?? a.key
    if (!labels.includes(label)) labels.push(label)
    if (a.count !== undefined) counts[label] = a.count
  }
  return {
    ...base, labels, wrong_ids,
    ...(Object.keys(counts).length > 0 ? { counts } : {}),
    ...(d.detectionId !== undefined ? { detection_id: d.detectionId } : {}),
  }
}
