import { useQueryClient } from '@tanstack/react-query'
import { useCatalog } from '../api/queries'
import type { Lang, Status } from '../api/types'

export type T = (key: string, vars?: Record<string, string | number>) => string

/** Translate with the signed-in user's language; English until the catalogue loads. */
export function useT(): T {
  const status = useQueryClient().getQueryData<Status>(['status'])
  const lang: Lang = status?.user.ui_lang ?? 'en'
  const { data } = useCatalog(lang)
  const fallback = useCatalog('en').data
  const messages = data?.messages ?? fallback?.messages ?? {}
  return (key, vars) => {
    let text = messages[key] ?? key
    for (const [k, v] of Object.entries(vars ?? {})) text = text.replaceAll(`{${k}}`, String(v))
    return text
  }
}
