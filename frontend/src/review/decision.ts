import type { DecisionBody, DecisionKind } from '../api/types'

/** What the reviewer has done on this event so far. Nothing starts ticked (spec 7A.3). */
export interface ReviewState {
  ticked: Set<number>
  wrong: Set<number>
  added: string[]
  counts: Record<string, number>
  detectionId?: number
}

export const emptyState = (): ReviewState =>
  ({ ticked: new Set(), wrong: new Set(), added: [], counts: {} })

/** Enter with nothing chosen opens the picker instead of failing. */
export function enterAction(state: ReviewState): 'picker' | 'confirm' {
  const ticked = [...state.ticked].some((id) => !state.wrong.has(id))
  return ticked || state.added.length > 0 ? 'confirm' : 'picker'
}

/** Mirror of the server's resolve_decision inputs. Only suggestions the reviewer actively
 * marked Wrong are sent as rejections; untouched ones mean nothing. */
export function buildDecision(state: ReviewState, kind: DecisionKind,
                              suggestions: { id: number, raw: string }[]): DecisionBody {
  if (kind === 'skip' || kind === 'empty') return { kind, labels: [], wrong_ids: [] }
  const wrong_ids = suggestions.filter((s) => state.wrong.has(s.id)).map((s) => s.id)
  if (kind === 'cant_tell') return { kind, labels: [], wrong_ids }
  const labels = [
    ...suggestions.filter((s) => state.ticked.has(s.id) && !state.wrong.has(s.id)).map((s) => s.raw),
    ...state.added.filter((l) => !suggestions.some((s) => s.raw === l && state.ticked.has(s.id))),
  ]
  const body: DecisionBody = { kind, labels, wrong_ids }
  const counts = Object.fromEntries(Object.entries(state.counts).filter(([l]) => labels.includes(l)))
  if (Object.keys(counts).length > 0) body.counts = counts
  if (state.detectionId !== undefined) body.detection_id = state.detectionId
  return body
}
