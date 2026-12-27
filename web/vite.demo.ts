import type { Plugin } from 'vite'

/**
 * Demo only: pictures are <img src="/api/frames/N[/thumb]">. A static host cannot answer those,
 * so they are served from the licensed photos in public-demo/frames (vercel.json does the same).
 */
export function demoFrames(): Plugin {
  const rewrite = (url: string | undefined) => url?.replace(/^\/api\/frames\/(\d+)\/thumb(?:\?.*)?$/, '/frames/$1-t.jpg')
    .replace(/^\/api\/frames\/(\d+)(?:\?.*)?$/, '/frames/$1.jpg')
  return {
    name: 'vanam-demo-frames',
    configureServer(server) {
      server.middlewares.use((req, _res, next) => { req.url = rewrite(req.url); next() })
    },
    configurePreviewServer(server) {
      server.middlewares.use((req, _res, next) => { req.url = rewrite(req.url); next() })
    },
  }
}
