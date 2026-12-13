// Map previews, many on one page: tools/preview-bench.html's list drawn four ways (one <canvas>, one
// SVG of <rect>s, a grid of spans, or one pre-rendered PNG per preview), with 20, 50 and 100 rows,
// in headless Chromium on a desktop window and an emulated phone (390x844 at 3x, CPU 4x slower).
// Maps are synthetic (seeded; no AWBW data). Measures, median of --reps:
//   shown_ms   navigation until every preview is drawn (PNGs decoded) and two frames have passed
//   nodes      DOM elements;  heap_mb  JS heap after a forced GC
//   scroll     the page scrolled top to bottom in 2 s: frames, dropped frames, longest gap,
//              main-thread ms per frame
//
//   PLAYWRIGHT=/path/to/node_modules/playwright node tools/preview_bench.mjs [--reps 3] [--md out.md]
import { createServer } from 'http';
import { readFileSync, existsSync, writeFileSync } from 'fs';
import { join, resolve, extname } from 'path';
import { fileURLToPath, pathToFileURL } from 'url';
import { deflateSync } from 'zlib';

const ROOT = resolve(fileURLToPath(import.meta.url), '../..');
const args = Object.fromEntries(process.argv.slice(2).reduce((a, x, i, all) => (x.startsWith('--') ? [...a, [x.slice(2), all[i + 1]?.startsWith('--') || all[i + 1] == null ? '1' : all[i + 1]]] : a), []));
const REPS = Number(args.reps ?? 3);
const { pixels } = await import(pathToFileURL(join(ROOT, 'tools/previews.js')).href);

function crc32(b) { let c = ~0; for (const x of b) { c ^= x; for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (0xedb88320 & -(c & 1)); } return ~c >>> 0; }
function png(w, h, rgba) {
  const chunk = (t, d) => { const b = Buffer.alloc(12 + d.length); b.writeUInt32BE(d.length, 0); b.write(t, 4); d.copy(b, 8); b.writeUInt32BE(crc32(b.subarray(4, 8 + d.length)), 8 + d.length); return b; };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  const raw = Buffer.alloc((w * 3 + 1) * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = (y * w + x) * 4; raw.set([rgba[i], rgba[i + 1], rgba[i + 2]], y * (w * 3 + 1) + 1 + x * 3); }
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr), chunk('IDAT', deflateSync(raw, { level: 9 })), chunk('IEND', Buffer.alloc(0))]);
}

// A synthetic map in AWBW's sizes: blobs of sea, woods and mountains, roads, and buildings.
function map(seed) {
  let s = seed >>> 0; const rnd = () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 2 ** 32);
  const sizes = [[15, 10], [20, 20], [25, 18], [30, 30], [40, 30], [50, 50], [22, 22], [18, 18]];
  const [w, h] = sizes[seed % sizes.length];
  const t = Array(w * h).fill('p');
  const blob = (c, n, r) => { for (let k = 0; k < n; k++) { const cx = rnd() * w, cy = rnd() * h, rr = 1 + rnd() * r; for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if ((x - cx) ** 2 + (y - cy) ** 2 < rr * rr) t[y * w + x] = c; } };
  blob('s', 3, w / 5); blob('f', 6, 2.5); blob('m', 5, 2);
  for (let i = 0; i < w * h; i++) if (t[i] === 's' && [i - 1, i + 1, i - w, i + w].some((j) => t[j] && t[j] !== 's' && t[j] !== 'h') && rnd() < 0.6) t[i] = 'h';
  const ry = Math.floor(h / 2); for (let x = 0; x < w; x++) if (t[ry * w + x] !== 's') t[ry * w + x] = 'r';
  const b = [], players = ['os', 'bm'];
  for (let k = 0; k < (w * h) / 25; k++) { const i = Math.floor(rnd() * w * h); if (t[i] !== 's') { t[i] = 'b'; if (rnd() < 0.2) b.push([i, players[k % 2]]); } }
  return { w, h, t: t.join(''), b, u: [] };
}
const previews = Array.from({ length: 100 }, (_, k) => { const p = map(k + 1); return { ...p, png: `data:image/png;base64,${png(p.w, p.h, pixels(p)).toString('base64')}` }; });

const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json' };
const srv = createServer((req, res) => {
  const u = new URL(req.url, 'http://x');
  if (u.pathname === '/previews.json') { res.writeHead(200, { 'content-type': 'application/json' }); return res.end(JSON.stringify({ previews: previews.slice(0, Number(u.searchParams.get('n') ?? 20)) })); }
  const f = join(ROOT, decodeURIComponent(u.pathname));
  if (!f.startsWith(ROOT) || !existsSync(f)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': TYPES[extname(f)] ?? 'application/octet-stream', 'cache-control': 'no-store' }); res.end(readFileSync(f));
});
await new Promise((ok) => srv.listen(0, '127.0.0.1', ok));
const base = `http://127.0.0.1:${srv.address().port}`;
const pw = process.env.PLAYWRIGHT ? await import(pathToFileURL(join(process.env.PLAYWRIGHT, 'index.js')).href) : await import('playwright');
const browser = await (pw.default ?? pw).chromium.launch({ headless: true, args: ['--js-flags=--expose-gc', '--disable-gpu'] });
const median = (a) => { const s = [...a].sort((x, y) => x - y); return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2; };
const r1 = (x) => Math.round(x * 10) / 10;
const DEVICES = { desktop: { viewport: { width: 1440, height: 900 } }, phone: { viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true, cpu: 4 } };
const rows = [];
try {
  for (let rep = 0; rep < REPS; rep++) for (const [dev, d] of Object.entries(DEVICES)) for (const n of [20, 50, 100]) for (const mode of ['canvas', 'svg', 'divs', 'img']) {
    const { cpu, ...opts } = d;
    const ctx = await browser.newContext(opts);
    const page = await ctx.newPage();
    const cdp = await ctx.newCDPSession(page);
    await cdp.send('Performance.enable');
    // The origin first: a throttle set before navigating to a new origin is lost with its process.
    if (cpu) { await page.goto(`${base}/tools/previews.js`); await cdp.send('Emulation.setCPUThrottlingRate', { rate: cpu }); }
    await page.goto(`${base}/tools/preview-bench.html?mode=${mode}&n=${n}`);
    await page.waitForFunction(() => window.__shown, null, { timeout: 120000 });
    const shown = await page.evaluate(() => window.__shown);
    const nodes = await page.evaluate(() => document.getElementsByTagName('*').length);
    await cdp.send('HeapProfiler.collectGarbage');
    const heap = (await cdp.send('Runtime.getHeapUsage')).usedSize / 1048576;
    const task = async () => (await cdp.send('Performance.getMetrics')).metrics.find((m) => m.name === 'TaskDuration').value * 1000;
    const t0 = await task();
    const sc = await page.evaluate(() => new Promise((ok) => {
      const H = document.documentElement.scrollHeight - innerHeight, frames = [], start = performance.now();
      const tick = (t) => { frames.push(t); const f = Math.min(1, (t - start) / 2000); scrollTo(0, H * f); if (f < 1) requestAnimationFrame(tick); else ok({ frames, H }); };
      requestAnimationFrame(tick);
    }));
    const t1 = await task();
    const gaps = sc.frames.slice(1).map((t, k) => t - sc.frames[k]);
    const row = { rep, device: dev, n, mode, shown_ms: Math.round(shown), nodes, heap_mb: r1(heap), frames: sc.frames.length, dropped: gaps.reduce((a, g) => a + Math.max(0, Math.round(g / (1000 / 60)) - 1), 0), max_gap_ms: r1(Math.max(...gaps)), task_ms_per_frame: r1((t1 - t0) / sc.frames.length) };
    rows.push(row);
    console.error(JSON.stringify(row));
    await ctx.close();
  }
} finally { await browser.close(); srv.close(); }
const summary = [];
for (const dev of Object.keys(DEVICES)) for (const n of [20, 50, 100]) for (const mode of ['canvas', 'svg', 'divs', 'img']) {
  const rs = rows.filter((r) => r.device === dev && r.n === n && r.mode === mode);
  const s = { device: dev, n, mode };
  for (const k of ['shown_ms', 'nodes', 'heap_mb', 'frames', 'dropped', 'max_gap_ms', 'task_ms_per_frame']) s[k] = r1(median(rs.map((r) => r[k])));
  summary.push(s);
}
console.table(summary);
if (args.out) writeFileSync(args.out, JSON.stringify({ rows, summary }, null, 1));
if (args.md) {
  let md = `| device | previews | mode | all shown (ms) | DOM nodes | JS heap (MB) | scroll frames | dropped | max gap (ms) | main thread per frame (ms) |\n|---|---:|---|---:|---:|---:|---:|---:|---:|---:|\n`;
  for (const s of summary) md += `| ${s.device} | ${s.n} | ${s.mode} | ${s.shown_ms} | ${s.nodes} | ${s.heap_mb} | ${s.frames} | ${s.dropped} | ${s.max_gap_ms} | ${s.task_ms_per_frame} |\n`;
  writeFileSync(args.md, md);
}
