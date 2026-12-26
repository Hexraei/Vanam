import en from './en.json'

export type CopyKey = keyof typeof en

/** Look up UI copy. Optional `{name}` placeholders are filled from `vars`. */
export function t(key: CopyKey, vars?: Record<string, string | number>): string {
  const text: string = en[key]
  if (!vars) return text
  return text.replace(/\{(\w+)\}/g, (m, name: string) =>
    name in vars ? String(vars[name]) : m)
}

/** Keys that exist in both forms: `<base>_one` and `<base>_other`. */
export type PluralKey = {
  [K in CopyKey]: K extends `${infer B}_one` ? (`${B}_other` extends CopyKey ? B : never) : never
}[CopyKey]

/** Copy whose wording depends on a count. Pass the formatted count as `n` in `vars`. */
export function tCount(base: PluralKey, count: number, vars: Record<string, string | number>): string {
  return t(`${base}_${count === 1 ? 'one' : 'other'}` as CopyKey, vars)
}
