# Launch video scripts
They use the one project, `D:\vanam-project` (real models, cached sample results for demo cards A-C, card D left
for the live import beat). Create it as in the README quick start, with `vanam sample-data load`.
1. `cd web && npm ci && npm run build`; serve: `uv run --python 3.11 vanam -p D:\vanam-project serve --port 8098`
2. `node scripts/video/capture.mjs` (clips to D:/vanam-demo/clips) then `node scripts/video/build.mjs` (needs ffmpeg on PATH).
   Set `LAUNCH_DIR` to use another project folder (it must hold LOGINS.txt).
