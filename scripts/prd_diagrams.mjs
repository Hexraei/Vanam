// Inline SVG diagrams for docs/PRD.pdf. Pure strings, no external fonts or images.
// Used only by scripts/build_prd.mjs; not part of the app or the release path.

const FONT = "font-family=\"Segoe UI, Arial, sans-serif\"";
const INK = '#1f2a24';
const GREEN = '#2e6b45';
const PALE = '#e8f1ea';
const GREY = '#f3f4f2';
const LINE = '#6b7a70';
const AMBER = '#b9770e';
const AMBER_PALE = '#fbf1de';

const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');

function box(x, y, w, h, title, lines = [], opt = {}) {
  const fill = opt.fill ?? PALE;
  const stroke = opt.stroke ?? GREEN;
  const dash = opt.dash ? ' stroke-dasharray="5 3"' : '';
  let out = `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="6" fill="${fill}" stroke="${stroke}" stroke-width="1.3"${dash}/>`;
  out += `<text x="${x + w / 2}" y="${y + 17}" text-anchor="middle" font-size="11.5" font-weight="700" fill="${INK}" ${FONT}>${esc(title)}</text>`;
  lines.forEach((l, i) => {
    out += `<text x="${x + w / 2}" y="${y + 32 + i * 13}" text-anchor="middle" font-size="9.5" fill="${INK}" ${FONT}>${esc(l)}</text>`;
  });
  return out;
}

function arrow(x1, y1, x2, y2, label = '', opt = {}) {
  const dash = opt.dash ? ' stroke-dasharray="4 3"' : '';
  let out = `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${LINE}" stroke-width="1.4"${dash} marker-end="url(#ah)"/>`;
  if (label) {
    const mx = (x1 + x2) / 2;
    const my = (y1 + y2) / 2;
    out += `<text x="${mx + (opt.dx ?? 4)}" y="${my + (opt.dy ?? -4)}" font-size="9" fill="${LINE}" ${FONT} text-anchor="${opt.anchor ?? 'start'}">${esc(label)}</text>`;
  }
  return out;
}

const defs = `<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="${LINE}"/></marker></defs>`;

function wrap(w, h, inner, title) {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="${esc(title)}">${defs}${inner}</svg>`;
}

function architecture() {
  let s = '';
  // machine boundary
  s += `<rect x="6" y="6" width="678" height="332" rx="10" fill="none" stroke="${LINE}" stroke-width="1.3" stroke-dasharray="7 4"/>`;
  s += `<text x="16" y="22" font-size="10" font-weight="700" fill="${LINE}" ${FONT}>ONE LAPTOP (offline after install)</text>`;
  s += box(20, 40, 150, 62, 'SD card / folder', ['read only, never modified']);
  s += box(20, 150, 150, 62, 'Browser', ['React app, loopback only', '127.0.0.1:port']);
  s += box(215, 40, 215, 172, 'vanam serve (FastAPI)', ['Host allowlist, CSP and headers', 'sessions, role checks (404)', 'JSON API: 58 routes', 'serves the built web bundle', '', 'CLI: vanam init, ingest, analyze,', 'eval, verify, backup, export ...'], { fill: GREY });
  s += box(475, 40, 195, 62, 'Project folder', ['originals/ (read-only, by hash)', 'vanam.toml, exports/, quarantine/']);
  s += box(475, 118, 195, 52, 'SQLite (WAL)', ['14 migrations, append-only triggers']);
  s += box(475, 186, 195, 62, 'Model runners (local)', ['MegaDetector MDV6-apa-rtdetr-e', 'SpeciesNet 4.0.3b (CPU or CUDA)'], { fill: AMBER_PALE, stroke: AMBER });
  s += box(215, 240, 215, 52, 'Per-user weights folder', ['sha256 checked before load'], { fill: AMBER_PALE, stroke: AMBER });
  s += box(20, 240, 150, 52, 'ffmpeg / ffprobe', ['from PATH, video only']);
  s += arrow(95, 102, 95, 150 - 1, '', { dash: true });
  s += arrow(170, 181, 215, 150, 'HTTP', { dx: -30, dy: 20 });
  s += arrow(215, 72, 170, 72, 'copy', { dx: -30, dy: -5 });
  s += arrow(430, 72, 475, 72);
  s += arrow(430, 140, 475, 144);
  s += arrow(430, 190, 475, 208);
  s += arrow(322, 240, 322, 212, 'load', { dx: 6, dy: 14 });
  s += arrow(170, 266, 215, 200, '', {});
  s += `<text x="345" y="324" text-anchor="middle" font-size="9.5" fill="${LINE}" ${FONT}>Hosted demo (separate): static build on Vercel, mock API in the browser, public photos only, nothing stored.</text>`;
  return wrap(690, 346, s, 'Component diagram');
}

function pipeline() {
  const steps = [
    ['Ingest', 'copy, hash,', 'ledger, resume'],
    ['Frames', 'one per image;', 'video sampled'],
    ['Detect', 'MegaDetector', 'boxes + scores'],
    ['Classify', 'SpeciesNet,', 'country filter'],
    ['Fuse', 'event labels,', 'protection flag'],
    ['Events', 'group by camera', 'and time gap'],
    ['Review', 'person decides,', 'undo, history'],
    ['Report', 'range report,', 'Camtrap DP'],
  ];
  let s = '';
  const w = 76, gap = 10, x0 = 8, y = 36, h = 66;
  steps.forEach((st, i) => {
    const x = x0 + i * (w + gap);
    const model = i === 2 || i === 3;
    const human = i === 6;
    const fill = model ? AMBER_PALE : human ? '#dcebf7' : PALE;
    const stroke = model ? AMBER : human ? '#2a6a9c' : GREEN;
    s += `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="6" fill="${fill}" stroke="${stroke}" stroke-width="1.3"/>`;
    s += `<text x="${x + w / 2}" y="${y + 17}" text-anchor="middle" font-size="11" font-weight="700" fill="${INK}" ${FONT}>${i + 1}. ${st[0]}</text>`;
    s += `<text x="${x + w / 2}" y="${y + 36}" text-anchor="middle" font-size="8.8" fill="${INK}" ${FONT}>${esc(st[1])}</text>`;
    s += `<text x="${x + w / 2}" y="${y + 49}" text-anchor="middle" font-size="8.8" fill="${INK}" ${FONT}>${esc(st[2])}</text>`;
    if (i < steps.length - 1) s += arrow(x + w, y + h / 2, x + w + gap, y + h / 2);
  });
  s += `<text x="8" y="22" font-size="10" fill="${LINE}" ${FONT}>Each stage stores its own rows; re-running reads stored output.</text>`;
  s += `<rect x="8" y="124" width="12" height="12" rx="2" fill="${AMBER_PALE}" stroke="${AMBER}"/><text x="26" y="134" font-size="9.5" fill="${INK}" ${FONT}>model step (real models by default; mock only if opted in)</text>`;
  s += `<rect x="330" y="124" width="12" height="12" rx="2" fill="#dcebf7" stroke="#2a6a9c"/><text x="348" y="134" font-size="9.5" fill="${INK}" ${FONT}>human step (the only step that decides)</text>`;
  s += `<text x="8" y="160" font-size="9.5" fill="${INK}" ${FONT}>Optional, off by default: burst reuse gate (D-056), fuse_v2 (D-058), empty-frame rule (D-220), local species list (D-200).</text>`;
  return wrap(700, 172, s, 'Pipeline diagram');
}

function reviewFlow() {
  let s = '';
  s += box(8, 40, 110, 56, 'Queue', ['protection events first', 'then by suggestion']);
  s += box(160, 40, 120, 56, 'Event page', ['photos, boxes, chip,', 'suggestions']);
  s += box(322, 8, 140, 44, 'Accept / Change', ['review_action row'], { fill: '#dcebf7', stroke: '#2a6a9c' });
  s += box(322, 60, 140, 44, 'Nothing there', ['review_action row'], { fill: '#dcebf7', stroke: '#2a6a9c' });
  s += box(322, 112, 140, 44, 'Set aside', ['skipped list'], { fill: '#dcebf7', stroke: '#2a6a9c' });
  s += box(512, 60, 178, 56, 'Undo (U / Ctrl+Z)', ['new row naming the', 'action it reverses'], { fill: AMBER_PALE, stroke: AMBER });
  s += arrow(118, 68, 160, 68);
  s += arrow(280, 62, 322, 32);
  s += arrow(280, 68, 322, 82);
  s += arrow(280, 74, 322, 134);
  s += arrow(462, 82, 512, 88);
  s += arrow(601, 116, 601, 150, '', {});
  s += `<text x="601" y="164" text-anchor="middle" font-size="9.5" fill="${INK}" ${FONT}>event returns to the queue</text>`;
  s += `<text x="8" y="140" font-size="9.5" fill="${INK}" ${FONT}>Restricted events answer 404 to roles without permission.</text>`;
  s += `<text x="8" y="154" font-size="9.5" fill="${INK}" ${FONT}>Nothing is edited or deleted; the newest standing row counts.</text>`;
  return wrap(700, 176, s, 'Review decision flow');
}

function evalBars() {
  // Exact recall of the fixed variant, test split: before vs after exclusions
  const groups = [
    { name: 'Camera trap, exact', n: 'n=197 / 168', a: 70.6, b: 77.4 },
    { name: 'Camera trap, exact or rolled-up', n: 'n=197 / 168', a: 77.7, b: 83.9 },
    { name: 'Field photo, exact', n: 'n=652 / 473', a: 14.3, b: 18.2 },
    { name: 'Field photo, exact or rolled-up', n: 'n=652 / 473', a: 47.2, b: 60.0 },
  ];
  const x0 = 190, W = 430;
  let s = `<text x="8" y="16" font-size="10" fill="${INK}" ${FONT}>Recall in percent, variant fixed, test split</text>`;
  s += `<rect x="440" y="6" width="10" height="10" fill="#8aa89a"/><text x="454" y="15" font-size="9.5" fill="${INK}" ${FONT}>all rows</text>`;
  s += `<rect x="520" y="6" width="10" height="10" fill="${GREEN}"/><text x="534" y="15" font-size="9.5" fill="${INK}" ${FONT}>after exclusions</text>`;
  groups.forEach((g, i) => {
    const y = 34 + i * 46;
    s += `<text x="8" y="${y + 12}" font-size="10" fill="${INK}" ${FONT}>${esc(g.name)}</text>`;
    s += `<text x="8" y="${y + 26}" font-size="8.8" fill="${LINE}" ${FONT}>${g.n}</text>`;
    s += `<rect x="${x0}" y="${y}" width="${(g.a / 100) * W}" height="14" fill="#8aa89a"/>`;
    s += `<text x="${x0 + (g.a / 100) * W + 4}" y="${y + 11}" font-size="9.5" fill="${INK}" ${FONT}>${g.a.toFixed(1)}</text>`;
    s += `<rect x="${x0}" y="${y + 16}" width="${(g.b / 100) * W}" height="14" fill="${GREEN}"/>`;
    s += `<text x="${x0 + (g.b / 100) * W + 4}" y="${y + 27}" font-size="9.5" fill="${INK}" ${FONT}>${g.b.toFixed(1)}</text>`;
  });
  s += `<line x1="${x0}" y1="28" x2="${x0}" y2="214" stroke="${LINE}"/>`;
  s += `<text x="8" y="226" font-size="9" fill="${LINE}" ${FONT}>Public proxy set. Camera-trap rows are not Indian sites; field photos are daytime iNaturalist photos. Not accuracy for any camera.</text>`;
  return wrap(700, 236, s, 'Bar chart of recall before and after exclusions');
}

function roadmap() {
  const cols = [
    ['NOW', 'built in the repository', ['Import, visits, review, grid', 'Archive, audit, reports', 'Camtrap DP, model checks', 'Roles, sessions, hosted demo'], PALE, GREEN],
    ['NEXT', 'needs owner decisions and data', ['Licence review (D-043, D-068)', 'Real SD-card and reader tests', 'Phase 0 trial and calibration', 'Session limits, audit size', 'Report period filter', 'Unbuilt screens, expert species review'], AMBER_PALE, AMBER],
    ['LATER', 'depends on Next', ['Fine-tune on ranger decisions', 'Replace GPL/AGPL chain if required', 'Second interface language', 'Installer, if the review allows'], GREY, LINE],
  ];
  let s = '';
  cols.forEach((c, i) => {
    const x = 8 + i * 232;
    s += `<rect x="${x}" y="8" width="220" height="190" rx="8" fill="${c[3]}" stroke="${c[4]}" stroke-width="1.3"/>`;
    s += `<text x="${x + 12}" y="28" font-size="13" font-weight="700" fill="${INK}" ${FONT}>${c[0]}</text>`;
    s += `<text x="${x + 12}" y="43" font-size="9.5" fill="${LINE}" ${FONT}>${esc(c[1])}</text>`;
    c[2].forEach((l, j) => {
      s += `<text x="${x + 12}" y="${66 + j * 20}" font-size="10" fill="${INK}" ${FONT}>- ${esc(l)}</text>`;
    });
    if (i < 2) s += arrow(x + 220, 100, x + 232, 100);
  });
  s += `<text x="8" y="216" font-size="9.5" fill="${LINE}" ${FONT}>Owners and dates: TBD. Declined: colour and contrast changes to the Figma design.</text>`;
  return wrap(700, 226, s, 'Roadmap phases');
}

export const DIAGRAMS = {
  architecture: architecture(),
  pipeline: pipeline(),
  'review-flow': reviewFlow(),
  'eval-bars': evalBars(),
  roadmap: roadmap(),
};
