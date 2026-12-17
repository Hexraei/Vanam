import * as Menu from '@radix-ui/react-dropdown-menu'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, ChevronDown, Inbox, Languages, LogOut, Trees } from 'lucide-react'
import { NavLink, Outlet, useNavigate } from 'react-router'
import { api, setCsrf } from '../api/client'
import { useCatalog, useStatus } from '../api/queries'
import type { Lang, Role } from '../api/types'
import { useT } from '../i18n/useT'
import { UndoToast } from '../review/UndoToast'
import { MockStrip } from './MockStrip'
import { RAIL } from './rail'
import { handleSignedOut } from './signedOut'

const menuItem = 'flex min-h-11 cursor-pointer items-center gap-2.5 rounded-lg px-3 outline-none data-[highlighted]:bg-accent-soft'
const menuBox = 'z-50 min-w-60 rounded-xl border border-line bg-surface p-1.5 shadow-pop'
const trigger = 'flex min-h-11 items-center gap-1.5 rounded-lg px-2.5 text-ink-soft transition-colors duration-100 hover:bg-accent-soft hover:text-ink data-[state=open]:bg-accent-soft'
const ROLE_KEY: Record<Role, string> = {
  ranger: 'role_ranger', protection: 'role_protection', range_officer: 'role_range_officer', admin: 'role_admin',
}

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
      <Check aria-hidden className={`size-4 text-accent ${current === lang ? '' : 'invisible'}`} />
      <span lang={lang}>{name}</span>
      {note && <span className="ml-auto pl-3 text-sm text-muted">{note}</span>}
    </Menu.Item>)
  return (
    <Menu.Root>
      <Menu.Trigger className={trigger}>
        <Languages aria-hidden className="size-4" />
        <span className="sr-only">Language</span>
        <span className="text-sm font-medium">{current.toUpperCase()}</span>
        <ChevronDown aria-hidden className="size-3.5 opacity-60" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content align="end" sideOffset={6} className={menuBox}>
          {option('en', 'English')}
          {option('ta', 'தமிழ்', ta?.ta_reviewed ? undefined : t('ta_awaiting_review'))}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>)
}

function UserMenu({ name, role }: { name: string, role: Role }) {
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
      <Menu.Trigger className={trigger}>
        <span aria-hidden className="grid size-7 place-items-center rounded-full bg-accent text-sm font-semibold uppercase text-white">
          {name.slice(0, 1)}
        </span>
        <span className="max-w-32 truncate font-medium max-sm:sr-only">{name}</span>
        <ChevronDown aria-hidden className="size-3.5 opacity-60" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content align="end" sideOffset={6} className={menuBox}>
          <div className="px-3 pb-2 pt-1.5">
            <div className="font-semibold text-ink">{name}</div>
            <div className="text-sm text-muted">{t(ROLE_KEY[role])}</div>
          </div>
          <Menu.Separator className="my-1 h-px bg-line" />
          <Menu.Item className={menuItem} onSelect={logout}>
            <LogOut aria-hidden className="size-4 text-muted" />
            {t('log_out')}
          </Menu.Item>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>)
}

/** App frame: mock strip, header (pending count, language, user) and the role-filtered rail.
 * The rail sits on the left on wide screens and becomes a bottom bar on narrow ones. */
export function Shell() {
  const t = useT()
  const status = useStatus().data
  if (!status) return null
  const items = RAIL.filter((i) => i.roles.includes(status.user.role))
  return (
    <div className="flex h-dvh flex-col">
      <header className="shrink-0">
        {status.mock && <MockStrip />}
        <div className="flex h-14 items-center gap-2 border-b border-line bg-surface px-3 sm:gap-3 sm:px-4">
          <div className="flex items-center gap-2.5 pr-2">
            <span aria-hidden className="grid size-8 place-items-center rounded-lg bg-accent text-white shadow-card">
              <Trees className="size-[1.125rem]" />
            </span>
            <h1 className="text-lg font-semibold tracking-tight text-ink">Vanam</h1>
          </div>
          <div className={`ml-auto flex min-h-9 items-center gap-1.5 rounded-full px-3 text-sm font-medium ${
            status.pending > 0 ? 'bg-accent-soft text-accent-strong' : 'bg-surface-2 text-muted'}`}>
            <Inbox aria-hidden className="size-4" />
            <span>{t('left', { n: status.pending })}</span>
          </div>
          <div aria-hidden className="mx-1 hidden h-6 w-px bg-line sm:block" />
          <LanguageMenu current={status.user.ui_lang} />
          <UserMenu name={status.user.name} role={status.user.role} />
        </div>
      </header>
      <div className="flex min-h-0 flex-1 flex-col-reverse md:flex-row">
        <nav className="flex shrink-0 justify-around gap-1 border-t border-line bg-surface px-2 py-1.5 md:w-22 md:flex-col md:justify-start md:border-r md:border-t-0 md:px-0 md:py-3">
          {items.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to}
              className={({ isActive }) => 'group relative flex min-h-11 flex-1 flex-col items-center justify-center gap-1 rounded-lg px-1 py-1.5 text-xs font-medium transition-colors duration-100 md:mx-2 md:flex-none md:py-2.5 '
                + (isActive ? 'text-accent-strong' : 'text-muted hover:bg-accent-tint hover:text-ink')}>
              {({ isActive }) => (
                <>
                  {isActive && <span aria-hidden className="absolute inset-x-6 top-0 h-0.5 rounded-full bg-accent md:inset-x-auto md:inset-y-2 md:-left-2 md:h-auto md:w-1 md:rounded-r-full md:rounded-l-none" />}
                  <span className={`grid h-8 w-12 place-items-center rounded-full ${isActive ? 'bg-accent-soft' : ''}`}>
                    <Icon aria-hidden className="size-5" />
                  </span>
                  {t(label)}
                </>)}
            </NavLink>))}
        </nav>
        <main className="scroll-quiet min-h-0 min-w-0 flex-1 overflow-auto">
          <Outlet />
        </main>
      </div>
      <UndoToast />
    </div>)
}
