import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertCircle, ArrowRight, Loader2 } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { ApiError, api, setCsrf } from '../api/client'
import type { Session } from '../api/types'
import { MockStrip } from '../app/MockStrip'
import { handleSignedOut } from '../app/signedOut'
import { useT } from '../i18n/useT'
import { Button } from '../ui/Button'
import { Mark } from '../ui/Mark'
import { safeNext } from './safeNext'

const field = 'block min-h-13 w-full rounded-xl border border-line-strong bg-surface-2 px-4 text-base font-normal text-ink outline-none transition-colors duration-100 hover:border-ink/40 focus:border-accent focus:bg-surface focus:ring-4 focus:ring-accent/15'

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
    <div className="flex min-h-dvh flex-col bg-stage text-white">
      {mock && <header><MockStrip /></header>}
      <main className="relative flex flex-1 flex-col items-center justify-center overflow-hidden px-4 py-10">
        {/* Contour lines drawn in CSS, like a survey map: no image to download. */}
        <div aria-hidden className="pointer-events-none absolute inset-0 opacity-[0.14]">
          {[44, 60, 76, 92, 108, 124].map((r) => (
            <div key={r} className="absolute left-1/2 top-[38%] -translate-x-1/2 -translate-y-1/2 rounded-[46%] border border-sun"
                 style={{ width: `${r}rem`, height: `${r * 0.62}rem` }} />))}
        </div>
        <div className="relative flex w-full max-w-md flex-col items-center gap-8">
          <div aria-hidden className="flex flex-col items-center gap-3 text-center">
            <Mark className="size-12 text-sun" />
            <span className="font-display text-6xl font-semibold italic tracking-tight">Vanam</span>
            <span className="max-w-xs text-stage-muted">{t('login_tagline')}</span>
          </div>
          <div className="w-full rounded-3xl bg-surface p-6 text-ink shadow-[0_30px_60px_-20px_rgb(0_0_0/0.6)] sm:p-8">
            <h1 className="font-display text-3xl font-semibold tracking-tight">{t('login_title')}</h1>
            <form onSubmit={submit} className="mt-6 flex flex-col gap-4">
              <label className="flex flex-col gap-1.5 text-sm font-semibold text-ink-soft">{t('name')}
                <input className={field} autoFocus autoComplete="username" value={name}
                  onChange={(e) => setName(e.target.value)} />
              </label>
              <label className="flex flex-col gap-1.5 text-sm font-semibold text-ink-soft">{t('password')}
                <input className={field} type="password" autoComplete="current-password" value={password}
                  onChange={(e) => setPassword(e.target.value)} />
              </label>
              {login.error && (
                <div role="alert" className="flex items-start gap-2 rounded-xl bg-attn-bg px-3.5 py-3 text-sm text-attn ring-1 ring-inset ring-attn/25">
                  <AlertCircle aria-hidden className="mt-0.5 size-4 shrink-0" />
                  <span>{login.error instanceof ApiError ? login.error.message : String(login.error)}</span>
                </div>)}
              <Button variant="primary" size="lg" type="submit" className="mt-2 w-full" disabled={login.isPending}>
                {login.isPending ? <Loader2 aria-hidden className="size-4 animate-spin" /> : null}
                {t('log_in')}
                {!login.isPending && <ArrowRight aria-hidden className="size-4" />}
              </Button>
            </form>
          </div>
        </div>
      </main>
    </div>)
}
