import { describe, expect, it } from 'vitest'
import { commandFor } from './keymap'

function key(k: string, target: Element = document.body, extra: KeyboardEventInit = {}) {
  const e = new KeyboardEvent('keydown', { key: k, bubbles: true, ...extra })
  Object.defineProperty(e, 'target', { value: target })
  return e
}

describe('keymap', () => {
  it('maps decision keys', () => {
    expect(commandFor(key('3'))).toEqual({ type: 'tick', n: 3 })
    expect(commandFor(key('Enter'))).toEqual({ type: 'confirm' })
    expect(commandFor(key('r'))).toEqual({ type: 'wrong' })
    expect(commandFor(key('E'))).toEqual({ type: 'empty' })
    expect(commandFor(key('s'))).toEqual({ type: 'skip' })
    expect(commandFor(key('u'))).toEqual({ type: 'undo' })
    expect(commandFor(key('z', document.body, { ctrlKey: true }))).toEqual({ type: 'undo' })
    expect(commandFor(key('ArrowLeft'))).toEqual({ type: 'prev' })
    expect(commandFor(key('ArrowRight'))).toEqual({ type: 'next' })
    expect(commandFor(key('b'))).toEqual({ type: 'boxes' })
    expect(commandFor(key('/'))).toEqual({ type: 'picker' })
    expect(commandFor(key('Escape'))).toEqual({ type: 'back' })
    expect(commandFor(key('0'))).toBeNull()
    expect(commandFor(key('s', document.body, { ctrlKey: true }))).toBeNull()
  })

  it('keys ignored inside text inputs', () => {
    const input = document.createElement('input')
    const area = document.createElement('textarea')
    const editable = document.createElement('div')
    editable.setAttribute('contenteditable', 'true')
    for (const el of [input, area, editable]) {
      expect(commandFor(key('s', el))).toBeNull()
      expect(commandFor(key('1', el))).toBeNull()
    }
  })
})
