import type { QueryClient } from '@tanstack/react-query'
import { clearUndo } from '../review/undoStore'

/** Forget everything cached for the signed-out user (events, queue, status) so the next
 * person on a shared laptop never sees it, and drop any pending undo. The public i18n
 * catalogue is kept so the login page does not flash raw message keys. */
export function handleSignedOut(client: QueryClient): void {
  client.removeQueries({ predicate: (q) => q.queryKey[0] !== 'i18n' })
  clearUndo()
  client.setQueryData(['session'], null)
}
