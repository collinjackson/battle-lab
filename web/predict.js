// The win-chance models page (/predict; server/predict.py). Reads the scoring job's results and
// takes uploads by Twitch sign-in. The API is on this site's own address (/predict/api/...).
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter((k) => k != null && k !== '')); return e; };
const NS = 'http://www.w3.org/2000/svg';
const svg = (tag, attrs = {}) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
const API = '/predict/api';
const f3 = (x) => (x == null ? '–' : x.toFixed(3));
const day = (s) => (s ? String(s).slice(0, 10) : '–');
let RES = null;
const DESK = 'Its own odds, given once at the start of each Arena game, before it sees the market\u2019s price';
const DESK_OLD = 'Its own odds, after reading the market maker\u2019s, which favored the second side';
// Our own entrants in plain words; anyone else's keep the name and note they were entered with.
const OURS = {
  'income-share': ['Income formula', "Each side's share of income, army value, funds and properties"],
  'income-share-turn': ['Income formula + turn credit', "The income formula, plus 0.37 of a day\u2019s income for the player about to move"],
  'income-share-history': ['Income formula + last 5 rounds', 'The turn credit formula, plus how each side\u2019s army, assets and income changed over the last five rounds'],
  'asset-share': ['Army formula', "Each side's share of army value plus funds"],
  'house-2': ['Arena market maker', 'The formula that sets the Arena market\u2019s prices, from army, funds, properties, units and the day'],
  house: ['Arena market maker (to Dec 31)', 'Read too much into the first days'],
  uniform: ['Coin flip', 'Even odds every turn'],
  'desk-2: claude': ['Claude', DESK],
  'desk-2: gpt': ['GPT', DESK],
  'desk-2: gemini': ['Gemini (Helium)', DESK],
  'desk: claude': ['Claude (to Dec 31)', DESK_OLD],
  'desk: gpt': ['GPT (to Dec 31)', DESK_OLD],
  'desk: gemini': ['Gemini (Hydrogen, to Dec 31)', DESK_OLD],
};
const ours = (e) => (e.kind === 'entry' ? null : OURS[e.name]);
const title = (e) => ours(e)?.[0] ?? e.name;

async function getJSON(url, opts) {
  const r = await fetch(url, { cache: 'no-store', credentials: 'same-origin', ...opts });
  let d = null; try { d = await r.json(); } catch {}
  return { ok: r.ok, status: r.status, d: d ?? {} };
}

function kindLabel(e) {
  if (e.kind === 'baseline') return 'reference (sandboxed)';
  if (e.kind === 'exhibition') return 'exhibition (not sandboxed)';
  return e.ranked ? '' : `needs ${RES.config?.min_games ?? 50} games`;
}

const LOWER = new Set(['Log loss', 'Brier score']);
const th = (h, num) => el('th', { className: num ? 'n' : '' }, h, LOWER.has(h) ? el('span', { className: 'low', textContent: 'lower is better' }) : null);

function table(rows) {
  if (!rows.length) return el('p', { className: 'muted', textContent: 'None yet.' });
  const head = el('tr', {}, ...['#', 'Model', 'Games', 'Log loss', 'Brier score', 'Faults', 'Entered'].map((h, i) => th(h, i >= 2 && i <= 5)));
  const body = rows.map((e, i) => {
    const by = Object.entries(e.by_source || {}).map(([s, v]) => `${s === 'awbw' ? 'human' : s} ${v.games}: ${f3(v.log_loss)}`).join(' · ');
    return el('tr', {},
      el('td', { textContent: e.games ? String(i + 1) : '' }),
      el('td', {}, el('b', { textContent: title(e), title: e.name }), !ours(e) && e.author ? el('span', { className: 'pmeta', textContent: ` by ${e.author}` }) : null,
        el('div', { className: 'pmeta', textContent: ours(e)?.[1] ?? [kindLabel(e), e.note].filter(Boolean).join(' · ') }),
        by ? el('div', { className: 'pmeta', textContent: by }) : null,
        e.error ? el('div', { className: 'err', textContent: e.error }) : null),
      el('td', { className: 'n', textContent: String(e.games ?? 0) }),
      el('td', { className: 'n' }, f3(e.log_loss), e.log_loss_se != null ? el('span', { className: 'se', textContent: ` ± ${f3(e.log_loss_se)}` }) : null),
      el('td', { className: 'n', textContent: f3(e.brier) }),
      el('td', { className: 'n', textContent: String(e.faults ?? 0) }),
      el('td', { textContent: day(e.submitted), title: e.sha256 ? `sha256 ${e.sha256}` : '' }));
  });
  return el('table', { className: 't' }, el('thead', {}, head), el('tbody', {}, ...body));
}

function calibration(e) {
  const box = el('div', { className: 'chart' }, el('h4', { textContent: title(e) }), el('p', { className: 'muted', style: 'margin:0 0 6px;font-size:.78rem', textContent: `${e.games.toLocaleString()} games · log loss ${f3(e.log_loss)}` }));
  const pts = (e?.calibration || []).filter((b) => b.predicted != null && b.weight >= 10);   // fewer than 10 games' worth is mostly luck
  const W = 320, H = 300, L = 36, B = 30, T = 8, R = 8;
  const x = (p) => L + p * (W - L - R), y = (p) => H - B - p * (H - B - T);
  const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `${title(e)}: predicted chance against how often those sides won` });
  for (const g of [0, 0.25, 0.5, 0.75, 1]) {
    s.append(svg('line', { x1: L, x2: W - R, y1: y(g), y2: y(g), class: 'grid' }));
    s.append(Object.assign(svg('text', { x: L - 6, y: y(g) + 4, 'text-anchor': 'end' }), { textContent: `${g * 100}%` }));
    s.append(Object.assign(svg('text', { x: x(g), y: H - B + 16, 'text-anchor': 'middle' }), { textContent: `${g * 100}%` }));
  }
  s.append(Object.assign(svg('text', { x: (L + W - R) / 2, y: H - 2, 'text-anchor': 'middle' }), { textContent: 'said' }));
  s.append(svg('line', { x1: x(0), y1: y(0), x2: x(1), y2: y(1), stroke: 'var(--muted)', 'stroke-width': 1, 'stroke-dasharray': '4 4' }));
  if (pts.length) {
    s.append(svg('polyline', { points: pts.map((b) => `${x(b.predicted)},${y(b.observed)}`).join(' '), fill: 'none', stroke: 'var(--accent, #3b6fd4)', 'stroke-width': 2 }));
    const maxw = Math.max(...pts.map((b) => b.weight));
    const tip = el('div', { className: 'tip', hidden: true });
    for (const b of pts) {
      const c = svg('circle', { cx: x(b.predicted), cy: y(b.observed), r: 4 + 4 * Math.sqrt(b.weight / maxw), fill: 'var(--accent, #3b6fd4)', stroke: 'var(--panel)', 'stroke-width': 2 });
      const hit = svg('circle', { cx: x(b.predicted), cy: y(b.observed), r: 14, fill: 'transparent' });
      hit.onmouseenter = () => { tip.hidden = false; tip.textContent = `said ${(b.predicted * 100).toFixed(0)}% · won ${(b.observed * 100).toFixed(0)}% · ${b.weight.toFixed(1)} games' worth`; tip.style.left = `${(x(b.predicted) / W) * 100}%`; tip.style.top = `${(y(b.observed) / H) * 100}%`; };
      hit.onmouseleave = () => { tip.hidden = true; };
      s.append(c, hit);
    }
    box.append(s, tip);
  } else {
    box.append(s);
  }
  return box;
}

function draw() {
  const ents = RES.entrants || [];
  const ranked = ents.filter((e) => e.ranked).sort((a, b) => a.log_loss - b.log_loss);
  const rest = ents.filter((e) => !e.ranked).sort((a, b) => (a.kind === 'entry') - (b.kind === 'entry') || (a.log_loss ?? 9) - (b.log_loss ?? 9));
  // With no ranked entry yet, the baselines and exhibition entries are the scoreboard.
  $('rankedsec').hidden = !ranked.length;
  $('exhibhead').textContent = ranked.length ? 'Reference and exhibition (not ranked)' : 'Scoreboard';
  $('ranked').replaceChildren(table(ranked));
  $('exhib').replaceChildren(table(rest));
  // One chart each, best score first. The coin flip has only one answer, so there's nothing to chart.
  $('charts').replaceChildren(...[...ranked, ...rest].filter((e) => e.games && e.name !== 'uniform').map(calibration));
  $('mingames').textContent = RES.config?.min_games ?? 50;
  const g = RES.games || [];
  const human = g.filter((x) => x.source === 'awbw').length, arena = g.length - human;
  $('stamp').textContent = RES.generated ? `Updated ${new Date(RES.generated).toLocaleString()} · ${g.length} games scored (${human} human, ${arena} Arena)` +
    (RES.config?.public_dataset_snapshot ? ` · human games count once they end after ${RES.config.public_dataset_snapshot}, the public replay dataset's newest game` : '') : 'Not scored yet.';
  const recent = g.filter((x) => x.source === 'awbw').slice(-12).reverse();
  $('gamesline').replaceChildren(`${human} human games and ${arena} Arena games. Latest human games: `,
    ...recent.flatMap((x, i) => [i ? ', ' : '', el('a', { href: x.link, textContent: `#${x.id}`, rel: 'noopener' })]), recent.length ? '. Every id is in results.json.' : '');
}

function backtest() {
  const bt = RES.backtest;
  if (!bt) return;
  $('backtest').hidden = false;
  $('btnote').textContent = `${bt.note} ${bt.games.length} games.`;
  const rows = (bt.entrants || []).map((e) => ({ e, h: (e.by_source || {}).awbw })).filter((r) => r.h && r.h.games)
    .sort((a, b) => a.h.log_loss - b.h.log_loss);
  const head = el('tr', {}, ...['Model', 'Games', 'Log loss', 'Brier score'].map((h, i) => th(h, i > 0)));
  $('bttable').replaceChildren(el('table', { className: 't' }, el('thead', {}, head), el('tbody', {}, ...rows.map(({ e, h }) => el('tr', {},
    el('td', {}, el('b', { textContent: title(e), title: e.name })),
    el('td', { className: 'n', textContent: String(h.games) }),
    el('td', { className: 'n' }, f3(h.log_loss), el('span', { className: 'se', textContent: ` ± ${f3(h.log_loss_se)}` })),
    el('td', { className: 'n' }, f3(h.brier), el('span', { className: 'se', textContent: ` ± ${f3(h.brier_se)}` })))))));
}

async function upload() {
  const box = $('upload');
  const { d: me } = await getJSON(`${API}/me`);
  const back = encodeURIComponent('/predict');
  if (!me.signin_ready) { box.replaceChildren(el('p', { className: 'muted', textContent: 'Uploads open soon. Pull requests work now.' })); return; }
  if (!me.user) { box.replaceChildren(el('a', { className: 'btn go', href: `/auth/twitch/start?back=${back}`, textContent: 'Sign in with Twitch to upload' })); return; }
  const msg = el('div');
  const form = el('form', { className: 'up' },
    el('label', {}, 'Name', el('input', { name: 'name', required: true, pattern: '[a-z0-9][a-z0-9_-]{1,31}', placeholder: 'my-model' })),
    el('label', {}, 'One line about it', el('input', { name: 'note', maxLength: 140, size: 34 })),
    el('label', {}, 'model.wasm', el('input', { name: 'file', type: 'file', accept: '.wasm', required: true })),
    el('button', { className: 'btn go', type: 'submit', textContent: 'Enter it' }));
  form.onsubmit = async (ev) => {
    ev.preventDefault();
    const file = form.file.files[0]; if (!file) return;
    const q = new URLSearchParams({ name: form.name.value, note: form.note.value });
    const r = await getJSON(`${API}/submit?${q}`, { method: 'POST', body: await file.arrayBuffer(), headers: { 'Content-Type': 'application/wasm' } });
    msg.replaceChildren(r.ok ? el('p', { className: 'ok', textContent: `Entered ${r.d.name} at ${r.d.submitted} (sha256 ${r.d.sha256.slice(0, 16)}…). Games that finish from now on count; scores update nightly.` })
      : el('p', { className: 'err', textContent: r.d.error || `Upload failed (${r.status}).` }));
    if (r.ok) upload();
  };
  const mine = (me.uploads || []).map((e) => el('li', { textContent: `${e.name}, entered ${e.submitted}, sha256 ${e.sha256.slice(0, 16)}…` }));
  box.replaceChildren(el('p', { className: 'muted', textContent: `Signed in as ${me.user.login}. ${me.left_today} uploads left today.` }), form, msg, mine.length ? el('ul', { className: 'rules' }, ...mine) : null);
}

(async () => {
  const { d } = await getJSON(`${API}/results.json`);
  RES = d; draw(); backtest();
  upload();
})();
