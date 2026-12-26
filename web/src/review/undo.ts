import { createContext, useContext } from 'react'
import type { CopyKey } from '../i18n'

export interface Saved { eventId: number; actionId: number; text: CopyKey }
export interface UndoApi {
  /** Tell the reviewer what was saved and offer to undo it, on the page `path` and in the queue. */
  offer(saved: Saved, path: string): void
  /** Undoes the decision on offer; false when none is. */
  undoLast(): boolean
}
export const UndoContext = createContext<UndoApi | null>(null)

export function useUndo(): UndoApi {
  const v = useContext(UndoContext)
  if (!v) throw new Error('useUndo must be used inside ReviewLayout')
  return v
}
