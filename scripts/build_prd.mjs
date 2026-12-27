// Build docs/PRD.pdf from docs/PRD.md. Offline; no CDN, no web fonts (system fonts only).
// Documentation tool only: it is not part of the app, the CI release path or `uv build`.
//
// Usage (from the repo root):
//   node scripts/build_prd.mjs
// Needs Playwright (playwright or playwright-core) and a Chromium. Looked up in web/node_modules,
// then in NODE_PATH. Set PRD_CHROMIUM to a chrome executable to use a specific browser.
// Table-of-contents page numbers come from a second pass that reads the first PDF with
// `uv run --with pypdf python scripts/prd_pages.py`; without it the contents list has no numbers.

import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { DIAGRAMS } from './prd_diagrams.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..');
const SRC = path.join(root, 'docs', 'PRD.md');
const OUT = path.join(root, 'docs', 'PRD.pdf');
const TMP = path.join(os.tmpdir(), 'vanam-prd');
fs.mkdirSync(TMP, { recursive: true });

function loadPlaywright() {
  const bases = [path.join(root, 'web', 'package.json'), path.join(root, 'package.json')];
  for (const name of ['playwright', 'playwright-core']) {
    for (const b of bases) {
      try { return createRequire(b)(name); } catch { /* try next */ }
    }
    try { return createRequire(import.meta.url)(name); } catch { /* try next */ }
    for (const p of (process.env.NODE_PATH ?? '').split(path.delimiter).filter(Boolean)) {
      try { return createRequire(path.join(p, 'x.js'))(name); } catch { /* try next */ }
    }
  }
  throw new Error('Playwright not found: run `npm ci` in web/ or set NODE_PATH');
}

// ---------------------------------------------------------------- markdown (small subset)
const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
function inline(s) {
  const codes = [];
  s = s.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  s = esc(s);
  s = s.replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, '<a href="$2">$1</a>');
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/(^|[\s(])\*([^*\s][^*]*?)\*(?=[\s).,;:]|$)/g, '$1<em>$2</em>');
  s = s.replace(/\[(S\d+)\]/g, '<span class="ref">[$1]</span>');
  s = s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${esc(codes[Number(i)])}</code>`);
  return s;
}
const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

function splitRow(line) {
  let t = line.trim();
  if (t.startsWith('|')) t = t.slice(1);
  if (t.endsWith('|')) t = t.slice(0, -1);
  const cells = []; let cur = ''; let tick = false;
  for (const ch of t) {
    if (ch === '`') tick = !tick;
    if (ch === '|' && !tick) { cells.push(cur.trim()); cur = ''; } else cur += ch;
  }
  cells.push(cur.trim());
  return cells;
}

function render(md) {
  const lines = md.split(/\r?\n/);
  const html = []; const heads = [];
  let i = 0; let title = ''; const meta = [];
  while (i < lines.length) {
    const line = lines[i];
    let m;
    if (!line.trim()) { i++; continue; }
    if ((m = /^# (.*)$/.exec(line))) { title = m[1]; i++; continue; }
    if ((m = /^> (.*)$/.exec(line)) && i < 12 && !heads.length) { meta.push(m[1]); i++; continue; }
    if ((m = /^(##|###) (.*)$/.exec(line))) {
      const level = m[1].length; const text = m[2]; const id = slug(text);
      heads.push({ level, text, id });
      html.push(`<h${level} id="${id}">${inline(text)}</h${level}>`); i++; continue;
    }
    if ((m = /^\{\{diagram:([a-z-]+)\}\}$/.exec(line.trim()))) {
      if (!DIAGRAMS[m[1]]) throw new Error(`unknown diagram ${m[1]}`);
      html.push(`<div class="diagram">${DIAGRAMS[m[1]]}</div>`); i++; continue;
    }
    if (/^\|/.test(line) && i + 1 < lines.length && /^\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const head = splitRow(line); i += 2; const rows = [];
      while (i < lines.length && /^\|/.test(lines[i])) { rows.push(splitRow(lines[i])); i++; }
      const n = head.length;
      const hasEmpty = rows.some((r) => r.slice(1).every((c) => !c));
      const nw = head.map((h) => ['ID', 'No.', 'Pri', 'Ref', '#'].includes(h) ? ' class="nw"' : '');
      let t = `<table class="c${n}"><thead><tr>${head.map((h, k) => `<th${nw[k]}>${inline(h)}</th>`).join('')}</tr></thead><tbody>`;
      for (const r of rows) {
        if (hasEmpty && r.slice(1).every((c) => !c) ) t += `<tr><td colspan="${n}">${inline(r[0])}</td></tr>`;
        else if (r.slice(1).every((c) => !c) && r[0].startsWith('**')) t += `<tr><td colspan="${n}">${inline(r[0])}</td></tr>`;
        else t += `<tr>${head.map((_, k) => `<td${nw[k]}>${inline(r[k] ?? '')}</td>`).join('')}</tr>`;
      }
      html.push(t + '</tbody></table>'); continue;
    }
    if (/^(- |\d+\. )/.test(line)) {
      const ordered = /^\d+\. /.test(line); const items = [];
      while (i < lines.length && /^(- |\d+\. )/.test(lines[i])) { items.push(lines[i].replace(/^(- |\d+\. )/, '')); i++; }
      html.push(`<${ordered ? 'ol' : 'ul'}>${items.map((x) => `<li>${inline(x)}</li>`).join('')}</${ordered ? 'ol' : 'ul'}>`); continue;
    }
    // paragraph (until blank or block start)
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,3} |\||- |\d+\. |\{\{)/.test(lines[i])) { para.push(lines[i]); i++; }
    if (!para.length) { i++; continue; }
    const text = para.join(' ');
    html.push(/^Figure \d+\./.test(text) ? `<p class="caption">${inline(text)}</p>` : /^\*\*[^*]+\*\*$/.test(text) ? `<p class="lead">${inline(text)}</p>` : `<p>${inline(text)}</p>`);
  }
  return { html: html.join('\n'), heads, title, meta };
}

// ---------------------------------------------------------------- page
const CSS = `
@page { size: A4; margin: 18mm 17mm 20mm 17mm; }
* { box-sizing: border-box; }
html { font-family: "Segoe UI", Calibri, Arial, sans-serif; color: #1f2a24; font-size: 10pt; line-height: 1.45; }
body { margin: 0; }
h2 { font-size: 16pt; color: #1f4d32; border-bottom: 2px solid #2e6b45; padding-bottom: 3px; margin: 22pt 0 8pt; break-after: avoid; }
h2.top { break-before: page; margin-top: 0; }
h3 { font-size: 12pt; color: #1f4d32; margin: 14pt 0 5pt; break-after: avoid; }
p { margin: 0 0 6pt; orphans: 3; widows: 3; }
ul, ol { margin: 0 0 7pt; padding-left: 18pt; }
li { margin-bottom: 2pt; }
code { font-family: Consolas, "Courier New", monospace; font-size: 8.6pt; background: #eef1ee; padding: 0 2px; border-radius: 2px; overflow-wrap: anywhere; }
a { color: #1f5f8a; text-decoration: none; overflow-wrap: anywhere; }
.ref { color: #1f5f8a; font-size: 8pt; vertical-align: super; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0 10pt; font-size: 8.4pt; table-layout: auto; }
th { background: #2e6b45; color: #fff; text-align: left; padding: 3pt 4pt; font-weight: 600; }
td.nw, th.nw { white-space: nowrap; }
.lead { break-after: avoid; margin-top: 8pt; }
td { border-bottom: 0.5pt solid #c4cdc6; padding: 3pt 4pt; vertical-align: top; overflow-wrap: break-word; }
tr { break-inside: avoid; }
thead { display: table-header-group; }
tbody tr:nth-child(even) td { background: #f6f8f6; }
.diagram { margin: 6pt 0 2pt; break-inside: avoid; }
.caption { font-size: 8.6pt; color: #4a5a4f; margin-bottom: 10pt; }
.cover { height: 250mm; display: flex; flex-direction: column; justify-content: center; border-left: 8px solid #2e6b45; padding-left: 14mm; }
.cover .kicker { font-size: 11pt; letter-spacing: 2px; color: #2e6b45; text-transform: uppercase; }
.cover h1 { font-size: 30pt; line-height: 1.15; margin: 8pt 0 10pt; color: #1f2a24; }
.cover .sub { font-size: 13pt; color: #3b4a40; margin-bottom: 22pt; }
.cover .meta { font-size: 10pt; color: #3b4a40; border-top: 1px solid #c4cdc6; padding-top: 8pt; }
.cover .meta div { margin-bottom: 3pt; }
.cover .warn { margin-top: 20pt; background: #fbf1de; border: 1px solid #b9770e; border-radius: 4px; padding: 7pt 9pt; font-size: 9.5pt; }
.toc { break-before: page; }
.toc h2 { margin-top: 0; }
.toc .l2 { font-weight: 700; margin-top: 4pt; }
.toc .l3 { padding-left: 14pt; font-size: 9.2pt; }
.toc .row { display: flex; align-items: baseline; gap: 4px; line-height: 1.35; }
.toc .row a { color: #1f2a24; }
.toc .dots { flex: 1; border-bottom: 1px dotted #8a978e; transform: translateY(-3px); min-width: 8px; }
.toc .pg { min-width: 18px; text-align: right; font-variant-numeric: tabular-nums; }
.eot { font-size: 1px; color: #fff; }
`;

function buildHtml({ html, heads, title, meta }, pages) {
  const toc = heads.map((h, k) => {
    const pg = pages ? (pages[k] ?? '') : '000';
    return `<div class="row l${h.level}"><a href="#${h.id}">${inline(h.text)}</a><span class="dots"></span><span class="pg">${pg}</span></div>`;
  }).join('\n');
  const kv = meta.map((m) => {
    const [k, ...v] = m.split(': ');
    return v.length ? `<div><strong>${esc(k)}:</strong> ${inline(v.join(': '))}</div>` : `<div>${inline(m)}</div>`;
  });
  const sub = meta.find((m) => m.startsWith('Subtitle: '))?.slice(10) ?? '';
  const metaHtml = meta.filter((m) => !m.startsWith('Subtitle: ') && !m.startsWith('Status of the product')).map((m) => {
    const [k, ...v] = m.split(': ');
    return `<div><strong>${esc(k)}:</strong> ${inline(v.join(': '))}</div>`;
  }).join('');
  const status = meta.find((m) => m.startsWith('Status of the product: '))?.slice(23) ?? '';
  void kv;
  // every ## section starts a new page
  const body = html.replace(/<h2 id="(how-|1-|5-|6-|7-|8-|15-)/g, '<h2 class="top" id="$1').replace(/<h2 id=/g, '<h2 id=');
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>${esc(title)}</title><style>${CSS}</style></head><body>
<section class="cover"><div class="kicker">Product requirements</div><h1>${esc(title)}</h1><div class="sub">${esc(sub)}</div>
<div class="meta">${metaHtml}</div><div class="warn"><strong>Status:</strong> ${esc(status)} This document makes no claim about recognition quality, speed, time saved or adoption.</div></section>
<section class="toc"><h2 style="border:0">Contents</h2>${toc}<div class="eot">end-of-toc</div></section>
${body}
</body></html>`;
}

async function main() {
  const parsed = render(fs.readFileSync(SRC, 'utf8'));
  const { chromium } = loadPlaywright();
  const launch = { headless: true };
  if (process.env.PRD_CHROMIUM) launch.executablePath = process.env.PRD_CHROMIUM;
  const browser = await chromium.launch(launch);
  const footer = `<div style="width:100%;font:8px Segoe UI,Arial,sans-serif;color:#5a6a5f;padding:0 17mm;display:flex;justify-content:space-between"><span>Vanam PRD, 2026-12-27, draft for owner review</span><span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>`;
  const pdfOpts = { format: 'A4', printBackground: true, displayHeaderFooter: true, headerTemplate: '<div></div>', footerTemplate: footer, margin: { top: '18mm', bottom: '20mm', left: '17mm', right: '17mm' }, outline: true, tagged: true };
  async function pass(pages, out) {
    const page = await browser.newPage();
    const file = path.join(TMP, 'prd.html');
    fs.writeFileSync(file, buildHtml(parsed, pages));
    await page.goto(pathToFileURL(file).href);
    await page.emulateMedia({ media: 'print' });
    await page.pdf({ ...pdfOpts, path: out });
    await page.close();
  }
  const first = path.join(TMP, 'pass1.pdf');
  await pass(null, first);
  let pages = null;
  try {
    const headsFile = path.join(TMP, 'heads.json');
    fs.writeFileSync(headsFile, JSON.stringify(parsed.heads.map((h) => h.text)));
    const out = execFileSync('uv', ['run', '--python', '3.11', '--with', 'pypdf', 'python', '-I', path.join(here, 'prd_pages.py'), first, headsFile], { cwd: root, encoding: 'utf8' });
    pages = JSON.parse(out.trim().split(/\r?\n/).pop());
    const missing = pages.filter((p) => p === null).length;
    if (missing) console.warn(`warning: ${missing} headings not found in the PDF text`);
  } catch (e) {
    console.warn('warning: contents page numbers not available:', String(e.message).split('\n')[0]);
  }
  await pass(pages, OUT);
  await browser.close();
  console.log(`wrote ${path.relative(root, OUT)} (${(fs.statSync(OUT).size / 1024).toFixed(0)} KiB)`);
}

main().catch((e) => { console.error(e); process.exit(1); });
