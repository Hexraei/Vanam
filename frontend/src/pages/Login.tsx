import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertCircle, Loader2, Trees } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { ApiError, api, setCsrf } from '../api/client'
import type { Session } from '../api/types'
import { MockStrip } from '../app/MockStrip'
import { handleSignedOut } from '../app/signedOut'
import { useT } from '../i18n/useT'
import { Button } from '../ui/Button'
import { safeNext } from './safeNext'

const field = 'mt-1.5 block min-h-12 w-full rounded-lg border border-line-strong bg-surface px-3.5 text-ink shadow-card outline-none transition-colors duration-100 placeholder:text-muted/70 hover:border-muted/50 focus:border-accent focus:ring-3 focus:ring-accent/15'

export function Login() {
  const t = useT()
  const navigate = useNavigate()
  const client = useQueryClient()
  const [params] = useSearchParams()
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const login = useMutation({
    mutationFn: () => api.send<Session>('POST', '/api/login', { name, password }),
    onSuccess: (session) => {
      setCsrf(session.csrf)
      // A fresh login starts from an empty cache: nothing cached for whoever used this
      // browser before (including restricted event data) may be shown to this user.
      handleSignedOut(client)
      client.setQueryData(['session'], session)
      void client.invalidateQueries({ queryKey: ['status'] })
      navigate(safeNext(params.get('next')), { replace: true })
    },
  })
  // Public flag: the mock-output strip shows on every page, this one included.
  const mock = useQuery({
    queryKey: ['mock'],
    queryFn: () => api.get<{ mock: boolean }>('/api/mock', { quiet401: true }),
  }).data?.mock
  const submit = (e: FormEvent) => { e.preventDefault(); login.mutate() }
  return (
    <div className="flex min-h-dvh flex-col">
      {mock && <header><MockStrip /></header>}
      <main className="grid flex-1 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <section aria-hidden
          className="relative hidden overflow-hidden bg-forest p-10 text-white lg:flex lg:flex-col lg:justify-between">
          {/* Layered hills drawn in CSS: no image to download, nothing to license. */}
          <div className="pointer-events-none absolute inset-x-0 bottom-0 h-2/3">
            <div className="absolute -bottom-24 -left-20 h-80 w-[70%] rounded-[50%] bg-accent-strong/60" />
            <div className="absolute -bottom-32 left-1/4 h-96 w-[85%] rounded-[50%] bg-accent/50" />
            <div className="absolute -bottom-40 -right-24 h-96 w-[60%] rounded-[50%] bg-[#2a7d48]/40" />
          </div>
          <div className="relative flex items-center gap-3">
            <span className="grid size-10 place-items-center rounded-xl bg-white/10 ring-1 ring-white/20">
              <Trees className="size-5" />
            </span>
            <span className="text-xl font-semibold tracking-tight">Vanam</span>
          </div>
          <div className="relative max-w-md">
            <p className="text-3xl font-semibold leading-tight tracking-tight">{t('login_tagline')}</p>
          </div>
        </section>

        <div className="grid place-items-center bg-bg p-4 sm:p-8">
          <div className="w-full max-w-sm">
            <div className="mb-8 flex items-center gap-3 lg:hidden">
              <span aria-hidden className="grid size-10 place-items-center rounded-xl bg-accent text-white shadow-card">
                <Trees className="size-5" />
              </span>
              <span className="text-xl font-semibold tracking-tight text-ink">Vanam</span>
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-ink">{t('login_title')}</h1>
            <form onSubmit={submit} className="mt-6 space-y-4">
              <label className="block text-sm font-medium text-ink-soft">{t('name')}
                <input className={field} autoFocus autoComplete="username" value={name}
                  onChange={(e) => setName(e.target.value)} />
              </label>
              <label className="block text-sm font-medium text-ink-soft">{t('password')}
                <input className={field} type="password" autoComplete="current-password" value={password}
                  onChange={(e) => setPassword(e.target.value)} />
              </label>
              {login.error && (
                <div role="alert" className="flex items-start gap-2 rounded-lg border border-attn/20 bg-attn-bg px-3 py-2.5 text-sm text-attn">
                  <AlertCircle aria-hidden className="mt-0.5 size-4 shrink-0" />
                  <span>{login.error instanceof ApiError ? login.error.message : String(login.error)}</span>
                </div>)}
              <Button variant="primary" size="lg" type="submit" className="w-full" disabled={login.isPending}>
                {login.isPending && <Loader2 aria-hidden className="size-4 animate-spin" />}
                {t('log_in')}
              </Button>
            </form>
          </div>
        </div>
      </main>
    </div>)
}
