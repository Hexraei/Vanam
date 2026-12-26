import type { ProxyOptions } from 'vite'

/** Where `vanam serve` listens by default. */
export const BACKEND = 'http://127.0.0.1:8765'

/**
 * Dev-server proxy for /api. The backend accepts only its own Host and Origin. `changeOrigin`
 * rewrites Host; Origin is rewritten here, and only when it is the dev server's own, so a request
 * from any other site still reaches the backend with its real origin and is refused.
 */
export function apiProxy(target: string = BACKEND): ProxyOptions {
  return {
    target,
    changeOrigin: true,
    configure: (proxy) => {
      proxy.on('proxyReq', (proxyReq, req) => {
        if (req.headers.origin === `http://${req.headers.host}`) proxyReq.setHeader('Origin', target)
      })
    },
  }
}
