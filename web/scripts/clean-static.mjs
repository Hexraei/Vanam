// Empties src/vanam/web/static except .gitkeep so stale hashed assets never ship.
import { mkdirSync, readdirSync, rmSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
export const DEFAULT_TARGET = resolve(here, '..', '..', 'src', 'vanam', 'web', 'static')

export function cleanStatic(target = DEFAULT_TARGET) {
  mkdirSync(target, { recursive: true })
  for (const name of readdirSync(target)) {
    if (name === '.gitkeep') continue
    rmSync(join(target, name), { recursive: true, force: true })
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  cleanStatic()
}
