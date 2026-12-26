import { describe, expect, it } from 'vitest'
import en from './en.json'
import allowlist from './copy-allowlist.json'
import { checkCopy } from './copy-lint'

describe('copy lint on the real en.json', () => {
  it('has copy to lint', () => {
    expect(Object.keys(en).length).toBeGreaterThan(10)
  })

  it('has no banned words or "animals" outside the allow-list', () => {
    expect(checkCopy(en, allowlist.allow)).toEqual([])
  })
})

describe('checkCopy', () => {
  it.each(['Animals detected', '{n} animals', 'Total animals', 'Animals seen', 'Animal'])(
    'flags %s', (text) => {
      expect(checkCopy({ k: text }, {})).not.toEqual([])
    })

  it.each(['accuracy', 'Saves time', 'Population', 'census', 'faster', 'Accurate'])(
    'flags banned word in %s', (text) => {
      expect(checkCopy({ k: text }, {})).not.toEqual([])
    })

  it.each(['Safe', 'Your files are safe', 'safe copy'])('flags "safe" in %s', (text) => {
    expect(checkCopy({ k: text }, {})).not.toEqual([])
  })

  it('has no allow-list entry for any import copy', () => {
    expect(Object.keys(allowlist.allow).filter((k) => k.startsWith('import.'))).toEqual([])
  })

  it('accepts clean copy', () => {
    expect(checkCopy({ k: 'Detection events' }, {})).toEqual([])
  })

  it('accepts an allow-listed key with a written reason', () => {
    expect(checkCopy({ k: 'not individual animals' }, { k: 'Caption explains it is not a count.' }))
      .toEqual([])
  })

  it('fails an allow-listed key whose reason is short', () => {
    expect(checkCopy({ k: 'not individual animals' }, { k: 'ok' })).not.toEqual([])
  })

  it('fails an allow-listed key that does not exist in en.json', () => {
    expect(checkCopy({ k: 'Fine' }, { gone: 'A long enough reason here.' })).not.toEqual([])
  })
})
