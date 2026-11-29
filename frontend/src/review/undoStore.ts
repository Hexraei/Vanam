import { useSyncExternalStore } from 'react'

/** The last saved decision that can still be undone from the toast (lives across pages). */
export interface Undoable { eventId: number, actionId: number }

const TOAST_MS = 8000
let current: Undoable | null = null
let timer: ReturnType<typeof setTimeout> | undefined
const listeners = new Set<() => void>()

function emit() { for (const l of listeners) l() }

export function offerUndo(u: Undoable): void {
  clearTimeout(timer)
  current = u
  timer = setTimeout(clearUndo, TOAST_MS)
  emit()
}

export function clearUndo(): void {
  clearTimeout(timer)
  if (current === null) return
  current = null
  emit()
}

export function getUndo(): Undoable | null { return current }

export function useUndoable(): Undoable | null {
  return useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l) },
                              getUndo, getUndo)
}
