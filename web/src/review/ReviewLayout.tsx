import { useMemo, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { api } from '../api/client'
import { t } from '../i18n'
import { describeError, useRefreshReview } from './data'
import { UndoContext, type Saved, type UndoApi } from './undo'
import './review.css'

/** Around every review page: remembers the last saved decision and offers Undo for it. */
export function ReviewLayout() {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const refresh = useRefreshReview()
  const [last, setLast] = useState<{ saved: Saved; path: string } | null>(null)
  const { mutate, reset, isPending, error } = useMutation({
    // The saved action goes along: if anyone changed the event since, the server refuses.
    mutationFn: (s: Saved) => api.post('/api/events/{event_id}/undo', { action_id: s.actionId },
      { params: { event_id: s.eventId } }),
    onSuccess: (_out, s) => {
      setLast(null)
      void navigate(`/review/${s.eventId}`)
    },
    onSettled: refresh,
  })
  // Only where the save led to, and in the queue: on any other event Undo means that event's decision.
  const saved = last && (pathname === last.path || pathname === '/review') ? last.saved : null
  const undo = useMemo<UndoApi>(() => ({
    offer: (s, path) => { reset(); setLast({ saved: s, path }) },
    undoLast: () => {
      if (!saved) return false
      if (!isPending) mutate(saved)
      return true
    },
  }), [saved, isPending, mutate, reset])

  return (
    <UndoContext.Provider value={undo}>
      <Outlet />
      <div className="review-toast" role="status">
        {saved && (
          <div className="review-toast__box" key={saved.actionId}>
            <span>{t(error ? describeError(error) : saved.text)}</span>
            {!error && (
              <button type="button" className="review-toast__undo" disabled={isPending} onClick={() => mutate(saved)}>
                {t(isPending ? 'review.undoing' : 'review.undo')} <kbd>U</kbd>
              </button>
            )}
          </div>
        )}
      </div>
    </UndoContext.Provider>
  )
}
