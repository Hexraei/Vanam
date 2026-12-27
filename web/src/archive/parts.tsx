import { type ReactNode, useState } from 'react'
import { Link } from 'react-router-dom'
import { chevronActive } from '../assets/manifest'
import { formatNumber } from '../home/format'
import { t } from '../i18n'
import { useHeadingFocus } from '../import/useHeadingFocus'
import { PAGE } from './data'

const backBody = (label: string) => (
  <><img src={chevronActive} alt="" aria-hidden="true" />{label}</>
)

/** Back link, heading (focused when the screen opens) and the line under it. */
export function Header({ title, sub, back, onBack }:
  { title: string; sub: string; back?: string; onBack?(): void }) {
  const heading = useHeadingFocus<HTMLHeadingElement>()
  return (
    <header className="archive__head">
      {onBack
        ? <button type="button" className="archive-back" onClick={onBack}>{backBody(t('archive.back'))}</button>
        : <Link className="archive-back" to={back ?? '/archive'}>{backBody(t('archive.back'))}</Link>}
      <h1 className="archive__title" tabIndex={-1} ref={heading}>{title}</h1>
      <p className="archive__sub">{sub}</p>
    </header>
  )
}

/** One line of the settings-like lists: name, hint and a value; a link when `to` is given. */
export function Row({ name, hint, value, to }: { name: string; hint: string; value?: string; to?: string }) {
  const body = (
    <>
      <span className="archive-row__text">
        <span className="archive-row__name">{name}</span>
        <span className="archive-row__hint">{hint}</span>
      </span>
      <span className="archive-row__value">
        {value}{to && <img src={chevronActive} alt="" aria-hidden="true" />}
      </span>
    </>
  )
  return <li>{to ? <Link className="archive-row archive-row--link" to={to}>{body}</Link>
    : <div className="archive-row">{body}</div>}</li>
}

/** A photo from the server. When it cannot be opened, says so instead of showing nothing. */
export function Photo({ src, alt, className, lazy = false, onReady }:
  { src: string; alt: string; className: string; lazy?: boolean; onReady?(ok: boolean): void }) {
  const [failed, setFailed] = useState(false)
  if (failed) return <span className={`${className} archive-photo--failed`}>{t('archive.photo_failed')}</span>
  return (
    <img className={className} src={src} alt={alt} loading={lazy ? 'lazy' : undefined} decoding={lazy ? 'async' : undefined}
      onLoad={() => onReady?.(true)}
      onError={() => { setFailed(true); onReady?.(false) }} />
  )
}

export function Loading() {
  return <p role="status" className="archive__sub">{t('archive.loading')}</p>
}

export function LoadError({ onRetry }: { onRetry(): void }) {
  return (
    <p role="alert" className="archive-alert">
      {t('archive.error')}{' '}
      <button type="button" className="archive-link" onClick={onRetry}>{t('archive.retry')}</button>
    </p>
  )
}

export function Pager({ offset, total, onGo }: { offset: number; total: number; onGo(offset: number): void }) {
  if (total <= PAGE && offset === 0) return null
  return (
    <div className="archive-pager">
      <button type="button" className="archive-link" disabled={offset === 0}
        onClick={() => onGo(Math.max(0, offset - PAGE))}>{t('archive.previous')}</button>
      <span>{t('archive.page', {
        from: formatNumber(Math.min(offset + 1, total)), to: formatNumber(Math.min(offset + PAGE, total)),
        total: formatNumber(total),
      })}</span>
      <button type="button" className="archive-link" disabled={offset + PAGE >= total}
        onClick={() => onGo(offset + PAGE)}>{t('archive.next')}</button>
    </div>
  )
}

export function Key({ children }: { children: ReactNode }) {
  return <kbd className="archive-key" aria-hidden="true">{children}</kbd>
}
