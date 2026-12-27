import { useState, type SyntheticEvent } from 'react'
import { camera } from '../assets/manifest'
import { t } from '../i18n'

function PhotoMissing({ small = false }: { small?: boolean }) {
  return (
    <span className={small ? 'photo-missing photo-missing--small' : 'photo-missing'}>
      <img src={camera} alt="" aria-hidden="true" />
      <span className={small ? 'sr-only' : undefined}>{t('review.photo_none')}</span>
    </span>
  )
}

/**
 * A photo from the server, or a plain tile when there is none to show. The server answers "not found"
 * for a photo this role may not open, so the tile never says why.
 */
export function Photo({ frameId, thumb = false, small = false, lazy = false, className, onShown, onMissing }: {
  frameId: number | null; thumb?: boolean; small?: boolean; className: string
  /** Long lists: load when scrolled near. Not for photos whose arrival gates something (the grid). */
  lazy?: boolean
  onShown?(e: SyntheticEvent<HTMLImageElement>): void
  onMissing?(): void
}) {
  const [missing, setMissing] = useState<number | null>(null)
  if (frameId === null || missing === frameId) return <PhotoMissing small={small} />
  return (
    <img className={className} src={`/api/frames/${frameId}${thumb ? '/thumb' : ''}`} alt="" draggable={false}
      loading={lazy ? 'lazy' : undefined} decoding={lazy ? 'async' : undefined}
      onLoad={onShown} onError={() => { setMissing(frameId); onMissing?.() }} />
  )
}
