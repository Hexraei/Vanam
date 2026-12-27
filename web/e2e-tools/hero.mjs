import { chromium } from '@playwright/test'
import fs from 'node:fs'
const R = process.env.REPO_DIR ?? process.cwd().replace(/\\/g, '/').replace(/\/web$/, '')
const ph = (d, f) => `file:///${R}/demo-data/${d}/DCIM/100MEDIA/${f}`
const A='CARD_A_CAM-01_Waterhole', B='CARD_B_CAM-02_NightTrail', D='CARD_D_CAM-01_Waterhole_card2_fieldphotos'
const imgs=[ph(A,'IMG_0001.JPG'),ph(D,'IMG_0001.JPG'),ph(B,'IMG_0002.JPG'),ph(D,'IMG_0005.JPG')]
const shot = 'data:image/png;base64,'+fs.readFileSync(`${R}/docs/images/05-review-event.png`).toString('base64')
const logo = 'data:image/svg+xml;base64,'+fs.readFileSync(`${R}/web/src/assets/logo.svg`).toString('base64')
const html=`<body style="margin:0;width:1600px;height:640px;background:radial-gradient(circle at 70% 40%,#0d3a22,#04140c 75%);font-family:'Segoe UI',Arial;color:#f4f1e8;position:relative;overflow:hidden">
<div style="position:absolute;left:70px;top:90px;width:620px"><img src="${logo}" style="width:84px"><div style="font-size:96px;font-weight:800;letter-spacing:3px;line-height:1.1">Vanam</div>
<div style="font-size:34px;font-weight:600;margin-top:14px;line-height:1.25">Offline review desk for forest camera-trap photos</div>
<div style="font-size:24px;margin-top:22px;color:#2fbf71;font-weight:700">Plug in the card. Review what matters first. Originals never change.</div></div>
<div style="position:absolute;left:720px;top:60px;width:830px;height:520px">
<img src="${shot}" style="position:absolute;right:0;top:40px;width:620px;border-radius:14px;box-shadow:0 14px 50px #000a;border:2px solid #fff3">
${imgs.map((s,i)=>`<img src="${s}" style="position:absolute;left:${[0,40,0,60][i]}px;top:${[0,150,300,430][i]-(i==3?20:0)}px;width:230px;height:150px;object-fit:cover;border-radius:12px;box-shadow:0 10px 30px #000a;border:2px solid #fff4">`).join('')}
</div></body>`
const b=await chromium.launch(); const p=await b.newPage({viewport:{width:1600,height:640}})
fs.writeFileSync(`${process.env.TEMP ?? "."}/hero.html`,html); await p.goto(`file:///${(process.env.TEMP ?? ".").replace(/\\/g, "/")}/hero.html`); await p.waitForTimeout(1200)
await p.screenshot({path:process.env.OUT ?? `${R}/hero-raw.png`}); await b.close()
