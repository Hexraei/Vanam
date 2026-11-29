import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api/client'
import { useT } from '../i18n/useT'
import { Toast } from '../ui/Toast'
import { commandFor } from './keymap'
import { clearUndo, useUndoable } from './undoStore'

/** "Saved · Undo" after a decision. U (or the button) undoes it and returns to that event. */
export function UndoToast() {
  const t = useT()
  const undoable = useUndoable()
  const navigate = useNavigate()
  const client = useQueryClient()
  const undo = useMutation({
    // The saved action travels with the request: if anyone changed the event since, the
    // server refuses instead of undoing their decision.
    mutationFn: ({ eventId, actionId }: { eventId: number, actionId: number }) =>
      api.send('POST', `/api/events/${eventId}/undo`, { action_id: actionId }),
    onSuccess: (_r, { eventId }) => {
      clearUndo()
      void client.invalidateQueries({ queryKey: ['event', eventId] })
      void client.invalidateQueries({ queryKey: ['queue'] })
      void client.invalidateQueries({ queryKey: ['status'] })
      navigate(`/review/${eventId}`)
    },
  })

  useEffect(() => {
    if (!undoable) return
    const onKey = (ev: KeyboardEvent) => {
      if (ev.defaultPrevented || commandFor(ev)?.type !== 'undo') return
      ev.preventDefault()
      if (!undo.isPending) undo.mutate(undoable)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [undoable, undo])

  if (!undoable) return null
  return (
    <Toast>
      <span>{undo.error ? (undo.error as Error).message : t('saved_undo')}</span>
      <button type="button" disabled={undo.isPending} onClick={() => undo.mutate(undoable)}
              className="min-h-11 rounded-md px-3 font-medium text-accent-soft underline-offset-2 hover:underline">
        {t('undo')} <kbd className="text-xs opacity-70">U</kbd>
      </button>
    </Toast>)
}
