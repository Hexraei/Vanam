import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import { apiProxy } from './vite.proxy.ts'
import { demoFrames } from './vite.demo.ts'

// The built bundle is served by `vanam serve` from src/vanam/web/static, which is also packed into the wheel.
// emptyOutDir is false because the folder is outside this one: the `prebuild` script
// (scripts/clean-static.mjs) removes stale files.
// `vite build --mode demo` makes the hosted demo: a static site in dist/ with an in-browser mock API (src/demo).
export default defineConfig(({ mode }) => ({
  plugins: [react(), ...(mode === 'demo' ? [demoFrames()] : [])],
  // Only the demo has a public folder (its synthetic placeholder pictures).
  publicDir: mode === 'demo' ? 'public-demo' : false,
  build: {
    outDir: mode === 'demo' ? 'dist' : '../src/vanam/web/static',
    emptyOutDir: mode === 'demo',
    // CSP is default-src 'self': no data: URIs, so never inline assets (fonts) into CSS.
    assetsInlineLimit: 0,
  },
  server: {
    host: '127.0.0.1', // not 'localhost', which can mean ::1
    proxy: { '/api': apiProxy() },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
  },
}))
