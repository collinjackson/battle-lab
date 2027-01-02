// A player's card as the stream's side panel draws it (lab.css .sx-seat): the army's edge bar, the
// CO's portrait, name and CO, army value and unit count (the best read of a position) right-aligned, the CO meter (with "COP active" / "SCOP active"),
// then a line of stats, funds first. Shared by the stream's Arena and Battleground overlays (arena-market.js,
// bg-stream.js) and the replay page's player cards (replay.js). Pure strings, no DOM: tested in
// tests/seat-card.test.mjs.
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const gold = (n) => Math.round(n).toLocaleString();
// Gold in a few characters: 9,500, 12.5k, 119k.
export const kGold = (n) => (Math.abs(n) >= 100000 ? `${Math.round(n / 1000)}k` : Math.abs(n) >= 10000 ? `${(n / 1000).toFixed(1).replace(/\.0$/, '')}k` : gold(n));

// One star, filled to frac (0..1) from the left. Each has its own clip id (never reused on a page).
let starN = 0;
function star(size, frac, colour) {
  const id = `st${starN++}`, pts = '12,1.5 15,9 23,9 17,14 19.5,22 12,17.2 4.5,22 7,14 1,9 9,9';
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true"><defs><clipPath id="${id}"><polygon points="${pts}"/></clipPath></defs>` +
    `<polygon points="${pts}" fill="color-mix(in srgb, var(--muted) 55%, transparent)"/><rect clip-path="url(#${id})" x="0" y="0" width="${(24 * frac).toFixed(1)}" height="24" fill="${colour}"/>` +
    `<polygon points="${pts}" fill="none" stroke="rgba(0,0,0,.35)" stroke-width="1"/></svg>`;
}
// The CO meter as AWBW draws it: small stars up to the CO Power, big stars on to the Super.
// p: {coPower, coMaxPower, coMaxSpower, coPowerOn ('Y' COP, 'S' SCOP)}; stars: [COP stars, SCOP stars].
// '' when the CO has no powers or the meter isn't known.
export function meterHtml(p, stars) {
  const [cop, scop] = stars ?? [0, 0];
  const single = !cop && scop && p?.coMaxSpower;   // a CO with only a Super (Von Bolt)
  if (!single && (!cop || !p?.coMaxPower)) return '';
  const per = single ? p.coMaxSpower / scop : p.coMaxPower / cop, have = p.coPower ?? 0;
  let html = '';
  for (let i = 0; i < Math.max(scop, cop); i++) {
    const frac = Math.min(1, Math.max(0, (have - i * per) / per));
    html += star(i < cop ? 15 : 20, frac, i < cop ? '#f2b53a' : '#ff8a1f');
  }
  const on = p.coPowerOn === 'Y' ? 'COP active' : p.coPowerOn === 'S' ? 'SCOP active' : null;
  // Only a power in use gets a label: a full meter already shows in the stars.
  const label = on ? `<span class="plabel on">${on}</span>` : '';
  return `<div class="stars" title="${gold(have)}${single ? '' : ` / ${gold(p.coMaxPower)} (COP)`} / ${gold(p.coMaxSpower)} (SCOP)">${html}</div>${label}`;
}

const unitsText = (n) => `${n} unit${n === 1 ? '' : 's'}`;
// The stats line under the card's army value and unit count: "funds 11,600 · +20k/day · 21 props", each part only
// if known. Without an army value the card leads with no unit count, so it goes here.
export function statsLine(p) {
  return [p.funds != null ? `funds ${kGold(p.funds)}` : null, p.income != null ? `+${kGold(p.income)}/day` : null,
    p.armyValue == null && p.unitCount != null ? unitsText(p.unitCount) : null, p.properties != null ? `${p.properties} prop${p.properties === 1 ? '' : 's'}` : null].filter(Boolean).join(' · ');
}

// The card. s: {army (colour), on (lit: to move, or a winner), toMove (the ▶ marker), won ("Wins"),
// out (eliminated), pic (portrait URL or ''), unit (or CSS background layers, a bot's own picture: bot-picture.js's standing()), name, co, after (HTML after the CO, e.g. a turn clock),
// armyValue, unitCount (numbers, or null: left out), meter (meterHtml's; '' gives
// noPowers if set, else no meter), pct (HTML: odds), stats (text), short (text: a shorter stats line
// for tight layouts)}.
// An eliminated seat (out) shows "Eliminated" where its army value was, with no meter, odds or stats.
export function seatCard(s) {
  const army = s.out ? '<span class="sx-out">Eliminated</span>'
    : s.armyValue != null ? `<span class="sx-army" title="Army value, by HP"><small>army </small>${gold(s.armyValue)}${s.unitCount != null ? `<small> · </small>${s.unitCount}<small> ${s.unitCount === 1 ? 'unit' : 'units'}</small>` : ''}</span>` : '';
  if (s.out) s = { ...s, meter: '', noPowers: '', pct: '', stats: '', short: null };
  const meter = s.meter || (s.noPowers ? `<span class="sx-muted">${esc(s.noPowers)}</span>` : '');
  const stats = s.short != null ? `<span class="sx-long">${esc(s.stats)}</span><span class="sx-short">${esc(s.short)}</span>` : esc(s.stats ?? '');
  return `<div class="sx-seat${s.on ? ' on' : ''}${s.out ? ' out' : ''}" style="--army:${s.army ?? 'var(--muted)'}">` +
    `<span class="sx-pic"${s.unit ? ` style="background:${esc(s.unit)}"` : ''}>${s.pic && !s.unit ? `<img src="${esc(s.pic)}" alt="">` : ''}</span>` +
    `<span class="sx-pn">${s.toMove ? '<i class="sx-to" aria-label="To move">▶</i>' : ''}<b>${esc(s.name)}</b>${s.co ? `<small>${esc(s.co)}</small>` : ''}` +
    `${s.won ? '<em class="sx-won">Wins</em>' : ''}${s.after ?? ''}</span>` +
    army +
    (meter ? `<span class="sx-meter">${meter}</span>` : '') +
    (s.pct ?? '') +
    (stats ? `<span class="sx-st">${stats}</span>` : '') + '</div>';
}

// Portraits (co-portrait.js) as they load: the URL once known, '' meanwhile (or if AWBW has none);
// redraw() is called when one arrives.
export function portraitCache(portrait, redraw) {
  const pics = new Map();
  return (co) => {
    if (!co) return '';
    if (!pics.has(co)) { pics.set(co, ''); portrait(co).then((src) => { if (src) { pics.set(co, src); redraw(); } }); }
    return pics.get(co);
  };
}
