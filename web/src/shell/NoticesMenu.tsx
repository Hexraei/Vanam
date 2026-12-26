import { useCallback, useId, useRef } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { components } from '../api/schema'
import { useSession, useSessionRefresh } from '../auth/SessionProvider'
import { notificationBell } from '../assets/manifest'
import { formatNumber } from '../home/format'
import { t, tCount } from '../i18n'
import { useDismiss } from './useDismiss'

type Notice = components['schemas']['Notice']

function noticeText({ kind, count }: Notice): string {
  if (kind === 'mock_run') return t('notices.mock_run')
  return tCount(`notices.${kind}`, count, { n: formatNumber(count) })
}

export function NoticesMenu({ open, onOpenChange }: { open: boolean; onOpenChange(v: boolean): void }) {
  const { noticesCount } = useSession()
  const popId = useId()
  const wrap = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const close = useCallback(() => onOpenChange(false), [onOpenChange])
  useDismiss(open, close, wrap, trigger)

  // Fetched when the menu opens (fresh list each time); the badge uses the session count.
  const { data, isPending, isError, dataUpdatedAt } = useQuery({
    queryKey: ['notices'],
    queryFn: () => api.get('/api/notices'),
    enabled: open,
    staleTime: 0,
    retry: false,
  })
  useSessionRefresh(dataUpdatedAt)

  return (
    <div className="menu" ref={wrap}>
      <button
        type="button"
        ref={trigger}
        className="toolbar__btn toolbar__icon-btn"
        aria-expanded={open}
        aria-controls={popId}
        onClick={() => onOpenChange(!open)}
      >
        <img src={notificationBell} alt="" aria-hidden="true" />
        <span className="sr-only">{t('toolbar.notices')}</span>
        {noticesCount > 0 && <span className="badge">{noticesCount}</span>}
      </button>
      {open && (
        <div id={popId} className="popover popover--notices" role="dialog" aria-label={t('notices.title')}>
          <h2 className="popover__title">{t('notices.title')}</h2>
          {isPending && <p className="popover__text" role="status">{t('notices.loading')}</p>}
          {isError && <p className="popover__text" role="alert">{t('notices.error')}</p>}
          {data && data.length === 0 && <p className="popover__text">{t('notices.none')}</p>}
          {data && data.length > 0 && (
            <ul className="notice-list">
              {data.map((n) => (
                <li key={n.kind} className={`notice notice--${n.severity}`}>
                  <span className="notice__severity">
                    {t(n.severity === 'warning' ? 'notices.severity_warning' : 'notices.severity_info')}
                  </span>
                  <span className="notice__detail">
                    {n.kind === 'mock_run' ? noticeText(n) : (
                      <Link to="/import" onClick={close}>{noticeText(n)}</Link>
                    )}
                  </span>
                  <span className="notice__count">{formatNumber(n.count)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}
