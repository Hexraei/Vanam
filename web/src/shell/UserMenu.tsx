import { useCallback, useId, useRef } from 'react'
import { useSession } from '../auth/SessionProvider'
import { t } from '../i18n'
import { useDismiss } from './useDismiss'

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  const letters = parts.length > 1 ? parts[0][0] + parts[parts.length - 1][0] : name.trim().slice(0, 2)
  return letters.toUpperCase()
}

export function UserMenu({ open, onOpenChange }: { open: boolean; onOpenChange(v: boolean): void }) {
  const { user, logout } = useSession()
  const popId = useId()
  const wrap = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const close = useCallback(() => onOpenChange(false), [onOpenChange])
  useDismiss(open, close, wrap, trigger)

  return (
    <div className="menu" ref={wrap}>
      <button
        type="button"
        ref={trigger}
        className="toolbar__btn toolbar__avatar"
        aria-label={t('toolbar.account')}
        aria-expanded={open}
        aria-controls={popId}
        data-initials={initials(user.name)}
        onClick={() => onOpenChange(!open)}
      >
        {/* The initials are drawn by CSS (::before): they are a picture of the person, not the button's text. */}
      </button>
      {open && (
        <div id={popId} className="popover popover--user" role="dialog" aria-label={t('toolbar.account')}>
          <p className="user__name">{user.name}</p>
          <p className="user__role">{user.role}</p>
          <button type="button" className="popover__action" onClick={() => void logout()}>
            {t('toolbar.sign_out')}
          </button>
        </div>
      )}
    </div>
  )
}
