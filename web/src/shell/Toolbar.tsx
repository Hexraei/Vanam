import { useId, useState } from 'react'
import { camera, capture, searchMagnifier } from '../assets/manifest'
import { t } from '../i18n'
import { useHomeCameraCounts } from '../home/data'
import { formatNumber } from '../home/format'
import { NoticesMenu } from './NoticesMenu'
import { UserMenu } from './UserMenu'

type Open = 'notices' | 'account' | null

/**
 * A control that cannot be used yet. aria-disabled (not `disabled`) keeps it keyboard
 * focusable, and the reason is both a title and a described-by text.
 */
function Unavailable({ icon, label, reason, className }:
  { icon: string; label: string; reason: string; className: string }) {
  const reasonId = useId()
  return (
    <button
      type="button"
      className={className}
      aria-disabled="true"
      aria-label={label}
      aria-describedby={reasonId}
      title={reason}
      onClick={(e) => e.preventDefault()}
    >
      <img src={icon} alt="" aria-hidden="true" />
      <span>{label}</span>
      <span id={reasonId} className="sr-only">{reason}</span>
    </button>
  )
}

export function Toolbar() {
  const [open, setOpen] = useState<Open>(null)
  const cameras = useHomeCameraCounts()
  const set = (which: Exclude<Open, null>) => (v: boolean) => setOpen(v ? which : null)
  return (
    <header className="toolbar">
      <Unavailable
        className="toolbar__btn toolbar__search"
        icon={searchMagnifier}
        label={t('toolbar.search')}
        reason={t('toolbar.search_disabled')}
      />
      {cameras && (
        <p className="toolbar__status">
          <img src={camera} alt="" aria-hidden="true" />
          <span>{t('toolbar.cameras_with_photos', {
            with: formatNumber(cameras.withPhotos), total: formatNumber(cameras.total),
          })}</span>
        </p>
      )}
      <Unavailable
        className="toolbar__btn toolbar__export"
        icon={capture}
        label={t('toolbar.export')}
        reason={t('toolbar.export_disabled')}
      />
      <NoticesMenu open={open === 'notices'} onOpenChange={set('notices')} />
      <UserMenu open={open === 'account'} onOpenChange={set('account')} />
    </header>
  )
}
