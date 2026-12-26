import { useEffect, useRef } from 'react'

/** A ref for the page heading; when `enabled`, focus moves to it once on mount (after a result). */
export function useHeadingFocus<T extends HTMLElement>(enabled = true) {
  const ref = useRef<T>(null)
  useEffect(() => {
    if (enabled) ref.current?.focus()
  }, [enabled])
  return ref
}
