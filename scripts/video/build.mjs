// Edits the captured clips + real demo-data photos into the launch video with ffmpeg. Usage: node build.mjs
// Output: D:/vanam-demo/vanam-launch.mp4 and vanam-launch-vertical.mp4. Captions are PNGs rendered by Chromium.
import fs from 'node:fs'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { chromium, CLIPS } from './common.mjs'
const REPO = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/(\w:)/, '$1')), '../..')
const DEMO = path.join(REPO, 'demo-data')
const OUT = process.env.OUT_DIR ?? 'D:/vanam-demo'
const WORK = `${OUT}/build`
fs.mkdirSync(WORK, { recursive: true })
const ff = (args) => execFileSync('ffmpeg', ['-v', 'error', '-y', ...args], { stdio: 'inherit' })
const BG = '#04140c', FG = '#f4f1e8', ACC = '#2fbf71'

// ---- real photos (all from demo-data/) ----
const lsJ = (d) => fs.readdirSync(`${DEMO}/${d}/DCIM/100MEDIA`).filter((f) => /\.jpe?g$/i.test(f)).sort().map((f) => `${DEMO}/${d}/DCIM/100MEDIA/${f}`)
const A = lsJ('CARD_A_CAM-01_Waterhole'), B = lsJ('CARD_B_CAM-02_NightTrail'), C = lsJ('CARD_C_CAM-03_RoadCrossing'), D = lsJ('CARD_D_CAM-01_Waterhole_card2_fieldphotos')
const hook = [A[0], D[0], B[1], A[1], D[4], B[5], A[4], D[1], B[7], D[8], A[2], D[2]]
const rr = []; for (let i = 0; i < 12; i++) for (const s of [A, D, B, C]) if (s[i]) rr.push(s[i])
const flick = rr.slice(0, 31)
fs.writeFileSync(`${WORK}/photos-used.txt`, [...new Set([...hook, ...flick, ...D])].map((p) => path.relative(REPO, p).replaceAll('\\', '/')).join('\n'))

// ---- shots ----
const SEG = []
const common = ['-r', '30', '-c:v', 'libx264', '-crf', '15', '-preset', 'fast', '-pix_fmt', 'yuv420p', '-an']
function shot(name, { src, ss, to, dur, z0 = 1, z1 = 1, fx = 0.5, fy = 0.5, still = false }) {
  const out = `${WORK}/${name}.mp4`
  const N = Math.round(dur * 30)
  const k = still ? 1 : dur / (to - ss)
  const pre = still ? ['-loop', '1', '-i', src] : ['-ss', String(ss), '-t', String(to - ss), '-i', src]
  const vf = `fps=30,${still ? '' : `setpts=${k}*(PTS-STARTPTS),`}scale=3840:2160:flags=bicubic,tpad=stop_mode=clone:stop_duration=3,` +
    `zoompan=z='${z0}+(${z1}-${z0})*on/${N}':x='max(0,min(iw-iw/zoom,iw*${fx}-iw/zoom/2))':y='max(0,min(ih-ih/zoom,ih*${fy}-ih/zoom/2))':d=1:s=1920x1080:fps=30`
  ff([...pre, '-vf', vf, '-t', String(dur), ...common, out])
  SEG.push(out)
}
const clip = (n) => `${CLIPS}/${n}.webm`
// 1 HOOK 0-3: flash-grid of real photos
{
  const out = `${WORK}/hook.mp4`
  const ins = hook.flatMap((p) => ['-loop', '1', '-framerate', '30', '-t', '3', '-i', p])
  let g = `color=c=${BG}:s=1920x1080:r=30:d=3[b0];`
  const order = [0, 5, 2, 7, 10, 1, 8, 3, 11, 6, 4, 9]
  let last = 'b0'
  hook.forEach((_, i) => {
    const pos = order.indexOf(i), x = (pos % 4) * 480, y = Math.floor(pos / 4) * 360
    g += `[${i}:v]scale=480:360:force_original_aspect_ratio=increase,crop=480:360,setsar=1[t${i}];[${last}][t${i}]overlay=${x}:${y}:enable='gte(t,${(pos * 0.11).toFixed(2)})'[b${i + 1}];`
    last = `b${i + 1}`
  })
  ff([...ins, '-filter_complex', g + `[${last}]fps=30,format=yuv420p[v]`, '-map', '[v]', '-t', '3', ...common, out]); SEG.push(out)
}
// 2 PROBLEM 3-8: photos flickering by (concat of stills, 5 s)
{
  fs.mkdirSync(`${WORK}/fl`, { recursive: true })
  flick.forEach((p, i) => ff(['-i', p, '-vf', `scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=${BG},setsar=1,format=yuvj420p`, '-frames:v', '1', '-q:v', '2', `${WORK}/fl/${String(i).padStart(3, '0')}.jpg`]))
  const out = `${WORK}/flick.mp4`
  ff(['-framerate', '6.25', '-i', `${WORK}/fl/%03d.jpg`, '-vf', 'fps=30,tpad=stop_mode=clone:stop_duration=1', '-t', '5', ...common, out]); SEG.push(out)
}
// 3 IMPORT 8-14
shot('imp1', { src: clip('import'), ss: 0.6, to: 2.4, dur: 3, z0: 1.0, z1: 1.12, fx: 0.3, fy: 0.45 })
shot('imp2', { src: clip('import'), ss: 2.4, to: 5.4, dur: 3, z0: 1.12, z1: 1.2, fx: 0.3, fy: 0.3 })
// 4 REVIEW 14-26
shot('rev1', { src: clip('review'), ss: 0.5, to: 2.5, dur: 2, z0: 1.0, z1: 1.25, fx: 0.5, fy: 0.45 })
shot('rev2', { src: clip('review'), ss: 2.5, to: 4.5, dur: 2, z0: 1.1, z1: 1.25, fx: 0.5, fy: 0.4 })
shot('rev3', { src: clip('review'), ss: 5.8, to: 8.2, dur: 3, z0: 1.0, z1: 1.3, fx: 0.55, fy: 0.55 })
shot('rev4', { src: clip('review'), ss: 8.2, to: 10.0, dur: 2.5, z0: 1.1, z1: 1.25, fx: 0.5, fy: 0.65 })
shot('rev5', { src: clip('review'), ss: 10.0, to: 11.9, dur: 2.5, z0: 1.05, z1: 1.25, fx: 0.5, fy: 0.5 })
// 5 BURSTS 26-32
shot('bur1', { src: clip('burst'), ss: 0.5, to: 2.6, dur: 3, z0: 1.0, z1: 1.4, fx: 0.45, fy: 0.38 })
shot('bur2', { src: clip('burst'), ss: 2.6, to: 5.0, dur: 3, z0: 1.2, z1: 1.35, fx: 0.4, fy: 0.5 })
// 6 ROLES 32-38
shot('rol1', { src: clip('ranger'), ss: 0.4, to: 3.2, dur: 3, z0: 1.0, z1: 1.3, fx: 0.45, fy: 0.3 })
shot('rol2', { src: clip('review'), ss: 0.5, to: 2.5, dur: 3, z0: 1.6, z1: 1.8, fx: 0.42, fy: 0.3 })
// 7 ARCHIVE + REPORTS 38-44
shot('arc1', { src: clip('archive'), ss: 0.3, to: 2.5, dur: 3.2, z0: 1.0, z1: 1.2, fx: 0.35, fy: 0.4 })
shot('arc2', { src: clip('archive'), ss: 3.2, to: 5.2, dur: 2.8 })
// 8 MODEL CHECKS 44-49
shot('mod1', { src: clip('model'), ss: 0.4, to: 2.4, dur: 2.5, z0: 1.0, z1: 1.2, fx: 0.35, fy: 0.3 })
shot('mod2', { src: clip('model'), ss: 1.9, to: 3.9, dur: 2.5, z0: 1.0, z1: 1.1, fx: 0.4, fy: 0.5 })
// 9-10 trust cards + CTA backdrops (dark card; text comes from caption overlays)
const darkPng = `${WORK}/dark.png`
const b = await chromium.launch()
const pg = await b.newPage({ viewport: { width: 1920, height: 1080 } })
await pg.setContent(`<body style="margin:0;background:radial-gradient(circle at 50% 40%,#0b2d1b,${BG} 70%)"></body>`)
await pg.screenshot({ path: darkPng })
shot('trust', { src: darkPng, still: true, dur: 6, z0: 1.0, z1: 1.06 })
shot('cta', { src: darkPng, still: true, dur: 3, z0: 1.0, z1: 1.03 })
const list = `${WORK}/segs.txt`
fs.writeFileSync(list, SEG.map((s) => `file '${s}'`).join('\n'))
ff(['-f', 'concat', '-safe', '0', '-i', list, '-c', 'copy', `${WORK}/base.mp4`])

// ---- overlays ----
const logo = 'data:image/svg+xml;base64,' + fs.readFileSync(path.join(REPO, 'web/src/assets/logo.svg')).toString('base64')
const T = 58
const caps = [
  ['Thousands of photos.<br>One ranger.', 0.15, 3.0, 'c'],
  ['Every card means hours of scrolling.', 3.1, 8.0, 'l'],
  ['Plug in the card.', 8.1, 9.7, 'l'], ['Vanam checks every file.', 9.7, 11.7, 'l'], ['Originals never change.', 11.7, 14.0, 'l'],
  ['Review what matters first.', 14.1, 18.0, 'l'], ['Decide in one key.', 18.0, 23.0, 'l'], ['U undoes. Always.', 23.0, 26.0, 'l'],
  ['Bursts become one event.', 26.1, 32.0, 'l'],
  ['Rangers never see people photos.', 32.1, 35.0, 'l'], ['Officers can.', 35.0, 38.0, 'l'],
  ['Archive with an audit trail.', 38.1, 41.2, 'l'], ['Reports for the range officer.', 41.2, 44.0, 'r'],
  ['Check models before you trust them.', 44.1, 49.0, 'l'],
  ['Fully offline.', 49.0, 50.5, 'c'], ['Loopback only.', 50.5, 52.0, 'c'], ['Nothing auto-deleted.', 52.0, 53.5, 'c'], ['Every decision<br>append-only.', 53.5, 55.0, 'c'],
  ['CTA', 55.0, 58.0, 'x'],
]
const css = `*{box-sizing:border-box}body{margin:0;width:100vw;height:100vh;font-family:'Segoe UI',Arial,sans-serif;color:${FG};position:relative}
.p{position:absolute;left:50%;transform:translateX(-50%);background:rgba(3,24,13,.9);border:2px solid rgba(244,241,232,.16);border-radius:22px;padding:18px 44px;font-weight:800;text-align:center;white-space:nowrap;box-shadow:0 8px 40px #0008}
.c{position:absolute;left:0;right:0;top:50%;transform:translateY(-50%);text-align:center;font-weight:800;line-height:1.1}
.chip{position:absolute;left:24px;bottom:22px;background:rgba(3,24,13,.85);color:${FG};font-weight:600;font-size:22px;padding:7px 16px;border-radius:999px;border:1px solid rgba(244,241,232,.25)}`
async function render(vertical, outDir) {
  fs.mkdirSync(outDir, { recursive: true })
  const W = vertical ? 1080 : 1920, H = vertical ? 1920 : 1080
  const p = await b.newPage({ viewport: { width: W, height: H } })
  const html = (inner) => `<style>${css}</style>${inner}`
  const out = []
  for (const [i, [t, , , mode]] of caps.entries()) {
    const fs1 = vertical ? 64 : 78
    let inner
    if (mode === 'c') inner = `<div class="c" style="font-size:${vertical ? 104 : 128}px;text-shadow:0 4px 30px #000c">${t}</div>`
    else if (mode === 'x') inner = `<div class="c" style="font-size:${vertical ? 40 : 46}px"><img src="${logo}" style="width:${vertical ? 120 : 140}px;display:block;margin:0 auto 10px"><div style="font-size:${vertical ? 150 : 170}px;letter-spacing:4px">Vanam</div><div style="font-weight:600;font-size:${vertical ? 38 : 46}px;margin-top:18px">Offline camera-trap review for forest rangers</div><div style="margin-top:36px;color:${ACC};font-size:${vertical ? 52 : 64}px">github.com/Hexraei/vanam</div><div style="font-weight:600;font-size:${vertical ? 28 : 30}px;margin-top:30px;opacity:.85">Live demo: vanam-demo.vercel.app</div><div style="font-weight:500;font-size:${vertical ? 24 : 26}px;margin-top:10px;opacity:.7">Photos: see demo-data/ATTRIBUTION.md</div></div>`
    else if (mode === 'r') inner = vertical ? `<div class="p" style="font-size:${fs1}px;top:${1250}px">${t}</div>` : `<div class="p" style="font-size:60px;top:262px;left:360px;transform:none;width:1040px">${t}</div>`
    else inner = `<div class="p" style="font-size:${fs1}px;${vertical ? 'top:1250px;white-space:normal;width:960px' : 'bottom:84px'}">${t}</div>`
    await p.setContent(html(inner))
    await p.screenshot({ path: `${outDir}/cap${i}.png`, omitBackground: true })
    out.push(`${outDir}/cap${i}.png`)
  }
  if (!vertical) {
    const h = path.join(WORK, 'strip.html')
    fs.writeFileSync(h, `<style>body{margin:0;background:transparent;font-family:'Segoe UI',Arial}.g{display:grid;grid-template-columns:repeat(3,124px);gap:7px;padding:12px;background:rgba(3,24,13,.92);border-radius:16px;border:2px solid rgba(244,241,232,.18);width:max-content;position:absolute;left:1496px;top:300px}img{width:124px;height:93px;object-fit:cover;border-radius:6px;display:block}</style><div class="g">${D.map((f) => `<img src="file:///${f.replaceAll('\\', '/')}">`).join('')}</div>`)
    await p.goto('file:///' + h.replaceAll('\\', '/')); await p.waitForTimeout(500)
    await p.screenshot({ path: `${outDir}/strip.png`, omitBackground: true })
  }
  await p.setContent(html(`<div class="chip" style="${vertical ? 'left:50%;transform:translateX(-50%);bottom:auto;top:300px;font-size:26px' : ''}">Demo data - public-licence photos</div>`))
  await p.screenshot({ path: `${outDir}/chip.png`, omitBackground: true })
  await p.setContent(`<body style="margin:0;background:${ACC};width:${W}px;height:8px"></body>`)
  await p.setViewportSize({ width: W, height: 8 }); await p.screenshot({ path: `${outDir}/bar.png` })
  await p.close()
  return out
}
function compose(vertical, outFile) {
  const dir = `${WORK}/${vertical ? 'v' : 'h'}`
  return render(vertical, dir).then((capFiles) => {
    const W = vertical ? 1080 : 1920, H = vertical ? 1920 : 1080
    const ins = ['-i', `${WORK}/base.mp4`]
    capFiles.forEach((f) => ins.push('-loop', '1', '-framerate', '30', '-t', String(T), '-i', f))
    if (!vertical) ins.push('-loop', '1', '-framerate', '30', '-t', String(T), '-i', `${dir}/strip.png`)
    ins.push('-loop', '1', '-framerate', '30', '-t', String(T), '-i', `${dir}/chip.png`, '-loop', '1', '-framerate', '30', '-t', String(T), '-i', `${dir}/bar.png`)
    const n = capFiles.length
    let g = vertical
      ? `color=c=${BG}:s=1080x1920:r=30:d=${T}[bg];[0:v]scale=1080:608[vv];[bg][vv]overlay=0:520:shortest=1[b0];`
      : `[0:v]null[b0];`
    let last = 'b0'
    caps.forEach(([, t0, t1], i) => {
      g += `[${i + 1}:v]format=rgba,fade=t=in:st=${t0}:d=0.18:alpha=1,fade=t=out:st=${t1 - 0.1}:d=0.1:alpha=1[k${i}];` +
        `[${last}][k${i}]overlay=x=0:y='26*max(0,1-(t-${t0})/0.22)':enable='between(t,${t0},${t1})':eof_action=pass[o${i}];`
      last = `o${i}`
    })
    let ci = n + 1
    if (!vertical) { g += `[${n + 1}:v]format=rgba,fade=t=in:st=8.4:d=0.3:alpha=1[st];[${last}][st]overlay=0:0:enable='between(t,8.2,14)':eof_action=pass[os];`; last = 'os'; ci = n + 2 }
    g += `[${last}][${ci}:v]overlay=0:0:enable='lt(t,55)':eof_action=pass[oc];[oc][${ci + 1}:v]overlay=x='-${W}+${W}*t/${T}':y=${H - 8}:eof_action=pass,format=yuv420p[v]`
    ff([...ins, '-filter_complex', g, '-map', '[v]', '-t', String(T), '-r', '30', '-c:v', 'libx264', '-crf', '17', '-preset', 'medium', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', outFile])
  })
}
await compose(false, `${OUT}/vanam-launch.mp4`)
if (!process.env.NO_VERTICAL) await compose(true, `${OUT}/vanam-launch-vertical.mp4`)
await b.close()
console.log('done')
