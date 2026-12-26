import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import { apiProxy } from './vite.proxy.ts'

// The built bundle is served by `vanam serve` from src/vanam/web/static, which is also packed into the wheel.
// emptyOutDir is false because the folder is outside this one: the `prebuild` script
// (scripts/clean-static.mjs) removes stale files.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: '../src/vanam/web/static',
    emptyOutDir: false,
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
})
