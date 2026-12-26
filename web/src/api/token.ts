// The second half of a session. The cookie is HttpOnly, but cookies ignore ports, so another
// program on this computer could be sent it; this token never leaves this origin's
// sessionStorage (which is separate per port and per tab) except in the X-Vanam-Token header of a write.
// The login answer is the only place the server hands it out, so a tab without one must sign in.
const KEY = 'vanam.token'

let memory: string | null = null // used only when the browser blocks storage

export function getToken(): string | null {
  try {
    return window.sessionStorage.getItem(KEY) ?? memory
  } catch {
    return memory
  }
}

export function setToken(token: string): void {
  try {
    window.sessionStorage.setItem(KEY, token)
    memory = null
  } catch {
    memory = token
  }
}

export function clearToken(): void {
  memory = null
  try {
    window.sessionStorage.removeItem(KEY)
  } catch { /* blocked: nothing was stored */ }
}
