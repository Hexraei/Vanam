import { useEffect } from 'react'

const ACTIVITY = ['pointerdown', 'pointermove', 'keydown', 'wheel'] as const
const MAX_TIMEOUT = 2 ** 31 - 1 // longer delays make setTimeout fire at once

/**
 * Calls `onIdle` once after `minutes` without pointer or key activity. It compares clock times,
 * so a computer that slept past the limit locks on waking instead of being woken by the click.
 * This only hides the screen; the server decides when the session itself ends.
 */
export function useIdleLock(minutes: number | null, onIdle: () => void): void {
  useEffect(() => {
    if (minutes === null) return
    const limit = minutes * 60_000
    let last = Date.now()
    let timer = 0
    let done = false
    const check = () => {
      if (done) return
      const left = last + limit - Date.now()
      window.clearTimeout(timer)
      if (left <= 0) {
        done = true
        onIdle()
      } else {
        timer = window.setTimeout(check, Math.min(left, MAX_TIMEOUT))
      }
    }
    const active = () => {
      if (Date.now() - last >= limit) check()
      else last = Date.now()
    }
    check()
    for (const e of ACTIVITY) window.addEventListener(e, active, { capture: true, passive: true })
    document.addEventListener('visibilitychange', check)
    return () => {
      done = true
      window.clearTimeout(timer)
      for (const e of ACTIVITY) window.removeEventListener(e, active, { capture: true })
      document.removeEventListener('visibilitychange', check)
    }
  }, [minutes, onIdle])
}
