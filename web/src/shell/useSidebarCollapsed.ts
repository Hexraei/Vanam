import { useCallback, useState } from 'react'

export const SIDEBAR_KEY = 'vanam.sidebar.collapsed'
const NARROW = '(max-width: 1100px)'

function readStored(): boolean | null {
  try {
    const v = window.localStorage.getItem(SIDEBAR_KEY)
    return v === '1' ? true : v === '0' ? false : null
  } catch {
    return null // storage blocked
  }
}

function initial(): boolean {
  const stored = readStored()
  if (stored !== null) return stored
  return typeof window.matchMedia === 'function' && window.matchMedia(NARROW).matches
}

/** Collapsed state, persisted under SIDEBAR_KEY as "1"/"0". Storage failures are ignored. */
export function useSidebarCollapsed(): [boolean, () => void] {
  const [collapsed, setCollapsed] = useState(initial)
  const toggle = useCallback(() => {
    setCollapsed((c) => {
      try { window.localStorage.setItem(SIDEBAR_KEY, c ? '0' : '1') } catch { /* blocked */ }
      return !c
    })
  }, [])
  return [collapsed, toggle]
}
