import { Ban, Check, CircleSlash, SkipForward, Undo2 } from 'lucide-react'
import { useT } from '../i18n/useT'
import { Button } from '../ui/Button'
import { Kbd } from '../ui/Kbd'

export type Action = 'confirm' | 'wrong' | 'empty' | 'skip' | 'undo'

/** The decision bar: one primary action (Confirm), the rest secondary, Undo set apart.
 * On a phone the buttons share the width so each stays easy to hit. */
export function ActionBar({ enabled, onAction }:
  { enabled: Record<Action, boolean>, onAction: (a: Action) => void }) {
  const t = useT()
  return (
    <div className="shrink-0 border-t border-line bg-surface/95 px-3 py-3 shadow-[0_-4px_12px_-6px_rgb(27_31_26/0.08)] backdrop-blur sm:px-4">
      <div className="mx-auto grid max-w-screen-2xl grid-cols-4 gap-2 sm:flex sm:flex-wrap sm:items-center">
        <Button variant="primary" size="lg" className="col-span-4 sm:min-w-40" disabled={!enabled.confirm}
                onClick={() => onAction('confirm')}>
          <Check aria-hidden className="size-5" />{t('confirm')}<Kbd tone="onAccent">⏎</Kbd>
        </Button>
        <Button className="max-sm:px-2" disabled={!enabled.wrong} onClick={() => onAction('wrong')}>
          <Ban aria-hidden className="size-4 text-protect/80" />{t('wrong')}<Kbd>R</Kbd>
        </Button>
        <Button className="max-sm:px-2" disabled={!enabled.empty} onClick={() => onAction('empty')}>
          <CircleSlash aria-hidden className="size-4 text-muted" />{t('empty')}<Kbd>E</Kbd>
        </Button>
        <Button className="max-sm:px-2" disabled={!enabled.skip} onClick={() => onAction('skip')}>
          <SkipForward aria-hidden className="size-4 text-muted" />{t('skip')}<Kbd>S</Kbd>
        </Button>
        <Button variant="quiet" className="max-sm:px-2 sm:ml-auto" disabled={!enabled.undo} onClick={() => onAction('undo')}>
          <Undo2 aria-hidden className="size-4" />{t('undo')}<Kbd>U</Kbd>
        </Button>
      </div>
    </div>)
}
