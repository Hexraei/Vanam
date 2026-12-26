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

  it('accepts a single batch path of digits and nothing else under it', () => {
    expect(isKnownPath('/import/batches/12')).toBe(true)
    for (const bad of ['/import/batches/', '/import/batches/x', '/import/batches/1/2', '/import/batches/1?x=1',
      '/import/batches/-1', '/import/batches/1234567890', '/import/batches/1%2F..', '/import/batches/1\n'])
      expect(isKnownPath(bad)).toBe(false)
  })
})
