// Recaps: a tab beside Commentary on both pages listing finished games' recap Shorts (made by the
// relay when a game ends; server/recaps.py), newest first, filtered to Battleground, Arena or all.
// Each plays inline and links to the game (AWBW for Battleground). A play is counted once, the
// first time a video starts on this page view: no cookies, nothing stored about the viewer.
import { matchup, roster, replayHref } from './recap-text.js';
import { hydrateMaps } from './map-credit.js';
const RELAY = window.BATTLE_LAB_RELAY ?? '';
const $ = (id) => document.getElementById(id);
const page = document.body.dataset.page === 'exhibition' ? 'arena' : 'battleground';
const panes = $('panes') ?? $('xpanes');
const tabs = panes?.querySelector('.tabs');

const css = document.createElement('style');
css.textContent = `
#recaps .rc-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 12px; margin-top: 4px; }
#recaps .rc { min-width: 0; }
#recaps .rc video { display: block; width: 100%; aspect-ratio: 9 / 16; background: #10141c; border-radius: 8px; object-fit: cover; }
#recaps .rc a.pic { display: block; aspect-ratio: 9 / 16; background: #10141c; border-radius: 8px; overflow: hidden; }
#recaps .rc a.pic img { display: block; width: 100%; height: 100%; object-fit: contain; image-rendering: pixelated; }
#recaps .rc b { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; margin-top: 6px; font-size: 13px; line-height: 1.3; overflow-wrap: anywhere; }
#recaps .rc small { display: block; color: var(--muted); font-size: 12px; line-height: 1.35; }
#recaps .rc .res { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; color: var(--ink); font-weight: 600; }
#recaps .rc a { font-size: 12px; }
#recaps .rc .k { display: inline-block; font-size: 11px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; color: var(--muted); }
#recaps .rc-empty { color: var(--muted); font-size: 13px; }
`;
document.head.append(css);

const tab = document.createElement('button');
tab.setAttribute('role', 'tab'); tab.id = 'rt-recaps'; tab.setAttribute('aria-selected', 'false'); tab.textContent = 'Recaps'; tab.title = 'Recaps'; tab.setAttribute('aria-label', 'Recaps');
const pane = document.createElement('div');
pane.className = 'pane'; pane.id = 'recaps'; pane.hidden = true;
pane.innerHTML = `<div class="seg" role="group" aria-label="Which games">
  <button data-k="" aria-pressed="false">All</button><button data-k="battleground" aria-pressed="false">Battleground</button><button data-k="arena" aria-pressed="false">🤖 Arena</button></div>
  <div class="rc-list" id="rc-list"></div><p class="rc-empty" id="rc-empty" hidden></p>
  <p class="credit" style="margin:12px 0 0">Feedback? <a href="mailto:battle-lab@googlegroups.com">battle-lab@googlegroups.com</a></p>`;
if (tabs) { tabs.append(tab); panes.append(pane); }

let kind = page, doc = null, open = false;
const played = new Set();
for (const b of pane.querySelectorAll('.seg button')) {
  b.setAttribute('aria-pressed', String(b.dataset.k === kind));
  b.onclick = () => { kind = b.dataset.k; for (const x of pane.querySelectorAll('.seg button')) x.setAttribute('aria-pressed', String(x === b)); render(); };
}
// Another tab: the page's own code shows its pane; this one steps aside.
tabs?.addEventListener('click', (e) => {
  const t = e.target.closest('[role=tab]');
  if (!t || t === tab) return;
  tab.setAttribute('aria-selected', 'false'); pane.hidden = true; open = false;
  for (const v of pane.querySelectorAll('video')) v.pause();
}, true);
tab.onclick = () => {
  for (const t of tabs.querySelectorAll('[role=tab]')) t.setAttribute('aria-selected', String(t === tab));
  for (const p of panes.querySelectorAll(':scope > .pane')) p.hidden = p !== pane;
  open = true; load();
};

const fmtDay = (iso) => { try { return new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }); } catch { return ''; } };
const mapSpan = (name, id, credit) => {
  const s = document.createElement('span'); s.dataset.map = name; if (id) s.dataset.mapId = id; s.textContent = name;
  if (credit?.text && credit.url) s.dataset.credit = JSON.stringify(credit);   // a generated map (map-credit.js)
  return s;
};
function el(tag, props = {}, ...kids) { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter(Boolean)); return e; }

// A game listed without a Short (still being made, or it couldn't be): its map, linking to the replay.
function noShort(r) {
  const a = el('a', { className: 'pic', href: r.replay ? replayHref(r) : '#', target: '_blank', rel: 'noopener', title: 'Watch the replay' });
  const im = el('img', { src: `${RELAY}/recap-preview/${r.id}.png`, loading: 'lazy', alt: `Map${r.map ? ` of ${r.map}` : ''} at the start of the game` });
  im.onerror = () => im.remove();
  a.append(im);
  return a;
}

function render() {
  const list = $('rc-list'), rows = (doc?.recaps ?? []).filter((r) => !kind || r.kind === kind);
  list.replaceChildren();
  $('rc-empty').hidden = rows.length > 0;
  const waiting = (doc?.pending ?? []).filter((p) => !kind || p.kind === kind).length;
  $('rc-empty').textContent = doc ? (waiting ? `A recap is being made (${waiting} waiting). Check back in a few minutes.` : 'No recaps yet: the first comes when the next game ends.') : 'Loading…';
  for (const r of rows) {
    const v = r.url ? el('video', { controls: true, preload: 'none', playsInline: true, poster: r.poster ?? '', src: r.url }) : noShort(r);
    if (r.url) v.setAttribute('playsinline', '');
    if (r.url) v.addEventListener('play', () => {
      if (played.has(r.id)) return;
      played.add(r.id);
      fetch(`${RELAY}/recap-play.json?id=${encodeURIComponent(r.id)}`, { method: 'POST', keepalive: true, credentials: 'omit' }).catch(() => {});
    });
    // The whole game on Battle Lab's replay page, where there is one; a Battleground game also on AWBW.
    const replay = r.replay ? el('a', { href: replayHref(r), target: '_blank', rel: 'noopener', textContent: 'Replay ↗', title: 'Every turn of the game: scrub to any moment' }) : null;
    const awbw = r.kind === 'battleground'
      ? el('a', { href: r.link ?? `https://awbw.amarriner.com/game.php?games_id=${r.game}`, target: '_blank', rel: 'noopener', textContent: 'Game on AWBW ↗' }) : null;
    const link = replay && awbw ? el('span', {}, replay, ' · ', awbw) : replay ?? awbw;
    const rest = [r.days ? `day ${r.days}` : '', fmtDay(r.finished)].filter(Boolean).join(' · ');
    list.append(el('article', { className: 'rc' }, v,
      el('span', { className: 'k', textContent: r.playtest ? 'Playtest' : r.kind === 'arena' ? '🤖 Arena' : 'Battleground' }),
      el('b', { textContent: matchup(r), title: roster(r) }),
      // No result here: it would spoil the recap (Collin, 2026-12-02). The video and the replay's last turn show it.
      el('small', {}, ...(r.map ? [mapSpan(r.map, null, r.map_credit), rest ? ' · ' : ''] : []), rest),
      el('small', {}, link, r.plays ? `${link ? ' · ' : ''}▶ ${r.plays}` : '')));
  }
  hydrateMaps(RELAY, list);
}

async function load() {
  try { doc = await (await fetch(`${RELAY}/recaps.json`, { cache: 'no-store' })).json(); } catch { doc = doc ?? { recaps: [] }; }
  render();
}
setInterval(() => { if (open && !document.hidden) load(); }, 120000);
