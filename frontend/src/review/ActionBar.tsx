import { Ban, Check, CircleSlash, SkipForward, Undo2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { useT } from '../i18n/useT'
import { Button } from '../ui/Button'

export type Action = 'confirm' | 'wrong' | 'empty' | 'skip' | 'undo'

function Key({ children }: { children: ReactNode }) {
  return <kbd className="rounded border border-current/30 px-1.5 text-xs opacity-70">{children}</kbd>
}

/** The decision bar: one primary action (Confirm), the rest secondary. */
export function ActionBar({ enabled, onAction }:
  { enabled: Record<Action, boolean>, onAction: (a: Action) => void }) {
  const t = useT()
  return (
    <div className="flex shrink-0 flex-wrap items-center gap-2 border-t border-line bg-surface px-4 py-3">
      <Button variant="primary" disabled={!enabled.confirm} onClick={() => onAction('confirm')}>
        <Check aria-hidden className="size-4" />{t('confirm')}<Key>⏎</Key>
      </Button>
      <Button disabled={!enabled.wrong} onClick={() => onAction('wrong')}>
        <Ban aria-hidden className="size-4" />{t('wrong')}<Key>R</Key>
      </Button>
      <Button disabled={!enabled.empty} onClick={() => onAction('empty')}>
        <CircleSlash aria-hidden className="size-4" />{t('empty')}<Key>E</Key>
      </Button>
      <Button disabled={!enabled.skip} onClick={() => onAction('skip')}>
        <SkipForward aria-hidden className="size-4" />{t('skip')}<Key>S</Key>
      </Button>
      <Button variant="quiet" className="ml-auto" disabled={!enabled.undo} onClick={() => onAction('undo')}>
        <Undo2 aria-hidden className="size-4" />{t('undo')}<Key>U</Key>
      </Button>
    </div>)
}
