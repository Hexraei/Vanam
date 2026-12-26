import { describe, expect, it } from 'vitest'
import { KNOWN_PATHS, isKnownPath } from './paths'

describe('isKnownPath', () => {
  it.each(['//evil.example', '/\\evil', '\\\\evil', 'https://evil.example',
    'javascript:alert(1)', '/login', '', '/unknown', '/visits/', '/visits?x=1', null, undefined, 5])(
    'rejects %s', (v) => expect(isKnownPath(v)).toBe(false))

  it.each(KNOWN_PATHS.filter((p) => p !== '/login'))('accepts %s', (p) => {
    expect(isKnownPath(p)).toBe(true)
  })

  it('accepts /import/settings and nothing deeper', () => {
    expect(isKnownPath('/import/settings')).toBe(true)
    expect(isKnownPath('/import/settings/x')).toBe(false)
  })

  it('accepts one detection event in either review, and nothing under it', () => {
    for (const ok of ['/review/7', '/review/second/7', '/review/grid']) expect(isKnownPath(ok)).toBe(true)
    for (const bad of ['/review/', '/review/x', '/review/7/8', '/review/second', '/review/second/x',
      '/review/7?mode=review', '/review/1234567890']) expect(isKnownPath(bad)).toBe(false)
  })

  it('accepts a single import path of digits and nothing else under it', () => {
    expect(isKnownPath('/import/jobs/12')).toBe(true)
    for (const bad of ['/import/jobs/', '/import/jobs/x', '/import/jobs/1/2', '/import/jobs/1?x=1',
      '/import/jobs/-1', '/import/jobs/1234567890', '/import/jobs/1%2F..', '/import/jobs/1\n'])
      expect(isKnownPath(bad)).toBe(false)
  })

  it('accepts a single candidate model path of digits', () => {
    expect(isKnownPath('/model-checks/candidates/3')).toBe(true)
    for (const bad of ['/model-checks/candidates/', '/model-checks/candidates/x', '/model-checks/candidates/1/2'])
      expect(isKnownPath(bad)).toBe(false)
  })

  it('accepts a saved report by its id and nothing else under it', () => {
    expect(isKnownPath('/reports/saved/range-20261226T101112-123456')).toBe(true)
    expect(isKnownPath('/reports/saved/camtrap-20261226T101112-123456')).toBe(true)
    for (const bad of ['/reports/saved/', '/reports/saved/x', '/reports/saved/range-20261226T101112-123456/x',
      '/reports/saved/range-20261226T101112-123456?x=1', '/reports/saved/..', '/reports/other'])
      expect(isKnownPath(bad)).toBe(false)
  })
})
