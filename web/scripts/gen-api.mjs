// Regenerates src/api/schema.d.ts: exports the OpenAPI schema from the FastAPI app
// (throwaway project, deterministic JSON) and runs openapi-typescript on it.
import { spawnSync } from 'node:child_process'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const web = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const repo = resolve(web, '..')

function run() {
  const dir = mkdtempSync(join(tmpdir(), 'vanam gen '))
  try {
    const exp = spawnSync('uv', ['run', '--python', '3.11', 'python', 'scripts/export_openapi.py'],
      { cwd: repo, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 })
    if (exp.error) {
      console.error(`gen:api could not start 'uv' (${exp.error.message}). Install uv and retry.`)
      return 1
    }
    if (exp.status !== 0) {
      process.stderr.write(exp.stderr ?? '')
      return exp.status ?? 1
    }
    const spec = join(dir, 'openapi.json')
    writeFileSync(spec, exp.stdout, 'utf8')
    const bin = join(web, 'node_modules', 'openapi-typescript', 'bin', 'cli.js')
    const gen = spawnSync(process.execPath, [bin, spec, '-o', join(web, 'src', 'api', 'schema.d.ts')],
      { cwd: web, stdio: 'inherit' })
    if (gen.error) {
      console.error(`gen:api could not run openapi-typescript (${gen.error.message}).`)
      return 1
    }
    return gen.status ?? 1
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

process.exitCode = run()
