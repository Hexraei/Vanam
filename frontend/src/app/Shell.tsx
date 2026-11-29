import * as Menu from '@radix-ui/react-dropdown-menu'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, ChevronDown, Languages, LogOut } from 'lucide-react'
import { NavLink, Outlet, useNavigate } from 'react-router'
import { api, setCsrf } from '../api/client'
import { useCatalog, useStatus } from '../api/queries'
import type { Lang } from '../api/types'
import { useT } from '../i18n/useT'
import { UndoToast } from '../review/UndoToast'
import { MockStrip } from './MockStrip'
import { RAIL } from './rail'
import { handleSignedOut } from './signedOut'

const menuItem = 'flex min-h-11 cursor-pointer items-center gap-2 rounded-md px-3 outline-none data-[highlighted]:bg-accent-soft'
const menuBox = 'z-50 min-w-56 rounded-lg border border-line bg-surface p-1 shadow-lg'

function LanguageMenu({ current }: { current: Lang }) {
  const t = useT()
  const client = useQueryClient()
  const ta = useCatalog('ta').data
  const setLang = useMutation({
    mutationFn: (lang: Lang) => api.send('PUT', '/api/me/lang', { lang }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['status'] }),
  })
  const option = (lang: Lang, name: string, note?: string) => (
    <Menu.Item className={menuItem} onSelect={() => setLang.mutate(lang)}>
      <Check aria-hidden className={`size-4 ${current === lang ? '' : 'invisible'}`} />
      <span lang={lang}>{name}</span>
      {note && <span className="ml-auto pl-3 text-sm text-muted">{note}</span>}
    </Menu.Item>)
  return (
    <Menu.Root>
      <Menu.Trigger className="flex min-h-11 items-center gap-1 rounded-md px-2 hover:bg-accent-soft">
        <Languages aria-hidden className="size-4" />
        <span className="sr-only">Language</span>
        {current.toUpperCase()}
        <ChevronDown aria-hidden className="size-4" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content align="end" sideOffset={4} className={menuBox}>
          {option('en', 'English')}
          {option('ta', 'தமிழ்', ta?.ta_reviewed ? undefined : t('ta_awaiting_review'))}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>)
}

function UserMenu({ name }: { name: string }) {
  const t = useT()
  const client = useQueryClient()
  const navigate = useNavigate()
  const logout = async () => {
    await api.send('POST', '/api/logout').catch(() => undefined)
    setCsrf(null)
    handleSignedOut(client)
    navigate('/login')
  }
  return (
    <Menu.Root>
      <Menu.Trigger className="flex min-h-11 items-center gap-1 rounded-md px-2 hover:bg-accent-soft">
        {name}
        <ChevronDown aria-hidden className="size-4" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content align="end" sideOffset={4} className={menuBox}>
          <Menu.Item className={menuItem} onSelect={logout}>
            <LogOut aria-hidden className="size-4" />
            {t('log_out')}
          </Menu.Item>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>)
}

/** App frame: mock strip, header (pending count, language, user), role-filtered left rail. */
export function Shell() {
  const t = useT()
  const status = useStatus().data
  if (!status) return null
  const items = RAIL.filter((i) => i.roles.includes(status.user.role))
  return (
    <div className="flex h-dvh flex-col">
      <header className="shrink-0">
        {status.mock && <MockStrip />}
        <div className="flex h-14 items-center gap-4 border-b border-line bg-surface px-4">
          <h1 className="font-semibold text-accent">Vanam</h1>
          <span className="ml-auto text-muted">{t('left', { n: status.pending })}</span>
          <LanguageMenu current={status.user.ui_lang} />
          <UserMenu name={status.user.name} />
        </div>
      </header>
      <div className="flex min-h-0 flex-1">
        <nav className="flex w-20 shrink-0 flex-col items-center gap-1 border-r border-line bg-surface py-3">
          {items.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to}
              className={({ isActive }) => 'flex w-16 flex-col items-center gap-1 rounded-lg py-2 text-xs '
                + (isActive ? 'bg-accent-soft text-accent' : 'text-muted hover:text-ink')}>
              <Icon aria-hidden className="size-5" />
              {t(label)}
            </NavLink>))}
        </nav>
        <main className="min-w-0 flex-1 overflow-auto"><Outlet /></main>
      </div>
      <UndoToast />
    </div>)
}
