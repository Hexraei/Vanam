import { useEffect, type RefObject } from 'react'

/**
 * While `open`: Escape closes and puts focus back on the trigger; a press outside
 * `container` closes without moving focus (the user chose somewhere else).
 */
export function useDismiss(
  open: boolean,
  onClose: () => void,
  container: RefObject<HTMLElement | null>,
  trigger: RefObject<HTMLElement | null>,
) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      onClose()
      trigger.current?.focus()
    }
    const onPress = (e: Event) => {
      if (container.current && !container.current.contains(e.target as Node)) onClose()
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('mousedown', onPress)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('mousedown', onPress)
    }
  }, [open, onClose, container, trigger])
}
