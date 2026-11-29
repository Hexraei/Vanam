import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api/client'
import { eventQuery } from '../api/queries'
import type { EventDetail } from '../api/types'
import { offerUndo } from './undoStore'

type Mode = 'review' | 'second_review'


/** Preloads the next event (data and first image) while this one is open, and returns
 * `advance`, which moves on after a save and offers Undo for review decisions. */
export function useAdvance(event: EventDetail | undefined, mode: Mode, camera: string | null) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const next = event?.next_event_id ?? null

  useEffect(() => {
    if (next === null) return
    let cancelled = false
    void client.prefetchQuery({
      queryKey: ['event', next, mode, camera],
      queryFn: () => api.get<EventDetail>(`/api/events/${next}${eventQuery(mode, camera)}`),
    }).then(() => {
      const first = client.getQueryData<EventDetail>(['event', next, mode, camera])?.frames[0]
      if (!cancelled && first) new Image().src = `/api/frames/${first.id}`
    })
    return () => { cancelled = true }
  }, [client, next, mode, camera])

  return (savedEventId: number, nextEventId: number | null, undoAction: number | null) => {
    void client.invalidateQueries({ queryKey: ['queue'] })
    void client.invalidateQueries({ queryKey: ['status'] })
    void client.invalidateQueries({ queryKey: ['event', savedEventId] })
    if (undoAction !== null) offerUndo({ eventId: savedEventId, actionId: undoAction })
    navigate(nextEventId === null ? '/review' : `/review/${nextEventId}${eventQuery(mode, camera)}`)
  }
}
