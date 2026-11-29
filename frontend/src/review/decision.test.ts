import { describe, expect, it } from 'vitest'
import { buildDecision, emptyState, enterAction } from './decision'

const SUGG = [{ id: 11, raw: 'deer' }, { id: 12, raw: 'sus scrofa' }]

describe('decision', () => {
  it('nothing ticked + Enter opens picker', () => {
    expect(enterAction(emptyState())).toBe('picker')
    expect(enterAction({ ...emptyState(), ticked: new Set([11]) })).toBe('confirm')
    expect(enterAction({ ...emptyState(), added: ['bos gaurus'] })).toBe('confirm')
  })

  it('untouched suggestions never appear in wrong_ids', () => {
    const state = { ...emptyState(), ticked: new Set([11]) }
    expect(buildDecision(state, 'confirm', SUGG)).toEqual({
      kind: 'confirm', labels: ['deer'], wrong_ids: [] })
  })

  it('a suggestion marked wrong is never sent as a label', () => {
    const state = { ...emptyState(), ticked: new Set([11]), wrong: new Set([11]),
                    added: ['axis axis'], counts: { 'axis axis': 2 } }
    expect(buildDecision(state, 'confirm', SUGG)).toEqual({
      kind: 'confirm', labels: ['axis axis'], wrong_ids: [11], counts: { 'axis axis': 2 } })
  })

  it('box link is carried; skip and empty carry nothing', () => {
    const state = { ...emptyState(), added: ['axis axis'], detectionId: 7 }
    expect(buildDecision(state, 'confirm', SUGG).detection_id).toBe(7)
    expect(buildDecision(state, 'skip', SUGG)).toEqual({ kind: 'skip', labels: [], wrong_ids: [] })
    expect(buildDecision(state, 'empty', SUGG)).toEqual({ kind: 'empty', labels: [], wrong_ids: [] })
  })

  it('cant_tell sends only the wrong ids', () => {
    const state = { ...emptyState(), ticked: new Set([12]), wrong: new Set([11]) }
    expect(buildDecision(state, 'cant_tell', SUGG)).toEqual({
      kind: 'cant_tell', labels: [], wrong_ids: [11] })
  })
})
