import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { ApiError, api, setCsrf } from '../api/client'
import type { Session } from '../api/types'
import { MockStrip } from '../app/MockStrip'
import { handleSignedOut } from '../app/signedOut'
import { useT } from '../i18n/useT'
import { Button } from '../ui/Button'
import { safeNext } from './safeNext'

const field = 'mt-1 block min-h-11 w-full rounded-lg border border-line bg-surface px-3 focus:border-accent'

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
    <main className="grid flex-1 place-items-center p-4">
      <form onSubmit={submit}
        className="w-full max-w-sm space-y-4 rounded-xl border border-line bg-surface p-6 shadow-sm">
        <h1 className="text-xl font-semibold text-accent">Vanam</h1>
        <label className="block">{t('name')}
          <input className={field} autoFocus autoComplete="username" value={name}
            onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="block">{t('password')}
          <input className={field} type="password" autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} />
        </label>
        {login.error && (
          <div role="alert" className="rounded-md bg-attn-bg px-3 py-2 text-attn">
            {login.error instanceof ApiError ? login.error.message : String(login.error)}
          </div>)}
        <Button variant="primary" type="submit" className="w-full" disabled={login.isPending}>
          {t('log_in')}
        </Button>
      </form>
    </main>
    </div>)
}
