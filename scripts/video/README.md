# Launch video scripts
1. `uv run --python 3.11 python scripts/video/build_launch_project.py <new_dir>` (real demo-data photos, mock models)
2. `cd web && npm ci && npm run build`; serve: `uv run --python 3.11 vanam -p <new_dir>/project serve --port 8092`
3. `LAUNCH_DIR=<new_dir> node scripts/video/capture.mjs` (clips to D:/vanam-demo/clips) then `LAUNCH_DIR=<new_dir> node scripts/video/build.mjs` (needs ffmpeg on PATH).
