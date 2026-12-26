import { t, type CopyKey } from '../i18n'

const MARK = '\u0000'

/**
 * A sentence with a file name from the card in it. The name is untrusted: it is rendered as text
 * only (React escapes it) inside <bdi>, so a right-to-left or control character cannot reorder
 * the words around it; CSS wraps long names.
 */
export function FileSentence({ k, file, vars }: {
  k: CopyKey; file: string; vars?: Record<string, string | number>
}) {
  const [before, after = ''] = t(k, { ...vars, file: MARK }).split(MARK)
  return <>{before}<bdi>{file}</bdi>{after}</>
}
