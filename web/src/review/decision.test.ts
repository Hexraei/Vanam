import { describe, expect, it } from 'vitest'
import type { Suggestion } from '../api/types'
import { acceptable, addSpecies, buildDecision, emptyDraft, toggleBox, toggleTick, toggleWrong } from './decision'

const sug = (id: number, raw: string): Suggestion =>
  ({ id, rank: id, score: 0.5, label: { key: `k-${raw}`, common: raw, scientific: null, raw } })
const [a, b] = [sug(1, 'chital'), sug(2, 'gaur')]

describe('drafts', () => {
  it('accept means the one named suggestion, never one of several or one marked wrong', () => {
    expect([...acceptable(emptyDraft, [a])!.ticked]).toEqual([1])
    expect(acceptable(emptyDraft, [a, b])).toBeNull()
    expect(acceptable(emptyDraft, [])).toBeNull()
    expect(acceptable(toggleWrong(emptyDraft, 1), [a])).toBeNull()
  })

  it('sends ticked and added labels, wrong marks only where made, and notes for sent labels', () => {
    let d = toggleTick(emptyDraft, 1)
    d = toggleWrong(d, 2)
    d = addSpecies(d, { key: 'k-chital', name: 'chital', count: 3 }) // the ticked one again
    d = addSpecies(d, { key: 'sambar', name: 'Sambar' })
    expect(buildDecision(d, 'confirm', [a, b], 9)).toEqual({
      kind: 'confirm', labels: ['chital', 'sambar'], wrong_ids: [2], counts: { chital: 3 }, expected_action_id: 9 })
    expect(buildDecision(d, 'empty', [a, b], null))
      .toEqual({ kind: 'empty', labels: [], wrong_ids: [], expected_action_id: null })
    expect(buildDecision(d, 'cant_tell', [a, b], null).wrong_ids).toEqual([2])
  })

  it('sends a trimmed note with every kind, at most 500 characters, and nothing when it is blank', () => {
    for (const kind of ['confirm', 'cant_tell', 'empty', 'skip'] as const) {
      expect(buildDecision(emptyDraft, kind, [a], null, '  by the water  ')).toMatchObject({ kind, note: 'by the water' })
    }
    expect(buildDecision(emptyDraft, 'skip', [a], null, ' \n ')).not.toHaveProperty('note')
    expect(buildDecision(emptyDraft, 'skip', [a], null)).not.toHaveProperty('note')
    expect(buildDecision(emptyDraft, 'skip', [a], null, 'x'.repeat(600)).note).toHaveLength(500)
  })

  it('a chosen box ties exactly one species', () => {
    let d = toggleBox(toggleTick(toggleTick(emptyDraft, 1), 2), 77)
    expect(d.ticked.size).toBe(0)
    d = toggleTick(toggleTick(d, 1), 2)
    expect(buildDecision(d, 'confirm', [a, b], null)).toMatchObject({ labels: ['gaur'], detection_id: 77 })
    d = addSpecies(d, { key: 'x', name: 'X' })
    expect(buildDecision(d, 'confirm', [a, b], null).labels).toEqual(['x'])
    expect(toggleBox(d, 77).detectionId).toBeUndefined()
  })

  it('a suggestion marked wrong cannot stay ticked', () => {
    const d = toggleWrong(toggleTick(emptyDraft, 1), 1)
    expect(d.ticked.size).toBe(0)
    expect(toggleTick(d, 1)).toBe(d)
  })
})
