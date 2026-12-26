// @vitest-environment node
import { createServer, request, type IncomingHttpHeaders, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { afterEach, describe, expect, it } from 'vitest'
import { createServer as createVite, type ViteDevServer } from 'vite'
import { BACKEND, apiProxy } from '../vite.proxy'

const open: Array<Server | ViteDevServer> = []
afterEach(async () => {
  for (const s of open.splice(0)) {
    await new Promise<void>((done) => {
      if ('middlewares' in s) void s.close().then(() => done())
      else s.close(() => done())
    })
  }
})

/** A real Vite dev server in front of a stand-in backend; resolves to what the backend saw. */
async function through(headers: (dev: string) => Record<string, string>): Promise<IncomingHttpHeaders> {
  let seen: IncomingHttpHeaders = {}
  const backend = createServer((req, res) => { seen = req.headers; res.end('{}') })
  await new Promise<void>((ok) => { backend.listen(0, '127.0.0.1', ok) })
  open.push(backend)
  const target = `http://127.0.0.1:${(backend.address() as AddressInfo).port}`
  const vite = await createVite({
    configFile: false, logLevel: 'silent', appType: 'custom', optimizeDeps: { noDiscovery: true },
    server: { host: '127.0.0.1', port: 0, ws: false, proxy: { '/api': apiProxy(target) } },
  })
  await vite.listen()
  open.push(vite)
  const { port } = vite.httpServer!.address() as AddressInfo
  await new Promise<void>((ok, fail) => {
    const req = request({ host: '127.0.0.1', port, path: '/api/auth/login', method: 'POST',
      headers: headers(`http://127.0.0.1:${port}`) }, (res) => { res.resume(); res.on('end', ok) })
    req.on('error', fail)
    req.end()
  })
  return { ...seen, target }
}

describe('dev proxy', () => {
  it('targets the default port of vanam serve', () => {
    expect(BACKEND).toBe('http://127.0.0.1:8765')
  })

  it('presents its own pages to the backend as same-origin', async () => {
    const seen = await through((dev) => ({ Origin: dev, 'X-Vanam-Token': 'tok' }))
    expect(seen.origin).toBe(seen.target)
    expect(`http://${seen.host}`).toBe(seen.target)
    expect(seen['x-vanam-token']).toBe('tok')
  })

  it('passes a foreign origin on unchanged, so the backend still refuses it', async () => {
    expect((await through(() => ({ Origin: 'http://evil.example' }))).origin).toBe('http://evil.example')
    expect((await through(() => ({ Origin: 'null' }))).origin).toBe('null')
    expect((await through(() => ({}))).origin).toBeUndefined()
  })
})
