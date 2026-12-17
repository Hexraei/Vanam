import { Ban, Check, CircleSlash, SkipForward, Undo2 } from 'lucide-react'
import { useT } from '../i18n/useT'
import { Button } from '../ui/Button'
import { Kbd } from '../ui/Kbd'

export type Action = 'confirm' | 'wrong' | 'empty' | 'skip' | 'undo'

const side = 'flex-col gap-0.5 !px-2 min-h-16 rounded-2xl text-sm'

/** The decision block at the foot of the side panel: Confirm across the full width, the three
 * other answers as equal squares under it, and Undo set apart as a quiet link. */
export function ActionBar({ enabled, onAction }:
  { enabled: Record<Action, boolean>, onAction: (a: Action) => void }) {
  const t = useT()
  return (
    <div className="flex flex-col gap-2">
      <Button variant="primary" size="lg" className="w-full !rounded-2xl" disabled={!enabled.confirm}
              onClick={() => onAction('confirm')}>
        <Check aria-hidden className="size-5" />{t('confirm')}<Kbd tone="onAccent">⏎</Kbd>
      </Button>
      <div className="grid grid-cols-3 gap-2">
        <Button className={side} disabled={!enabled.wrong} onClick={() => onAction('wrong')}>
          <Ban aria-hidden className="size-5 text-protect" />
          <span className="inline-flex items-center gap-1.5">{t('wrong')}<Kbd>R</Kbd></span>
        </Button>
        <Button className={side} disabled={!enabled.empty} onClick={() => onAction('empty')}>
          <CircleSlash aria-hidden className="size-5 text-muted" />
          <span className="inline-flex items-center gap-1.5">{t('empty')}<Kbd>E</Kbd></span>
        </Button>
        <Button className={side} disabled={!enabled.skip} onClick={() => onAction('skip')}>
          <SkipForward aria-hidden className="size-5 text-muted" />
          <span className="inline-flex items-center gap-1.5">{t('skip')}<Kbd>S</Kbd></span>
        </Button>
      </div>
      <Button variant="quiet" className="self-center !min-h-11 text-sm" disabled={!enabled.undo} onClick={() => onAction('undo')}>
        <Undo2 aria-hidden className="size-4" />{t('undo')}<Kbd>U</Kbd>
      </Button>
    </div>)
}
