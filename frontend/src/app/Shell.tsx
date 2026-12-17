import * as Menu from '@radix-ui/react-dropdown-menu'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, ChevronDown, Languages, LogOut } from 'lucide-react'
import { NavLink, Outlet, useNavigate } from 'react-router'
import { api, setCsrf } from '../api/client'
import { useCatalog, useStatus } from '../api/queries'
import type { Lang, Role } from '../api/types'
import { useT } from '../i18n/useT'
import { UndoToast } from '../review/UndoToast'
import { Mark } from '../ui/Mark'
import { MockStrip } from './MockStrip'
import { RAIL } from './rail'
import { handleSignedOut } from './signedOut'

const menuItem = 'flex min-h-11 cursor-pointer items-center gap-2.5 rounded-xl px-3 outline-none data-[highlighted]:bg-surface-2'
const menuBox = 'z-50 min-w-64 rounded-2xl border border-line bg-surface p-1.5 shadow-[0_20px_44px_-16px_rgb(28_27_23/0.35)]'
const trigger = 'flex min-h-11 items-center gap-1.5 rounded-full px-3 text-white/80 transition-colors duration-100 hover:bg-white/10 hover:text-white data-[state=open]:bg-white/10 data-[state=open]:text-white'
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
        <span className="font-mono text-xs font-medium">{current.toUpperCase()}</span>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content align="end" sideOffset={8} className={menuBox}>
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
      <Menu.Trigger className={`${trigger} pl-1.5`}>
        <span aria-hidden className="grid size-8 place-items-center rounded-full bg-sun font-display text-sm font-semibold uppercase text-ink">
          {name.slice(0, 1)}
        </span>
        <span className="max-w-32 truncate text-sm font-medium max-md:sr-only">{name}</span>
        <ChevronDown aria-hidden className="size-3.5 opacity-60" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content align="end" sideOffset={8} className={menuBox}>
          <div className="px-3 pb-2.5 pt-2">
            <div className="font-display text-lg font-semibold text-ink">{name}</div>
            <div className="font-mono text-xs uppercase tracking-wide text-muted">{t(ROLE_KEY[role])}</div>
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

/** App frame: mock strip, then one dark bar with the wordmark, the role-filtered sections as
 * tabs, the pending count, language and user. On a phone the tabs drop to their own row. */
export function Shell() {
  const t = useT()
  const status = useStatus().data
  if (!status) return null
  const items = RAIL.filter((i) => i.roles.includes(status.user.role))
  const nav = (
    <nav className="order-last flex w-full gap-1 rounded-full bg-white/6 p-1 md:order-none md:w-auto">
      {items.map(({ to, label, icon: Icon }) => (
        <NavLink key={to} to={to}
          className={({ isActive }) => 'flex min-h-10 items-center justify-center gap-2 rounded-full px-4 text-sm font-semibold transition-colors duration-100 max-md:flex-1 '
            + (isActive ? 'bg-bg text-ink' : 'text-white/75 hover:bg-white/10 hover:text-white')}>
          <Icon aria-hidden className="size-4" />
          {t(label)}
        </NavLink>))}
    </nav>)
  return (
    <div className="flex h-dvh flex-col">
      <header className="shrink-0 bg-stage text-white">
        {status.mock && <MockStrip />}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2 sm:px-5">
          <span className="flex items-center gap-2 pr-2">
            <Mark className="size-7 text-sun" />
            <h1 className="font-display text-2xl font-semibold italic tracking-tight">Vanam</h1>
          </span>
          {nav}
          <div className="ml-auto flex items-center gap-1">
            <span className={`inline-flex min-h-8 items-center gap-2 whitespace-nowrap rounded-full px-3 font-mono text-xs font-medium ${
              status.pending > 0 ? 'bg-sun text-ink' : 'bg-white/8 text-white/70'}`}>
              <span aria-hidden className={`size-1.5 rounded-full ${status.pending > 0 ? 'bg-ink' : 'bg-white/50'}`} />
              <span>{t('left', { n: status.pending })}</span>
            </span>
            <LanguageMenu current={status.user.ui_lang} />
            <UserMenu name={status.user.name} role={status.user.role} />
          </div>
        </div>
      </header>
      <main className="scroll-quiet min-h-0 min-w-0 flex-1 overflow-auto">
        <Outlet />
      </main>
      <UndoToast />
    </div>)
}
