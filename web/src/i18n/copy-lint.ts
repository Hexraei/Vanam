const BANNED = /\b(accuracy|accurate|saves|savings|population|census|faster|safe|protected|backed up|animals?|beats|outperforms|best model)\b/i
const MIN_REASON = 10

/** Returns a list of problems; empty means the copy is clean. */
export function checkCopy(
  copy: Record<string, string>,
  allow: Record<string, string>,
): string[] {
  const problems: string[] = []
  for (const [key, value] of Object.entries(copy)) {
    if (BANNED.test(value) && !(key in allow)) {
      problems.push(`${key}: banned word in "${value}"`)
    }
  }
  for (const [key, reason] of Object.entries(allow)) {
    if (!(key in copy)) problems.push(`${key}: allow-list key does not exist in en.json`)
    else if (reason.trim().length <= MIN_REASON) {
      problems.push(`${key}: allow-list reason must be longer than ${MIN_REASON} characters`)
    }
  }
  return problems
}
