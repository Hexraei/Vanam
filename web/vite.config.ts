import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import { apiProxy } from './vite.proxy.ts'

// The built bundle is served by `vanam serve` from src/vanam/app/static.
// emptyOutDir is false on purpose: the folder holds a tracked .gitkeep. The `prebuild`
// script (scripts/clean-static.mjs) removes stale files and keeps .gitkeep.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: '../src/vanam/app/static',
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
