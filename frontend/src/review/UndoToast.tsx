import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertCircle, CheckCircle2, Undo2 } from 'lucide-react'
import { useEffect } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api/client'
import { useT } from '../i18n/useT'
import { Kbd } from '../ui/Kbd'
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
      {undo.error
        ? <AlertCircle aria-hidden className="size-4 shrink-0 text-[#ffcf7a]" />
        : <CheckCircle2 aria-hidden className="size-4 shrink-0 text-[#8fd3a5]" />}
      <span>{undo.error ? (undo.error as Error).message : t('saved_undo')}</span>
      <button type="button" disabled={undo.isPending} onClick={() => undo.mutate(undoable)}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg px-3 font-medium text-[#8fd3a5] transition-colors duration-100 hover:bg-white/10">
        <Undo2 aria-hidden className="size-4" />{t('undo')} <Kbd tone="dark">U</Kbd>
      </button>
    </Toast>)
}
