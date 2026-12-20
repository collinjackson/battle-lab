import { portrait } from './co-portrait.js';
// AWBW replay statistics (/stats, unlisted): charts drawn as SVG from stats.json, which holds
// aggregates only (counts and rates, no players, no per-game rows). The same page renders each
// chart alone at 1600x900 for the dataset card (?card=<chart>), screenshotted by tools/stats_png.mjs.
const NS = 'http://www.w3.org/2000/svg';
const q = new URLSearchParams(location.search);
const CARD = q.get('card');
const nf = new Intl.NumberFormat('en-US');
const fmt = n => nf.format(n);
const pct = (x, d = 0) => (x * 100).toFixed(d) + '%';
const compact = n => n >= 1e6 ? (n / 1e6).toFixed(n % 1e6 ? 1 : 0) + 'M' : n >= 1e4 ? Math.round(n / 1e3) + 'K' : fmt(n);
const mapUrl = id => `https://awbw.amarriner.com/prevmaps.php?maps_id=${encodeURIComponent(id)}`;
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const monthName = m => `${MONTHS[+m.slice(5, 7) - 1]} ${m.slice(0, 4)}`;
const range = d => d && d[0] ? `${monthName(d[0].slice(0, 7))} to ${monthName(d[1].slice(0, 7))}` : '';

function css(name) { return getComputedStyle(document.querySelector('.viz')).getPropertyValue(name).trim(); }
function s(tag, attrs = {}, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}
function text(parent, x, y, str, attrs = {}) { const t = s('text', { x, y, ...attrs }, parent); t.textContent = str; return t; }
function h(tag, cls, parent, str) { const e = document.createElement(tag); if (cls) e.className = cls; if (str != null) e.textContent = str; if (parent) parent.appendChild(e); return e; }
// Tiny CO portraits beside CO names, on the page only (never in the PNG cards, so no AWBW art
// goes into exports). Linked from AWBW at view time by co-portrait.js; fetched once the chart
// scrolls into view; dropped if AWBW has none. The name stays as text beside it.
const FACE = CARD ? 0 : 18;
const faceQueue = new WeakMap();
const faceIO = 'IntersectionObserver' in window ? new IntersectionObserver(es => es.forEach(e => {
  if (!e.isIntersecting) return;
  faceIO.unobserve(e.target);
  for (const [img, co] of faceQueue.get(e.target) || []) portrait(co).then(src => src ? img.setAttribute('href', src) : img.remove());
}), { rootMargin: '200px' }) : null;
function face(g, x, cy, co, z = FACE) {
  if (!FACE) return;
  const img = s('image', { x: x + (FACE - z) / 2, y: cy - z / 2, width: z, height: z, 'aria-hidden': 'true', style: 'image-rendering: pixelated' }, g);
  const svg = g.ownerSVGElement || g;
  if (!faceIO) return portrait(co).then(src => src ? img.setAttribute('href', src) : img.remove());
  if (!faceQueue.has(svg)) { faceQueue.set(svg, []); requestAnimationFrame(() => faceIO.observe(svg)); }
  faceQueue.get(svg).push([img, co]);
}
function niceMax(v, ticks = 4, steps = [1, 2, 2.5, 5, 10]) {
  const step0 = v / ticks, mag = 10 ** Math.floor(Math.log10(step0));
  const step = steps.map(m => m * mag).find(st => st >= step0);
  return { max: step * Math.ceil(v / step), step };
}
// A bar with a 4px rounded data end and a square baseline end. dir: 'up' (column) or 'right' (bar).
function bar(g, x, y, w, hgt, fill, dir = 'up', r = 4) {
  r = Math.max(0, Math.min(r, dir === 'up' ? Math.min(w / 2, hgt) : Math.min(hgt / 2, w)));
  const d = dir === 'up'
    ? `M${x},${y + hgt}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + hgt}Z`
    : `M${x},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + hgt - r}Q${x + w},${y + hgt} ${x + w - r},${y + hgt}H${x}Z`;
  return s('path', { d, fill }, g);
}

// One tooltip for the page. Values lead, labels follow; built with textContent only.
const tip = h('div', 'tip');
tip.setAttribute('role', 'tooltip');
function showTip(ev, title, rows) {
  tip.replaceChildren();
  h('div', 'tt', tip, title);
  for (const [color, value, label] of rows) {
    const r = h('div', 'tr', tip);
    if (color) { const k = h('span', 'key', r); k.style.background = color; }
    h('b', null, r, value);
    if (label) h('span', 'tl', r, label);
  }
  tip.style.display = 'block';
  const b = tip.getBoundingClientRect();
  let x = ev.clientX + 14, y = ev.clientY + 14;
  if (x + b.width > innerWidth - 8) x = ev.clientX - b.width - 14;
  if (y + b.height > innerHeight - 8) y = ev.clientY - b.height - 14;
  tip.style.left = x + scrollX + 'px'; tip.style.top = y + scrollY + 'px';
}
function hideTip() { tip.style.display = 'none'; }
// Mouse: follows the pointer. Touch: a tap shows the tip (a tap elsewhere hides it). Keyboard: focus.
addEventListener('click', hideTip);
function hover(el, fn) {
  el.setAttribute('tabindex', '0');
  el.addEventListener('pointermove', ev => { if (ev.pointerType !== 'touch') fn(ev); });
  el.addEventListener('pointerleave', ev => { if (ev.pointerType !== 'touch') hideTip(); });
  el.addEventListener('click', ev => { ev.stopPropagation(); fn(ev); });
  el.addEventListener('focus', () => { const b = el.getBoundingClientRect(); fn({ clientX: b.right, clientY: b.top }); });
  el.addEventListener('blur', hideTip);
}

// Axes and grid, recessive: hairline solid gridlines, labels in secondary ink.
function axisFmt(max) { return max >= 1e4 ? (v => v >= 1e6 ? +(v / 1e6).toFixed(1) + 'M' : v >= 1e3 ? +(v / 1e3).toFixed(1) + 'K' : fmt(v)) : fmt; }
function yGrid(g, x0, x1, y, max, step, fs, f = axisFmt(max)) {
  for (let v = 0; v <= max + 1e-9; v += step) {
    const yy = y(v);
    s('line', { x1: x0, x2: x1, y1: yy, y2: yy, stroke: v === 0 ? css('--axis') : css('--grid'), 'stroke-width': 1, 'shape-rendering': 'crispEdges' }, g);
    text(g, x0 - 8, yy + fs * .35, f(v), { 'text-anchor': 'end', 'font-size': fs, fill: css('--ink-2'), class: 'num' });
  }
}
function legend(parent, items, kind = 'rect') {
  const l = h('div', 'legend', parent);
  for (const [color, label] of items) {
    const it = h('span', 'li', l);
    const k = h('span', kind === 'line' ? 'lk line' : 'lk', it);
    k.style.background = color;
    h('span', null, it, label);
  }
  return l;
}
function table(parent, head, rows) {
  if (CARD) return;
  const d = h('details', 'tbl', parent);
  h('summary', null, d, 'Table');
  const t = h('table', null, d), tr = h('tr', null, h('thead', null, t));
  head.forEach(c => h('th', null, tr, c));
  const tb = h('tbody', null, t);
  for (const r of rows) {
    const row = h('tr', null, tb);
    r.forEach(c => {
      if (c && typeof c === 'object') { const a = h('a', null, h('td', null, row), c.text); a.href = c.href; a.target = '_blank'; a.rel = 'noopener'; }
      else h('td', null, row, c);
    });
  }
}

// --- charts --------------------------------------------------------------------------------
// Each returns { title, sub, draw(box, W, H, fs) }. Titles state the takeaway, from the data.
const C = {};

C.monthly = S => {
  // The archive's first month and the current month are partial: left out.
  const all = S.monthly.rows.filter(r => r.month >= S.coverage.archive.dates[0].slice(0, 7));
  const rows = all.slice(1, S.generated.slice(0, 7) === all[all.length - 1].month ? -1 : undefined), full = rows;
  const last12 = full.slice(-12), avg = last12.reduce((a, r) => a + r.archive, 0) / last12.length;
  const mir = S.coverage.mirrored.games / S.coverage.archive.games;
  return {
    links: [['mooo archive', 'https://awbw.mooo.com']],
    title: `About ${fmt(Math.round(avg / 1000) * 1000)} AWBW games finish each month; ${pct(mir)} are mirrored so far`,
    sub: `Games per month by the date they ended, full months only. The mooo archive: ${fmt(S.coverage.archive.games)} games, ${range(S.coverage.archive.dates)}. Mirrored replays so far: ${fmt(S.coverage.mirrored.games)}.`,
    draw(box, W, H, fs) {
      const series = [['archive', css('--s1'), 'All archived games'], ['mirrored', css('--s2'), 'Mirrored replays']];
      legend(box, series.map(([, c, l]) => [c, l]), 'line');
      const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img', 'aria-label': this?.title }, box);
      const m = { l: fs * 4, r: fs * 9, t: fs, b: fs * 2.4 }, pw = W - m.l - m.r, ph = H - m.t - m.b;
      const { max, step } = niceMax(Math.max(...rows.map(r => r.archive)));
      const x = i => m.l + (i / (rows.length - 1)) * pw, y = v => m.t + ph - (v / max) * ph;
      const g = s('g', {}, svg);
      yGrid(g, m.l, m.l + pw, y, max, step, fs);
      const yr = (x(12) - x(0)) < fs * 3.2 ? m => `’${m.slice(2, 4)}` : m => m.slice(0, 4);   // narrow: two-digit years
      rows.forEach((r, i) => { if (r.month.endsWith('-01')) text(g, x(i), H - fs * .8, yr(r.month), { 'text-anchor': 'middle', 'font-size': fs, fill: css('--ink-2') }); });
      for (const [k, c, l] of series) {
        const pts = rows.map((r, i) => `${x(i)},${y(r[k])}`).join(' ');
        if (k === 'archive') s('polygon', { points: `${x(0)},${y(0)} ${pts} ${x(rows.length - 1)},${y(0)}`, fill: c, 'fill-opacity': .1 }, g);
        s('polyline', { points: pts, fill: 'none', stroke: c, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, g);
        const lr = full[full.length - 1], li = rows.indexOf(lr);
        s('circle', { cx: x(li), cy: y(lr[k]), r: 4, fill: c, stroke: css('--surface'), 'stroke-width': 2 }, g);
        text(g, x(li) + 10, y(lr[k]) + fs * .35, `${l.split(' ')[0] === 'All' ? 'Archive' : 'Mirrored'} ${compact(lr[k])}`, { 'font-size': fs, fill: css('--ink') });
      }
      crosshair(svg, g, rows, x, m, ph, (r) => [monthName(r.month), series.map(([k, c, l]) => [c, fmt(r[k]), l])]);
    },
    table: [['Month', 'Archived', 'Mirrored'], rows.map(r => [r.month, fmt(r.archive), fmt(r.mirrored)])],
  };
};

function crosshair(svg, g, rows, x, m, ph, content) {
  const line = s('line', { y1: m.t, y2: m.t + ph, stroke: css('--axis'), 'stroke-width': 1, visibility: 'hidden' }, g);
  const hit = s('rect', { x: m.l, y: m.t, width: x(rows.length - 1) - m.l, height: ph, fill: 'transparent' }, svg);
  const show = ev => {
    const p = svg.createSVGPoint(); p.x = ev.clientX; p.y = ev.clientY;
    const lx = p.matrixTransform(svg.getScreenCTM().inverse()).x;
    let best = 0;
    rows.forEach((_, i) => { if (Math.abs(x(i) - lx) < Math.abs(x(best) - lx)) best = i; });
    line.setAttribute('x1', x(best)); line.setAttribute('x2', x(best)); line.setAttribute('visibility', 'visible');
    const [t, r] = content(rows[best]);
    showTip(ev, t, r);
  };
  // Mouse: follows the pointer; touch: a tap picks the nearest point (a tap elsewhere hides the tip).
  hit.addEventListener('pointermove', ev => { if (ev.pointerType !== 'touch') show(ev); });
  hit.addEventListener('click', ev => { ev.stopPropagation(); show(ev); });
  hit.addEventListener('pointerleave', ev => { if (ev.pointerType !== 'touch') { line.setAttribute('visibility', 'hidden'); hideTip(); } });
}

C.cos = S => {
  const D = S.cos, rows = D.rows;
  const shown = rows.filter(r => r.wr_shown);
  const best = shown.reduce((a, r) => r.wr > a.wr ? r : a, shown[0]);
  return {
    title: `${rows[0].co} is the most picked CO in 1v1; ${best.co} wins most often (${pct(best.wr, 1)})`,
    sub: `Every CO. Left: share of CO picks in ${fmt(D.pick_games)} archived 2-player games, ${range(D.pick_dates)}. Right: win rate with 95% intervals in ${fmt(D.wr_games)} decided mirrored 1v1 games, mirror matches left out. Mostly high-funds league games (${pct(D.wr_high_funds)}), and tiers pair COs of similar strength, so read these as within-tier records. No dot under ${D.min_games} games.`,
    draw(box, W, H, fs) {
      const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img' }, box);
      const lab = fs * 6.5 + (FACE && FACE + 4), gap = fs * 7, m = { t: fs * 1.8, b: fs * 2.2 };
      const pw = (W - lab - gap - fs * 3) / 2, ph = H - m.t - m.b, band = ph / rows.length;
      const bh = Math.min(24, band * .62);
      const g = s('g', {}, svg);
      const x1 = lab, maxS = niceMax(Math.max(...rows.map(r => r.share)), 4, [1, 2, 5, 10]);
      const xs = v => x1 + v / maxS.max * pw;
      const wr = rows.filter(r => r.wr_shown), wlo = Math.floor(Math.min(...wr.map(r => r.lo)) * 20) / 20, whi = Math.ceil(Math.max(...wr.map(r => r.hi)) * 20) / 20;
      const x2 = lab + pw + gap, xw = v => x2 + (Math.min(whi, Math.max(wlo, v)) - wlo) / (whi - wlo) * pw;
      text(g, x1, fs * 1.0, 'Pick share', { 'font-size': fs, 'font-weight': 600, fill: css('--ink') });
      text(g, x2, fs * 1.0, 'Win rate (95% interval)', { 'font-size': fs, 'font-weight': 600, fill: css('--ink') });
      for (let v = 0; v <= maxS.max + 1e-9; v += maxS.step) {
        s('line', { x1: xs(v), x2: xs(v), y1: m.t, y2: m.t + ph, stroke: v ? css('--grid') : css('--axis'), 'shape-rendering': 'crispEdges' }, g);
        text(g, xs(v), H - fs * .6, pct(v), { 'text-anchor': 'middle', 'font-size': fs, fill: css('--ink-2'), class: 'num' });
      }
      for (let v = wlo; v <= whi + 1e-9; v = Math.round((v + .05) * 100) / 100) {
        s('line', { x1: xw(v), x2: xw(v), y1: m.t, y2: m.t + ph, stroke: Math.abs(v - .5) < 1e-9 ? css('--axis') : css('--grid'), 'shape-rendering': 'crispEdges' }, g);
        text(g, xw(v), H - fs * .6, pct(v), { 'text-anchor': 'middle', 'font-size': fs, fill: css('--ink-2'), class: 'num' });
      }
      rows.forEach((r, i) => {
        const cy = m.t + band * i + band / 2;
        text(g, lab - fs * .6 - (FACE && FACE + 4), cy + fs * .35, r.co, { 'text-anchor': 'end', 'font-size': fs, fill: css('--ink') });
        face(g, lab - fs * .6 - FACE, cy, r.co);
        const b = bar(g, x1, cy - bh / 2, xs(r.share) - x1, bh, css('--s1'), 'right');
        text(g, xs(r.share) + 6, cy + fs * .35, pct(r.share, 1), { 'font-size': fs * .9, fill: css('--ink-2'), class: 'num' });
        const tipRows = [[css('--s1'), pct(r.share, 1), `of picks (${fmt(r.picks)})`]];
        if (r.wr != null) tipRows.push([css('--s2'), pct(r.wr, 1), `win rate, ${fmt(r.wr_games)} games` + (r.wr_shown ? ` (${pct(r.lo, 1)} to ${pct(r.hi, 1)})` : ', too few to rate')]);
        if (r.wr_shown) {
          s('line', { x1: xw(r.lo), x2: xw(r.hi), y1: cy, y2: cy, stroke: css('--s2'), 'stroke-width': 2, 'stroke-linecap': 'round' }, g);
          s('circle', { cx: xw(r.wr), cy, r: 5, fill: css('--s2'), stroke: css('--surface'), 'stroke-width': 2 }, g);
        } else {
          text(g, x2 + fs * .5, cy + fs * .35, `n<${D.min_games} (${fmt(r.wr_games)})`, { 'text-anchor': 'start', 'font-size': fs * .85, fill: css('--ink-2') });
        }
        const hit = s('rect', { x: 0, y: cy - band / 2, width: W, height: band, fill: 'transparent' }, g);
        hover(hit, ev => showTip(ev, r.co, tipRows));
      });
    },
    table: [['CO', 'Picks', 'Pick share', 'Rated games', 'Win rate', '95% interval'],
      rows.map(r => [r.co, fmt(r.picks), pct(r.share, 1), fmt(r.wr_games), r.wr_shown ? pct(r.wr, 1) : '—', r.wr_shown ? `${pct(r.lo, 1)}–${pct(r.hi, 1)}` : '—'])],
  };
};

C.first = S => {
  const D = S.first, ys = D.by_year.filter(r => r.games >= 100);
  return {
    title: Math.abs(D.rate - .5) < .01 ? `First-turn advantage is almost zero: the first player wins ${pct(D.rate, 1)} of 1v1 games` : `First-turn advantage: the first player wins ${pct(D.rate, 1)} of 1v1 games`,
    sub: `${fmt(D.games)} decided mirrored 1v1 games (mostly high-funds league games), ${range(D.dates)}; turn order from the archive, winner from the replay. Dots: by year (years with 100+ games), with 95% intervals; the axis runs 45% to 55%.`,
    draw(box, W, H, fs) {
      const tile = h('div', 'tile', box);
      h('div', 'k', tile, 'First player wins');
      h('div', 'v', tile, pct(D.rate, 1));
      h('div', 's', tile, `95% interval ${pct(D.lo, 1)}–${pct(D.hi, 1)} · ${fmt(D.games)} games`);
      const narrow = !CARD && W < 600, tw = CARD ? W * .3 : narrow ? W : Math.min(240, W * .36);
      tile.style.width = tw + 'px';
      const cw = narrow ? W : W - tw - fs * 2;
      const svg = s('svg', { viewBox: `0 0 ${cw} ${H}`, width: cw, height: H, role: 'img' }, box);
      // Dots with 95% whiskers on a 45–55% axis (a bar on a cut axis would exaggerate), dashed line at even.
      const LO = .45, HI = .55, clamp = v => Math.max(LO, Math.min(HI, v));
      const m = { l: fs * 3.6, r: fs * 6, t: fs * 1.5, b: fs * 2.4 }, pw = cw - m.l - m.r, ph = H - m.t - m.b;
      const y = v => m.t + ph - ((clamp(v) - LO) / (HI - LO)) * ph, band = pw / ys.length;
      const g = s('g', {}, svg);
      for (let v = LO; v <= HI + 1e-9; v += .01) {
        const yy = y(v), major = Math.round(v * 100) % 5 === 0;
        s('line', { x1: m.l, x2: m.l + pw, y1: yy, y2: yy, stroke: css('--grid'), 'stroke-width': 1, 'shape-rendering': 'crispEdges' }, g);
        if (major || pw > 300) text(g, m.l - 8, yy + fs * .35, pct(v), { 'text-anchor': 'end', 'font-size': fs, fill: css('--ink-2'), class: 'num' });
      }
      s('line', { x1: m.l, x2: m.l + pw, y1: y(.5), y2: y(.5), stroke: css('--ink-2'), 'stroke-width': 1.2, 'stroke-dasharray': '5 4' }, g);
      text(g, m.l + pw + 8, y(.5) + fs * .3, 'Even', { 'text-anchor': 'start', 'font-size': fs * .9, fill: css('--ink-2') });
      ys.forEach((r, i) => {
        const cx = m.l + band * i + band / 2;
        s('line', { x1: cx, x2: cx, y1: y(r.lo), y2: y(r.hi), stroke: css('--s1'), 'stroke-width': 2, 'stroke-linecap': 'round' }, g);
        for (const v of [r.lo, r.hi]) s('line', { x1: cx - 5, x2: cx + 5, y1: y(v), y2: y(v), stroke: css('--s1'), 'stroke-width': 2 }, g);
        s('circle', { cx, cy: y(r.rate), r: CARD ? 8 : 5, fill: css('--s1'), stroke: css('--surface'), 'stroke-width': 2 }, g);
        // Values beside the dots on desktop and cards only; phones get them on tap and in the table.
        if ((CARD || W >= 900) && band > fs * 4) text(g, cx + (CARD ? 14 : 10), y(r.rate) + fs * .33, pct(r.rate, 1), { 'text-anchor': 'start', 'font-size': fs * .9, fill: css('--ink'), class: 'num' });
        text(g, cx, H - fs * .8, band < fs * 3.6 ? `’${String(r.year).slice(2)}` : r.year, { 'text-anchor': 'middle', 'font-size': fs, fill: css('--ink-2') });
        const hit = s('rect', { x: cx - band / 2, y: m.t, width: band, height: ph, fill: 'transparent' }, g);
        hover(hit, ev => showTip(ev, r.year, [[css('--s1'), pct(r.rate, 1), `first player wins (${pct(r.lo, 1)}–${pct(r.hi, 1)})`], [null, fmt(r.games), 'games']]));
      });
    },
    table: [['Year', 'Games', 'First player wins', '95% interval'], [...D.by_year.map(r => [r.year, fmt(r.games), pct(r.rate, 1), `${pct(r.lo, 1)}–${pct(r.hi, 1)}`]), ['All', fmt(D.games), pct(D.rate, 1), `${pct(D.lo, 1)}–${pct(D.hi, 1)}`]]],
  };
};

C.co_tiers = S => {
  const D = S.cos, rows = D.rows, T = D.tiers;
  const share = (r, t) => D.tier_picks[t] ? r.tiers[t] / D.tier_picks[t] : 0;
  const lead = t => rows.reduce((a, r) => share(r, t) > share(a, t) ? r : a);
  const l0 = lead(T[0]), l4 = lead(T[T.length - 1]);
  const ng = T.reduce((a, t) => a + D.tier_games[t], 0);
  return {
    title: (() => {
      // T1's own COs in T1 games: the least picked against the most picked.
      const own = rows.filter(r => r.tier === 'T1' && D.tier_picks.T1).sort((x, y) => share(y, 'T1') - share(x, 'T1'));
      if (own.length < 2) return `CO picks within each league tier`;
      const hi = own[0], lo = own[own.length - 1];
      return `${lo.co} is the least-picked T1 CO in T1 games (${pct(share(lo, 'T1'))} of picks, against ${hi.co}'s ${pct(share(hi, 'T1'))})`;
    })(),
    sub: `Share of CO picks within each league tier, from ${fmt(ng)} archived 2-player games with a tier in the title, ${range(D.pick_dates)}. Each tier sorted by pick share, same scale throughout; COs under 0.5% of a tier's picks left out of that panel. Higher tiers ban the strongest COs. Games count for a tier only if both COs are allowed in it under AWBW's current Standard tier list (titles are typed freely, and the list in force when older games were played isn't recorded).`,
    draw(box, W, H, fs) {
      // Strong: the panel's own tier COs (AWBW's current list); muted: weaker COs merely allowed there.
      legend(box, [[css('--s1'), "This tier's COs"], [css('--q2'), 'Lower-tier COs']]);
      // Each tier its own panel, sorted by pick share; COs under MIN_SHARE in a tier are left out of that panel.
      // Side by side on wide screens; stacked one under another on phones.
      const MIN_SHARE = .005;
      const panels = T.map(t => rows.filter(r => share(r, t) >= MIN_SHARE).sort((x, y) => share(y, t) - share(x, t)));
      const nmax = Math.max(...panels.map(p => p.length)), stack = !CARD && W < 700, cols = stack ? 1 : T.length;
      const gap = fs * 1.5, m = { t: fs * 1.8, b: fs * .5 }, pwid = (W - gap * (cols - 1)) / cols;
      const band = stack ? fs * 1.7 : (H - m.t - m.b) / nmax, bh = Math.min(20, band * .66);
      const lab = fs * 5.2, val = fs * 3, fw = pwid - lab - val;
      const pH = p => m.t + band * p.length + fs * 1.2;
      if (stack) H = panels.reduce((a, p) => a + pH(p), 0);
      const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img' }, box);
      const max = Math.max(...panels.flatMap((p, ti) => p.map(r => share(r, T[ti]))));
      const g = s('g', {}, svg);
      let yo = 0;
      T.forEach((t, ti) => {
        const x0 = stack ? 0 : ti * (pwid + gap), y0 = stack ? yo : 0, xb = x0 + lab, xs = v => xb + v / max * fw;
        text(g, x0, y0 + fs * 1.0, `${t} · ${compact(D.tier_games[t])} games`, { 'font-size': fs, 'font-weight': 600, fill: css('--ink') });
        s('line', { x1: xb, x2: xb, y1: y0 + m.t, y2: y0 + m.t + band * panels[ti].length, stroke: css('--axis'), 'shape-rendering': 'crispEdges' }, g);
        panels[ti].forEach((r, i) => {
          const cy = y0 + m.t + band * i + band / 2, v = share(r, t);
          text(g, xb - fs * .4, cy + fs * .35, r.co, { 'text-anchor': 'end', 'font-size': fs * .95, fill: css('--ink') });
          bar(g, xb, cy - bh / 2, Math.max(1, xs(v) - xb), bh, css(r.tier === t ? '--s1' : '--q2'), 'right', Math.min(4, bh / 2));
          text(g, xs(v) + 5, cy + fs * .35, pct(v), { 'font-size': fs * .85, fill: css('--ink-2'), class: 'num' });
          const hit = s('rect', { x: x0, y: cy - band / 2, width: pwid, height: band, fill: 'transparent' }, g);
          hover(hit, ev => showTip(ev, `${r.co} · ${t}`, [[css(r.tier === t ? '--s1' : '--q2'), pct(v, 1), `of ${t} picks (${fmt(r.tiers[t])})`], [null, r.tier || '—', "the CO's own tier"]]));
        });
        yo += pH(panels[ti]);
      });
    },
    table: [['CO', ...T], rows.map(r => [r.co, ...T.map(t => `${pct(share(r, t), 1)} (${fmt(r.tiers[t])})`)])],
  };
};

C.matchups = S => {
  const D = S.matchups, G = D.games_matrix, T = S.cos.tiers;
  // Group COs by AWBW's current Standard tier list (a constant in stats.py), T0 to T4, then any
  // without one; by pick share within a group.
  const tierOf = new Map(S.cos.rows.map(r => [r.co, r.tier || 'untiered']));
  const groups = [...T, 'untiered'];
  const pool = D.cos.map((_, i) => i);
  const idx = groups.flatMap(t => pool.filter(i => tierOf.get(D.cos[i]) === t));
  const N = idx.length, cos = idx.map(i => D.cos[i]), grp = cos.map(c => tierOf.get(c));
  const tierNote = `COs grouped by AWBW's current Standard tier list (T0 strongest; ${S.cos.tier_list.source.replace(/^https?:\/\//, '')}, read ${S.cos.tier_list.read}), by pick share within a tier.`;
  const subs = {
    wr: `Row CO's win rate against the column CO in all ${fmt(D.wr_n.reduce((t, row, a) => t + row.reduce((u, n, b) => u + (b > a ? n : 0), 0), 0))} decided mirrored 1v1 games, any tier or none (no mirror matches), ${range(D.dates)}; blue when the row CO wins more than half, orange when less, deeper further from even; hatched cells have under ${D.min_games} decided games; the grey diagonal is mirror matches. Mostly high-funds league games. ${tierNote}` +
      (CARD ? '' : ' Hover or tap for the 95% interval, the edge against player ratings and the games played.'),
    games: `Games for each pair of COs in ${fmt(D.games)} archived 1v1 games, ${range(D.dates)}; the diagonal is mirror matches, color on a log scale. ${tierNote}`,
  };
  // Diverging by sign around 50%: orange when the row CO wins less, blue when it wins more; deeper further from even.
  // Four steps a side, darker/more saturated further from 50% (in dark mode, further from the dark surface);
  // the 48–52% steps sit near the surface on purpose. Validator: each side is monotone in lightness with
  // visible steps, and orange vs blue pass CVD separation at every step, in both themes.
  const WR_BINS = [.38, .44, .48, .5, .52, .56, .62], WR_LABELS = ['under 38%', '38–44%', '44–48%', '48–50%', '50–52%', '52–56%', '56–62%', '62% and up'];
  const wrBin = v => WR_BINS.filter(t => v >= t).length;
  const sgn = v => `${v >= 0 ? '+' : '−'}${Math.abs(v * 100).toFixed(1)}`;
  const wrRamp = () => ['--d1', '--d2', '--d3', '--d4', '--d5', '--d6', '--d7', '--d8'].map(css);
  // Phone view: a CO picker, then every opponent with enough decided games, best matchup first, as
  // rows (portrait, name and tier, a bar from 50%, the win rate, games); thin pairs listed after.
  function matchList(box, start) {
    const sub = box.parentElement?.querySelector('.sub');
    if (sub) sub.textContent = `Each CO's win rate against every other CO with ${D.min_games}+ decided games, best matchup first, from ${fmt(D.wr_n.reduce((t, row, a) => t + row.reduce((u, n, b) => u + (b > a ? n : 0), 0), 0))} decided mirrored 1v1 games, ${range(D.dates)}; mostly high-funds league games. The bar runs from 50%: blue when the CO wins more, orange when less. On a wider screen this is a grid of all 28 COs.`;
    const pick = h('label', 'mpick', box);
    h('span', null, pick, 'CO ');
    const sel = h('select', null, pick);
    for (const t of groups) {
      const og = h('optgroup', null, sel); og.label = t === 'untiered' ? 'Untiered' : t;
      for (let k = 0; k < N; k++) if (grp[k] === t) { const o = h('option', null, og, cos[k]); o.value = idx[k]; }
    }
    sel.value = start;
    const list = h('ol', 'mlist', box), thin = h('p', 'note', box);
    const render = () => {
      const a = +sel.value, ramp = wrRamp(), rows = [], few = [];
      for (const b of idx) {
        if (b === a) continue;
        if (D.wr[a][b] == null) { if (D.wr_n[a][b]) few.push(`${D.cos[b]} (${D.wr_n[a][b]})`); continue; }
        rows.push(b);
      }
      rows.sort((x, y) => D.wr[a][y] - D.wr[a][x]);
      list.replaceChildren();
      list.setAttribute('aria-label', `${D.cos[a]}'s matchups, best first`);
      if (!rows.length) h('li', 'mempty', list, `No opponent has ${D.min_games}+ decided games against ${D.cos[a]} yet.`);
      for (const b of rows) {
        const w = D.wr[a][b], ci = D.wr_ci?.[a]?.[b], e = D.edge?.[a]?.[b], li = h('li', null, list);
        const who = h('span', 'mwho', li);
        { const i = h('img', null, who); i.alt = ''; i.width = i.height = 20; portrait(D.cos[b]).then(src => src ? (i.src = src) : i.remove()); }
        h('span', null, who, D.cos[b]); h('span', 'mt', who, tierOf.get(D.cos[b]));
        const bar = h('span', 'mbar', li), f = h('span', null, bar);
        const d = Math.min(.25, Math.abs(w - .5)) / .25 * 50;   // half the track = 25 points from even
        f.style.left = (w >= .5 ? 50 : 50 - d) + '%'; f.style.width = d + '%'; f.style.background = ramp[wrBin(w)];
        h('b', 'num', li, pct(w));
        h('span', 'mn num', li, `${fmt(D.wr_n[a][b])} games${e != null ? ` · ${sgn(e)} vs ratings` : ''}${ci ? ` · 95% ${pct(ci[0])}–${pct(ci[1])}` : ''}`);
      }
      thin.textContent = few.length ? `Under ${D.min_games} decided games (left out): ${few.join(', ')}.` : '';
    };
    sel.onchange = render;
    render();
  }
  return {
    // Plain title: no single pair has enough games for a robust headline (rule: 1,000+ games, tight interval).
    title: 'CO matchup win rates (1v1)',
    sub: subs.wr,
    draw(box, W, H, fs) {
      const sub = () => box.parentElement?.querySelector('.sub');
      if (!CARD && W >= 900) {
        const tg = h('div', 'toggle', box);
        for (const [m, label] of [['wr', 'Win rate'], ['games', 'Games played']]) {
          const bt = h('button', null, tg, label); bt.type = 'button'; bt.dataset.mode = m;
          bt.setAttribute('aria-pressed', m === 'wr');
          bt.onclick = () => { tg.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === bt)); if (sub()) sub().textContent = subs[m]; paint(m); };
        }
      }
      // Phones and tablets: a 28x28 grid can't be read under 900px, so pick a CO and list its matchups, best first.
      if (!CARD && W < 900) return matchList(box, 0);
      let wrap = box;
      const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img' }, wrap);
      const hatchId = `hatch-${Math.random().toString(36).slice(2, 8)}`;
      const paint = mode => {
        svg.replaceChildren();
        const defs = s('defs', {}, svg), pat = s('pattern', { id: hatchId, width: 4, height: 4, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' }, defs);
        s('rect', { width: 4, height: 4, fill: css('--surface') }, pat);
        s('line', { x1: 0, y1: 0, x2: 0, y2: 4, stroke: css('--axis'), 'stroke-width': 1.2 }, pat);
        const g = s('g', {}, svg);
        const tl = fs * 4.2, lab = tl + fs * 5.6 + (FACE && FACE + 4), top = fs * 6.6 + (FACE && FACE + 4), side = Math.min(W - lab - fs * 12, H - top - 2), cell = side / N;
        let color, legendItems, legendTitle;
        if (mode === 'games') {
          const ramp = ['--q1', '--q2', '--q3', '--q4', '--q5', '--q6', '--q7'].map(css);
          const vals = [];
          for (const a of idx) for (const b of idx) if (G[a][b]) vals.push(G[a][b]);
          const lo = Math.log10(Math.max(1, Math.min(...vals))), hi = Math.log10(Math.max(...vals));
          const cls = v => Math.min(ramp.length - 1, Math.floor((Math.log10(v) - lo) / (hi - lo + 1e-9) * ramp.length));
          color = (ia, ib) => G[ia][ib] ? ramp[cls(G[ia][ib])] : css('--grid');
          legendTitle = 'Games';
          legendItems = ramp.map((c, i) => [c, `${fmt(Math.round(10 ** (lo + (hi - lo) * i / ramp.length)))}+`]);
        } else {
          const ramp = ['--d1', '--d2', '--d3', '--d4', '--d5', '--d6', '--d7', '--d8'].map(css);
          color = (ia, ib) => ia === ib || D.wr[ia][ib] == null ? null : ramp[wrBin(D.wr[ia][ib])];
          legendTitle = 'Row CO wins more';
          legendItems = ramp.map((c, i) => [c, WR_LABELS[i]]).reverse();
        }
        // legend, right of the grid
        const lx = lab + side + fs * 2, sw = Math.min(28, cell);
        text(g, lx, top - fs * .6, legendTitle, { 'font-size': fs * .9, 'font-weight': 600, fill: css('--ink') });
        legendItems.forEach(([c, l], i) => {
          const split = mode === 'wr' && i >= 4, y = top + i * (sw + 4) + (split ? fs * 1.6 : 0);
          if (mode === 'wr' && i === 4) text(g, lx, y - fs * .6, 'Row CO wins less', { 'font-size': fs * .9, 'font-weight': 600, fill: css('--ink') });
          s('rect', { x: lx, y, width: sw, height: sw, rx: 3, fill: c }, g);
          text(g, lx + sw + 8, y + sw / 2 + fs * .33, l, { 'font-size': fs * .9, fill: css('--ink-2'), class: 'num' });
        });
        if (mode === 'wr') {
          [[css('--mirror'), 'mirror match'], [`url(#${hatchId})`, `under ${D.min_games} games`]].forEach(([f, l], i) => {
            const y = top + (legendItems.length + i) * (sw + 4) + fs * 2.2;
            s('rect', { x: lx, y, width: sw, height: sw, rx: 3, fill: f }, g);
            text(g, lx + sw + 8, y + sw / 2 + fs * .33, l, { 'font-size': fs * .9, fill: css('--ink-2') });
          });
        }
        cos.forEach((c, i) => {
          text(g, lab - fs * .4 - (FACE && FACE + 4), top + cell * i + cell / 2 + fs * .33, c, { 'text-anchor': 'end', 'font-size': fs * .9, fill: css('--ink') });
          face(g, lab - fs * .4 - FACE, top + cell * i + cell / 2, c, Math.min(FACE, cell - 1));
          if (FACE) face(g, lab + cell * i + cell / 2 - FACE / 2, top - FACE / 2 - 3, c, Math.min(FACE, cell - 1));
          const x = lab + cell * i + cell / 2, y = top - fs * .4 - (FACE && FACE + 4);
          text(g, x, y, c, { 'text-anchor': 'start', 'font-size': fs * .9, fill: css('--ink'), transform: `rotate(-50 ${x} ${y})` });
        });
        for (let a = 0; a < N; a++) for (let b = 0; b < N; b++) {
          const ia = idx[a], ib = idx[b], x = lab + cell * b, y = top + cell * a, fill = color(ia, ib);
          const mirror = a === b && mode === 'wr';
          // Mirror matches: medium grey; too few games: a light hatch (both apart from the near-50% tints).
          const r = s('rect', { x: x + 1, y: y + 1, width: Math.max(0, cell - 2), height: Math.max(0, cell - 2), rx: Math.min(3, cell / 6),
            fill: fill || (mirror ? css('--mirror') : `url(#${hatchId})`) }, g);
          hover(r, ev => {
            const wr = D.wr[ia][ib], n = D.wr_n[ia][ib], ci = D.wr_ci?.[ia]?.[ib], e = D.edge?.[ia]?.[ib], en = D.edge_n?.[ia]?.[ib];
            const rows = [];
            if (a !== b) {
              rows.push([fill && mode === 'wr' ? fill : null, wr != null ? pct(wr, 1) : '—', wr != null ? `${cos[a]} wins${ci ? ` (95%: ${pct(ci[0], 1)}–${pct(ci[1], 1)})` : ''}, ${fmt(n)} decided replays` : `win rate: under ${D.min_games} decided replays (${fmt(n)})`]);
              if (e != null) rows.push([null, `${sgn(e)} points`, `vs player ratings (${fmt(en)} rated games)`]);
            }
            rows.push([mode === 'games' ? fill : null, fmt(G[ia][ib]), a === b ? 'mirror matches played' : 'games played']);
            showTip(ev, a === b ? `${cos[a]} mirror (${grp[a]})` : `${cos[a]} (${grp[a]}) vs ${cos[b]} (${grp[b]})`, rows);
          });
        }
        // tier groups: separators between groups, labels left of the rows and above the columns
        let start = 0;
        for (let i = 1; i <= N; i++) {
          if (i < N && grp[i] === grp[start]) continue;
          const p0 = cell * start, p1 = cell * i, name = grp[start] === 'untiered' ? 'Untiered' : grp[start];
          if (i < N) {
            s('line', { x1: tl, x2: lab + side, y1: top + p1, y2: top + p1, stroke: css('--ink-2'), 'stroke-width': 1.5 }, g);
            s('line', { x1: lab + p1, x2: lab + p1, y1: top, y2: top + side, stroke: css('--ink-2'), 'stroke-width': 1.5 }, g);
            s('line', { x1: lab + p1, x2: lab + p1, y1: fs * .2, y2: fs * 1.6, stroke: css('--ink-2'), 'stroke-width': 1.5 }, g);
          }
          text(g, tl - fs * .5, top + (p0 + p1) / 2 + fs * .33, name, { 'text-anchor': 'end', 'font-size': fs * .9, 'font-weight': 600, fill: css('--ink') });
          text(g, lab + (p0 + p1) / 2, fs * 1.1, name, { 'text-anchor': 'middle', 'font-size': fs * .9, 'font-weight': 600, fill: css('--ink') });
          start = i;
        }
      };
      paint('wr');
    },
    table: [['CO', 'Tier', ...cos], cos.map((c, a) => [c, grp[a], ...idx.map(ib => a === idx.indexOf(ib) ? '—' : D.wr[idx[a]][ib] != null ? `${pct(D.wr[idx[a]][ib], 1)} (${fmt(D.wr_n[idx[a]][ib])})` : `n=${fmt(D.wr_n[idx[a]][ib])}`)])],
  };
};

C.strength = S => {
  const D = S.strength;
  if (!D || !D.rows.length) return null;
  const T = D.tiers.filter(t => D.rows.some(r => r.tier === t));
  const pp = v => `${v >= 0 ? '+' : '−'}${Math.abs(v * 100).toFixed(1)}`;
  return {
    // Plain title: no CO has 1,000+ rated games in a tier yet, so no insight headline.
    title: 'CO win rates against player ratings, by tier',
    sub: `Each CO's win rate minus the win rate its players' ratings predict (Elo formula, both players' ratings), within each league tier: above zero means players win more with this CO than their ratings suggest. Each panel counts only rated games tagged with that tier (both COs legal in it), so a CO can appear in several panels: ${fmt(D.games)} decided mirrored 1v1 games, ${range(D.dates)}; no mirror matches.${D.t0_proxy?.used ? ` T0 games are unrated, so T0 uses each player's rating from their nearest rated game within ${D.t0_proxy.days} days (${fmt(D.t0_proxy.covered)} of ${fmt(D.t0_proxy.games)} T0 games had both).` : ''} Lines: 95% intervals. COs with ${D.min_games}–${D.solid_games - 1} games in a tier are faded; fewer are left out. Games count for a tier only if both COs are allowed in it under AWBW's current Standard tier list (titles are typed freely, and the list in force when older games were played isn't recorded).`,
    draw(box, W, H, fs) {
      const narrow = !CARD && W / T.length < 210, cols = narrow ? 1 : T.length;   // panels under ~210px stack
      const panels = T.map(t => D.rows.filter(r => r.tier === t).sort((a, b) => b.edge - a.edge));
      const nmax = Math.max(...panels.map(p => p.length)), rowH = narrow ? fs * 1.9 : Math.min(fs * 2, (H - fs * 4) / nmax);
      const ext = Math.max(...D.rows.map(r => Math.abs(r.edge) + r.ci)), lim = Math.ceil(ext * 20) / 20;
      const gap = fs * 1.5, pwid = (W - gap * (cols - 1)) / cols, lab = fs * 5.2 + (FACE && FACE + 4), plotW = pwid - lab - fs * .8;
      const panelH = p => fs * 2.2 + rowH * p.length + fs * 2.8;
      const Ht = narrow ? panels.reduce((a, p) => a + panelH(p) + fs, 0) : H;
      const svg = s('svg', { viewBox: `0 0 ${W} ${Ht}`, width: W, height: Ht, role: 'img' }, box);
      const g = s('g', {}, svg);
      let yOff = 0;
      T.forEach((t, ti) => {
        const p = panels[ti], x0 = narrow ? 0 : ti * (pwid + gap), y0 = narrow ? yOff : 0, xb = x0 + lab;
        const xs = v => xb + (v + lim) / (2 * lim) * plotW, top = y0 + fs * 2.2, bot = top + rowH * p.length;
        const n = p.reduce((a, r) => a + r.games, 0);
        text(g, x0, y0 + fs * 1.1, `${t} · ${compact(n)} CO-games${t === 'T0' ? ' (proxy)' : ''}`, { 'font-size': fs, 'font-weight': 600, fill: css('--ink') });
        for (const v of [-lim, -lim / 2, 0, lim / 2, lim]) {
          s('line', { x1: xs(v), x2: xs(v), y1: top, y2: bot, stroke: v === 0 ? css('--ink-2') : css('--grid'), 'stroke-width': v === 0 ? 1.2 : 1 }, g);
          text(g, xs(v), bot + fs * 1.1, v === 0 ? '0' : `${v > 0 ? '+' : '−'}${Math.round(Math.abs(v) * 100)}`, { 'text-anchor': 'middle', 'font-size': fs * .8, fill: css('--ink-2'), class: 'num' });
        }
        p.forEach((r, i) => {
          const cy = top + rowH * i + rowH / 2;
          text(g, xb - fs * .5 - (FACE && FACE + 4), cy + fs * .33, r.co, { 'text-anchor': 'end', 'font-size': fs * .9, fill: css('--ink') });
          face(g, xb - fs * .5 - FACE, cy, r.co);
          const thin = r.games < (D.solid_games || 0);   // few games: faded, so the wide interval reads as tentative
          s('line', { x1: xs(r.edge - r.ci), x2: xs(r.edge + r.ci), y1: cy, y2: cy, stroke: css('--s1'), 'stroke-width': 2, 'stroke-linecap': 'round', opacity: thin ? .25 : .45 }, g);
          s('circle', { cx: xs(r.edge), cy, r: Math.min(5, rowH / 3), fill: thin ? 'none' : css('--s1'), stroke: css('--s1'), 'stroke-width': thin ? 1.5 : 0, opacity: thin ? .6 : 1 }, g);
          const hit = s('rect', { x: x0, y: cy - rowH / 2, width: pwid, height: rowH, fill: 'transparent' }, g);
          hover(hit, ev => showTip(ev, `${r.co} in ${r.tier}`, [[css('--s1'), `${pp(r.edge)} points`, `vs ratings (±${(r.ci * 100).toFixed(1)})`],
            [null, pct(r.wr, 1), `won; ratings predict ${pct(r.expected, 1)}`], [null, fmt(r.games), 'games']]));
        });
        text(g, xs(0), bot + fs * 2.3, 'points vs ratings', { 'text-anchor': 'middle', 'font-size': fs * .8, fill: css('--ink-2') });
        yOff += panelH(p) + fs;
      });
      const nt = h('p', 'note', box, `Based on ${fmt(D.games)} rated games from the ${fmt(S.coverage.mirrored.games)} of ${compact(S.coverage.archive.games)} replays mirrored so far from the `);
      if (CARD) nt.append('mooo archive'); else { const a = h('a', null, nt, 'mooo archive'); a.href = 'https://awbw.mooo.com'; a.rel = 'noopener'; }
      nt.append(`; more COs appear as the mirror fills in.${T.includes('T0') ? '' : ' T0 games are rarely rated, so T0 has no panel yet.'}`);
    },
    table: [['Tier', 'CO', 'Games', 'Win rate', 'Expected from ratings', 'Edge (points)', '95% ±'],
      D.rows.map(r => [r.tier, r.co, fmt(r.games), pct(r.wr, 1), pct(r.expected, 1), pp(r.edge), (r.ci * 100).toFixed(1)])],
  };
};

C.days = S => {
  const D = S.days, a = D.series['1v1'], b = D.series.multi;
  return {
    title: `Half of 1v1 games are over by day ${a.median}; nine in ten by day ${a.p90}`,
    sub: `Share of games ending on each day. ${fmt(a.games)} archived 1v1 games and ${fmt(b.games)} with 3 or more players, ${range(D.dates)}. The last point holds day ${D.cap} and later.`,
    draw(box, W, H, fs) {
      const series = [['1v1', css('--s1'), '1v1', a], ['multi', css('--s2'), '3+ players', b]];
      legend(box, series.map(([, c, l]) => [c, l]), 'line');
      const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img' }, box);
      const m = { l: fs * 3.6, r: fs * 8, t: fs, b: fs * 2.4 }, pw = W - m.l - m.r, ph = H - m.t - m.b;
      const sh = series.map(([, , , d]) => d.bins.map(v => v / d.games));
      const { max, step } = niceMax(Math.max(...sh.flat()));
      const n = D.cap, x = i => m.l + (i / (n - 1)) * pw, y = v => m.t + ph - v / max * ph;
      const g = s('g', {}, svg);
      yGrid(g, m.l, m.l + pw, y, max, step, fs, v => pct(v));
      const tick = pw < 420 ? 10 : 5;   // phones: fewer day ticks so 'Day 1' and '5' don't collide
      for (let d = tick; d <= n; d += tick) text(g, x(d - 1), H - fs * .8, d === n ? `${d}+` : d, { 'text-anchor': 'middle', 'font-size': fs, fill: css('--ink-2') });
      text(g, m.l, H - fs * .8, tick === 10 ? '1' : 'Day 1', { 'text-anchor': 'start', 'font-size': fs, fill: css('--ink-2') });
      series.forEach(([k, c, l, d], si) => {
        const pts = sh[si].map((v, i) => `${x(i)},${y(v)}`).join(' ');
        s('polyline', { points: pts, fill: 'none', stroke: c, 'stroke-width': 2, 'stroke-linejoin': 'round' }, g);
        const mi = d.median - 1;
        s('circle', { cx: x(mi), cy: y(sh[si][mi]), r: 4, fill: c, stroke: css('--surface'), 'stroke-width': 2 }, g);
        text(g, x(mi) + 8, y(sh[si][mi]) - 8, `${l} median: day ${d.median}`, { 'font-size': fs, fill: css('--ink') });
      });
      const rows = Array.from({ length: n }, (_, i) => i);
      crosshair(svg, g, rows, x, m, ph, i => [i + 1 === n ? `Day ${n} or later` : `Day ${i + 1}`, series.map(([, c, l, d], si) => [c, pct(sh[si][i], 1), `${l} (${fmt(d.bins[i])})`])]);
    },
    table: [['Day', '1v1 games', '3+ player games'], a.bins.map((v, i) => [i + 1 === D.cap ? `${D.cap}+` : i + 1, fmt(v), fmt(b.bins[i])])],
  };
};

C.maps = S => {
  const D = S.maps, rows = D.rows;
  return {
    title: `${rows[0].map} is the most played map, with ${fmt(rows[0].games)} games`,
    sub: `Games per map, all ${fmt(D.games)} archived games, ${range(D.dates)}.`,
    draw(box, W, H, fs) { hbars(box, W, H, fs, rows.map(r => [r.map, r.games, `${pct(r.games / D.games, 2)} of games`, r.maps_id ? mapUrl(r.maps_id) : null]), v => fmt(v)); },
    table: [['Map', 'Games'], rows.map(r => [r.maps_id ? { text: r.map, href: mapUrl(r.maps_id) } : r.map, fmt(r.games)])],
  };
};

function hbars(box, W, H, fs, rows, f) {
  if (!CARD) H = Math.max(H, rows.length * fs * 1.9 + fs * 2.7);   // phones: rows tall enough for their labels
  const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img' }, box);
  const longest = Math.max(...rows.map(r => String(r[0]).length));
  const lab = Math.min(W * .4, fs * .56 * longest + fs), m = { t: fs * .5, b: fs * 2.2, r: fs * 5 };
  const pw = W - lab - m.r, ph = H - m.t - m.b, band = ph / rows.length, bh = Math.min(24, band * .62);
  const { max, step } = niceMax(Math.max(...rows.map(r => r[1])));
  const xs = v => lab + v / max * pw, g = s('g', {}, svg);
  for (let v = 0; v <= max + 1e-9; v += step) {
    s('line', { x1: xs(v), x2: xs(v), y1: m.t, y2: m.t + ph, stroke: v ? css('--grid') : css('--axis'), 'shape-rendering': 'crispEdges' }, g);
    text(g, xs(v), H - fs * .6, axisFmt(max)(v), { 'text-anchor': 'middle', 'font-size': fs, fill: css('--ink-2'), class: 'num' });
  }
  rows.forEach(([name, v, note, href], i) => {
    const cy = m.t + band * i + band / 2;
    let lp = g;
    if (href && !CARD) { lp = s('a', { href, target: '_blank', rel: 'noopener' }, g); lp.classList.add('maplink'); }
    const room = Math.floor((lab - fs * .6) / (fs * .56)), shown = String(name).length > room ? String(name).slice(0, room - 1) + '…' : name;
    text(lp, lab - fs * .6, cy + fs * .35, shown, { 'text-anchor': 'end', 'font-size': fs, fill: css('--ink'), 'text-decoration': href && !CARD ? 'underline' : null });
    bar(g, lab, cy - bh / 2, xs(v) - lab, bh, css('--s1'), 'right');
    text(g, xs(v) + 6, cy + fs * .35, f(v), { 'font-size': fs * .9, fill: css('--ink-2'), class: 'num' });
    const hit = s('rect', { x: lab, y: cy - band / 2, width: W - lab, height: band, fill: 'transparent' }, g);
    hover(hit, ev => showTip(ev, name, [[css('--s1'), f(v), note]]));
  });
}

C.formats = S => {
  const D = S.formats, rows = D.rows.filter(r => r.games >= 20);
  const names = { std: 'Standard', fog: 'Fog', hf: 'High funds', hfog: 'High funds + fog' };
  const cats = D.formats.map((f, i) => [f, `--s${i + 1}`, names[f]]);
  const last4 = rows.filter(r => r.games >= D.min_games).slice(-4);
  const sum = k => last4.reduce((a, r) => a + r[k], 0), n4 = sum('games');
  const fogShare = (sum('fog') + sum('hfog')) / n4, hfShare = (sum('hf') + sum('hfog')) / n4;
  return {
    title: `About ${pct(fogShare)} of tagged 1v1 games use fog and ${pct(hfShare)} high funds`,
    sub: `Share by quarter of 2-player archived games whose title names a format (Live League and Queue, Global League, Z games): ${fmt(D.games)} games, ${range(D.dates)}. The headline uses the last four full quarters. Faded: under ${fmt(D.min_games)} games.`,
    draw(box, W, H, fs) {
      legend(box, cats.map(([, c, l]) => [css(c), l]));
      stackedShare(box, W, H, fs, rows, cats, r => r.quarter.replace('-', ' '), r => r.quarter.endsWith('Q1') ? r.quarter.slice(0, 4) : null, D.min_games, null);
    },
    table: [['Quarter', 'Games', ...cats.map(c => c[2])], D.rows.map(r => [r.quarter, fmt(r.games), ...cats.map(([k]) => pct(r[k] / r.games, 1))])],
  };
};

// Stacked 100% columns over time; columns under minN are faded. counts: optional second panel of totals.
function stackedShare(box, W, H, fs, rows, cats, label, tick, minN, countsTitle, extra) {
  const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img' }, box);
  const m = { l: fs * 4, r: fs, t: fs * .5, b: fs * 2.4 }, pw = W - m.l - m.r;
  const inner = H - m.t - m.b, ph1 = countsTitle ? (inner - fs * 2.5) * .74 : inner;
  const ph2 = countsTitle ? inner - fs * 2.5 - ph1 : 0, top2 = m.t + ph1 + fs * 2.5;
  const band = pw / rows.length, bw = Math.max(2, Math.min(24, band - 2));
  const y = v => m.t + ph1 - v * ph1;
  const g = s('g', {}, svg);
  yGrid(g, m.l, m.l + pw, y, 1, .25, fs, v => pct(v));
  const total = r => r.checked ?? r.games;
  let y2;
  if (countsTitle) {
    const cmax = niceMax(Math.max(...rows.map(total)), 2);
    y2 = v => top2 + ph2 - v / cmax.max * ph2;
    yGrid(g, m.l, m.l + pw, y2, cmax.max, cmax.step, fs);
    text(g, m.l, top2 - fs * .6, countsTitle, { 'font-size': fs * .9, fill: css('--ink-2') });
  }
  rows.forEach((r, i) => {
    const n = total(r), x0 = m.l + band * i + (band - bw) / 2, faded = n < minN;
    const grp = s('g', { opacity: faded ? .3 : 1 }, g);
    let acc = 0;
    cats.forEach(([k, c]) => {
      if (!r[k]) return;
      const f = r[k] / n, gap = acc > 0 && bw > 6 ? 2 : acc > 0 ? 1 : 0;
      s('rect', { x: x0, y: y(acc + f), width: bw, height: Math.max(0, f * ph1 - gap), fill: css(c) }, grp);
      acc += f;
    });
    if (countsTitle) bar(grp, x0, y2(n), bw, y2(0) - y2(n), css('--ink-2'), 'up', Math.min(4, bw / 2));
    const t = tick(r);
    if (t) text(g, x0 + bw / 2, H - fs * .8, t, { 'text-anchor': 'middle', 'font-size': fs, fill: css('--ink-2') });
    const hit = s('rect', { x: m.l + band * i, y: m.t, width: band, height: inner, fill: 'transparent' }, g);
    hover(hit, ev => showTip(ev, `${label(r)} · ${fmt(n)} games${faded ? ' (few)' : ''}`,
      [...cats.map(([k, c, l]) => [css(c), pct(r[k] / n, 1), `${l} (${fmt(r[k])})`]), ...(extra ? extra(r) : [])]));
  });
}

C.tiers = S => {
  const D = S.tiers, rows = D.rows.filter(r => D.tiers.some(t => r[t]));
  const tot = Object.fromEntries(D.tiers.map(t => [t, rows.reduce((a, r) => a + r[t], 0)]));
  const top = D.tiers.reduce((a, t) => tot[t] > tot[a] ? t : a);
  return {
    title: `${top} is the most played tier, with ${pct(tot[top] / D.games)} of tiered 1v1 games; T0 has ${pct(tot.T0 / D.games, 1)}`,
    sub: `2-player archived games with a tier in the title ("[T2]", "(T3, fog)"): ${fmt(D.games)} games, ${range(D.dates)}. T0 allows every CO; higher tiers ban the strongest, and a game counts only if both COs are allowed in its tier under AWBW's current Standard list. 2022 (from late August) and 2026 are partial.`,
    draw(box, W, H, fs) {
      const ramp = ['--o1', '--o2', '--o3', '--o4', '--o5'].map(css);
      legend(box, D.tiers.map((t, i) => [ramp[i], t]));
      const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img' }, box);
      const m = { l: fs * 4, r: fs, t: fs, b: fs * 2.4 }, pw = W - m.l - m.r, ph = H - m.t - m.b;
      const totals = rows.map(r => D.tiers.reduce((a, t) => a + r[t], 0));
      const { max, step } = niceMax(Math.max(...totals));
      const y = v => m.t + ph - v / max * ph, band = pw / rows.length, bw = Math.min(CARD ? 96 : 48, band * .6);
      const g = s('g', {}, svg);
      yGrid(g, m.l, m.l + pw, y, max, step, fs);
      rows.forEach((r, i) => {
        const cx = m.l + band * i + band / 2;
        let acc = 0;
        D.tiers.forEach((t, ti) => {
          if (!r[t]) return;
          const y0 = y(acc), y1 = y(acc + r[t]);
          const last = D.tiers.slice(ti + 1).every(u => !r[u]);
          const seg = last ? bar(g, cx - bw / 2, y1, bw, y0 - y1 - (acc ? 2 : 0), ramp[ti]) : s('rect', { x: cx - bw / 2, y: y1, width: bw, height: Math.max(0, y0 - y1 - (acc ? 2 : 0)), fill: ramp[ti] }, g);
          acc += r[t];
          hover(seg, ev => showTip(ev, `${r.year} · ${t}`, [[ramp[ti], fmt(r[t]), `games (${pct(r[t] / totals[i], 1)})`]]));
        });
        text(g, cx, y(acc) - 6, compact(acc), { 'text-anchor': 'middle', 'font-size': fs * .9, fill: css('--ink'), class: 'num' });
        text(g, cx, H - fs * .8, band < fs * 3.6 ? `’${String(r.year).slice(2)}` : r.year, { 'text-anchor': 'middle', 'font-size': fs, fill: css('--ink-2') });
      });
    },
    table: [['Year', ...D.tiers], rows.map(r => [r.year, ...D.tiers.map(t => fmt(r[t]))])],
  };
};

C.validity = S => {
  const D = S.validity, V = S.validity_versions;
  if (!D || !D.rows.length) return null;
  // From Aug 2024 only: earlier months mismatch on CO powers, apparently a change in how AWBW
  // recorded them. They stay in the CSV.
  const FROM = '2024-08';
  // One line per libaw version on the same frozen sample once 3+ versions are scored; until then one
  // line for the current checker. Denominator: games compared (couldn't-check and map-edited left out).
  const series = V && V.series.length >= 3
    ? V.series.map(v => ({ label: v.tag, rows: v.rows.filter(r => r.month >= FROM) }))
    : [{ label: D.checker || 'libaw', rows: D.rows.filter(r => r.month >= FROM).map(r => ({ month: r.month, clean: r.ok, n: r.checked - r.error })) }];
  const months = [...new Set(series.flatMap(v => v.rows.map(r => r.month)))].sort();
  const cur = series[series.length - 1], tot = cur.rows.reduce((a, r) => ({ n: a.n + r.n, ok: a.ok + r.clean }), { n: 0, ok: 0 });
  const prelim = tot.n < 5000, last = months[months.length - 1];
  const multi = series.length > 1;
  return {
    // Insight headline only once 1,000+ games are compared; otherwise a plain title (the rate is in the caption).
    title: tot.n >= 1000 ? `libaw ${cur.label} replays ${pct(tot.ok / tot.n)} of ${fmt(tot.n)} sampled games cleanly` : `${prelim ? 'Preliminary: ' : ''}libaw replay check by month`,
    links: [['libaw', 'https://github.com/collinjackson/libaw', 'an open-source AWBW rules engine']],
    sub: `Share of sampled mirrored games that libaw replays with no mismatch, by the month the game ended, ${monthName(FROM)} to ${monthName(last)}${multi ? `, one line per libaw release on the same frozen sample (${V.sample}); newest darkest` : ''}: ${fmt(tot.n)} games compared${multi ? ` by ${cur.label}` : ''}, ${pct(tot.ok / tot.n)} clean. Games libaw couldn't compare and games on since-edited maps are left out of the share. A dip flags an AWBW rule or engine change, or a rule libaw misses from some date. Earlier months, before an apparent AWBW change in how CO powers are recorded, are in the CSV.`,
    draw(box, W, H, fs) {
      // Newest version boldest; older ones progressively lighter, in version order.
      const shade = i => multi ? `color-mix(in srgb, ${css('--s1')} ${Math.round(25 + 75 * i / (series.length - 1))}%, ${css('--surface')})` : css('--s1');
      if (multi) legend(box, series.map((v, i) => [shade(i), v.label]), 'line');
      const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img' }, box);
      const m = { l: fs * 3.6, r: fs * 5, t: fs, b: fs * 2.4 }, pw = W - m.l - m.r, ph = H - m.t - m.b;
      // Axis from 50% (lower if a line goes there): with ~20 games a month, one game is 5 points, so a tight axis would exaggerate.
      const lo = Math.min(.5, Math.max(0, Math.floor(Math.min(...series.flatMap(v => v.rows.filter(r => r.n).map(r => r.clean / r.n))) * 10) / 10));
      const x = i => m.l + (months.length > 1 ? i / (months.length - 1) : .5) * pw, y = v => m.t + ph - (v - lo) / (1 - lo) * ph;
      const g = s('g', {}, svg);
      for (let v = lo; v <= 1 + 1e-9; v += .1) {
        s('line', { x1: m.l, x2: m.l + pw, y1: y(v), y2: y(v), stroke: css('--grid'), 'shape-rendering': 'crispEdges' }, g);
        text(g, m.l - 8, y(v) + fs * .35, pct(v), { 'text-anchor': 'end', 'font-size': fs, fill: css('--ink-2'), class: 'num' });
      }
      const yr = (x(12) - x(0)) < fs * 3.2 ? k => `’${k.slice(2, 4)}` : k => k.slice(0, 4);
      months.forEach((k, i) => { if (k.endsWith('-01')) text(g, x(i), H - fs * .8, yr(k), { 'text-anchor': 'middle', 'font-size': fs, fill: css('--ink-2') }); });
      series.forEach((v, si) => {
        const pts = v.rows.filter(r => r.n).map(r => [months.indexOf(r.month), r.clean / r.n]);
        const newest = si === series.length - 1;
        s('polyline', { points: pts.map(([i, r]) => `${x(i)},${y(r)}`).join(' '), fill: 'none', stroke: shade(si), 'stroke-width': newest ? 2.5 : 1.5, 'stroke-linejoin': 'round' }, g);
        if (newest && pts.length) { const [i, r] = pts[pts.length - 1]; text(g, x(i) + 8, y(r) + fs * .35, v.label, { 'font-size': fs * .9, 'font-weight': 600, fill: css('--ink') }); }
      });
      crosshair(svg, g, months, i => x(i), m, ph, k => [monthName(k), series.map((v, si) => {
        const r = v.rows.find(q => q.month === k);
        return [shade(si), r && r.n ? pct(r.clean / r.n, 1) : '—', `${v.label} (n=${r ? fmt(r.n) : 0})`];
      }).reverse()]);
    },
    table: [['Month', ...series.flatMap(v => [`${v.label} clean`, `${v.label} n`])],
      months.map(k => [k, ...series.flatMap(v => { const r = v.rows.find(q => q.month === k); return r && r.n ? [pct(r.clean / r.n, 1), fmt(r.n)] : ['—', '0']; })])],
  };
};

const ORDER = ['first', 'monthly', 'co_tiers', 'strength', 'matchups', 'days', 'maps', 'formats', 'tiers', 'validity'];

function mount(parent, S, id, W, H, fs) {
  const c = C[id](S);
  if (!c) return null;
  const card = h('section', 'chart', parent);
  card.id = id;
  h('h2', null, card, c.title);
  const sub = h('p', 'sub', card, c.sub);
  // On the page, the first mention of each linked word in a caption becomes a link (cards stay plain text).
  if (!CARD) for (const [word, href, gloss] of c.links || []) {
    const t = sub.firstChild, i = t.data.indexOf(word);
    if (i < 0) continue;
    const rest = t.splitText(i); rest.data = rest.data.slice(word.length);
    const a = document.createElement('a'); a.href = href; a.rel = 'noopener'; a.textContent = word;
    sub.insertBefore(a, rest);
    if (gloss) sub.insertBefore(document.createTextNode(` (${gloss})`), rest);
  }
  const box = h('div', id === 'first' ? 'box row' : 'box', card);
  c.draw(box, W, H, fs);
  for (const svg of box.querySelectorAll('svg')) svg.setAttribute('aria-label', `${c.title}. ${c.table && !CARD ? 'The numbers are in the table below the chart.' : ''}`.trim());
  if (c.table) table(card, ...c.table);
  if (!CARD) {
    const dl = h('p', 'dl', card);
    dl.append('Source: ');
    const src = h('a', null, dl, 'mooo archive'); src.href = 'https://awbw.mooo.com'; src.rel = 'noopener';
    dl.append(' · ');
    const a = h('a', null, dl, 'Download data (CSV)'); a.href = `/stats/data/${id}.csv`;
    dl.appendChild(document.createTextNode(' · '));
    const b = h('a', null, dl, 'All data'); b.href = '/stats/data/';
  }
  if (CARD) h('p', 'foot', card, `AWBW replay archive (awbw.mooo.com mirror), aggregates as of ${S.generated} · Advance Wars By Web, awbw.amarriner.com`);
  return card;
}

async function main() {
  const S = await (await fetch('/stats.json', { cache: 'no-cache' })).json();
  const root = document.querySelector('#charts');
  document.body.appendChild(tip);
  if (CARD) {
    document.body.classList.add('cardmode');
    document.querySelector('header')?.remove();
    document.querySelector('.intro')?.remove();
    // 1600x900: title and subtitle, then the chart; the legend takes a line when present.
    const small = { strength: [490, 15], cos: [640, 14], co_tiers: [555, 13], matchups: [610, 12] }[CARD] ?? [610, 20];
    const card = mount(root, S, CARD, 1500, small[0], small[1]);
    document.body.dataset.ready = card ? '1' : 'none';
    return;
  }
  const cov = document.querySelector('#coverage');
  cov.replaceChildren('Mirrored from the ');
  { const a = h('a', null, cov, 'mooo archive'); a.href = 'https://awbw.mooo.com'; a.rel = 'noopener'; }
  cov.append(`: ${fmt(S.coverage.mirrored.games)} of ${fmt(S.coverage.archive.games)} archived replays so far (archive ${range(S.coverage.archive.dates)}). Updated ${S.generated}.`);
  const draw = () => {
    root.replaceChildren();
    const W = Math.min(root.clientWidth, 1100) - 34;
    for (const id of ORDER) mount(root, S, id, W, id === 'co_tiers' ? 420 : id === 'strength' ? 440 : id === 'cos' ? 17 * S.cos.rows.length + 60 : id === 'matchups' ? Math.min(W, 22 * S.matchups.cos.length) + 90 : id === 'first' ? 300 : Math.max(240, W * .34), 13.75);   // smallest labels (0.8 of this) stay at 11px or more
  };
  draw();
  // Redraw only when the width changes: phones fire resize as the toolbar hides on scroll, and a
  // redraw then would reset the matchup picker and jump the page.
  let t, lastW = root.clientWidth;
  addEventListener('resize', () => { clearTimeout(t); t = setTimeout(() => { if (root.clientWidth !== lastW) { lastW = root.clientWidth; draw(); } }, 150); });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', draw);
}
main();
