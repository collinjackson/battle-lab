// The campaign's verified day-count leaderboard, page side (server/campaign_board.py): the top
// list (as HTML, names escaped), the fetch of it, and the submit of a won run. The relay replays
// the run with libaw and keeps it only if it's a win on the claimed day; nothing but a nickname
// the player chooses is sent besides the run itself. No accounts, no cookies.
export const NICK_KEY = 'battle-lab-nick';
export const NAME_MAX = 20;

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const base = (relay, origin) => (relay || origin || '').replace(/\/$/, '');

/** The table of `entries` ([{rank, name, day, id}]); `you`: the id of the player's own row. */
export function boardHTML(entries, { you = null } = {}) {
  if (!entries?.length) return '<p class="lb-empty">No verified wins yet. Be the first.</p>';
  const rows = entries.map((e) => `<tr${e.id === you ? ' class="you"' : ''}><td class="rk">${esc(e.rank)}</td><td class="nm">${esc(e.name)}</td><td class="dy">day ${esc(e.day)}</td></tr>`).join('');
  return `<table class="lb"><thead><tr><th>#</th><th>Commander</th><th>Won</th></tr></thead><tbody>${rows}</tbody></table>`;
}

/** The top of a mission's board, or null when the relay can't be reached. */
export async function fetchBoard(relay, origin, mission = 'hard-rain') {
  try {
    const r = await fetch(`${base(relay, origin)}/campaign/board.json?mission=${encodeURIComponent(mission)}`, { cache: 'no-store' });
    if (!r.ok) return null;
    return (await r.json()).entries ?? [];
  } catch { return null; }
}

/** Submits a won run ({mission, log}, from the engine's run record) with its day and an optional
 *  nickname; {ok, rank, id, name} or {ok: false, error}. */
export async function submitRun(relay, origin, { run, day, name = '' }) {
  try {
    // text/plain: a simple request (no preflight), as the other beacons.
    const r = await fetch(`${base(relay, origin)}/campaign/run`, { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: JSON.stringify({ run, day, name }) });
    return await r.json().catch(() => ({ ok: false, error: `the relay answered ${r.status}` }));
  } catch { return { ok: false, error: 'the leaderboard can’t be reached right now' }; }
}

/** The leaderboard's style (shared by the end card and the page). */
export const BOARD_CSS = `
.lb { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; margin: 6px 0; }
.lb th { text-align: left; color: var(--muted); font-weight: 600; border-bottom: 1px solid var(--line); padding: 2px 6px; }
.lb td { padding: 2px 6px; border-bottom: 1px solid color-mix(in srgb, var(--line) 60%, transparent); }
.lb .rk { width: 2em; color: var(--muted); } .lb .dy { text-align: right; white-space: nowrap; }
.lb tr.you td { font-weight: 700; background: color-mix(in srgb, #ffd34d 28%, transparent); }
.lb-empty { color: var(--muted); font-size: 13px; margin: 6px 0; }
.lb-form { display: flex; gap: 6px; margin: 8px 0 4px; }
.lb-form input { flex: 1; min-width: 0; padding: 6px 8px; border-radius: 8px; border: 1px solid var(--line); background: var(--bg); color: inherit; font: inherit; }
.lb-note { font-size: 12px; color: var(--muted); margin: 4px 0; }
/* Fingers: a field that doesn't make iOS zoom in (16 px), and 40 px to tap. */
@media (pointer: coarse) {
  .lb-form input { font-size: 16px; min-height: 40px; }
  .lb-form button { min-height: 40px; }
  .lb-note a { display: inline-block; padding: 12px 10px; margin: -6px -10px; }
}
`;

/** Puts the leaderboard panel into the campaign's end card (`doc`: the game frame's document):
 *  a nickname field, Submit, then the top 20 with the player's row marked. `run`/`day`: the win. */
export async function offerBoard(doc, { relay, origin, run, day, mission = 'hard-rain' }) {
  const card = doc.querySelector('#p-over .card');
  if (!card || !run?.log?.length) return;
  doc.getElementById('lb-panel')?.remove();
  if (!doc.getElementById('lb-style')) { const st = doc.createElement('style'); st.id = 'lb-style'; st.textContent = BOARD_CSS + '#p-over .card { max-height: 92%; overflow: auto; max-width: min(420px, 94%); }'; doc.head.append(st); }
  const panel = doc.createElement('div');
  panel.id = 'lb-panel';
  panel.innerHTML = `<h3 style="margin:12px 0 2px">Leaderboard</h3>
<form class="lb-form"><input name="nick" maxlength="${NAME_MAX}" placeholder="Nickname (optional)" autocomplete="off" aria-label="Nickname (optional)"><button class="primary" type="submit">Submit day ${day}</button></form>
<p class="lb-note">Your run is replayed by the engine before it counts. Only the nickname you type is kept.</p>
<div class="lb-list" aria-live="polite"></div>
<p class="lb-note"><a href="/campaign/leaderboard" target="_top">Full leaderboard</a></p>`;
  card.append(panel);
  const list = panel.querySelector('.lb-list'), form = panel.querySelector('form'), note = panel.querySelector('.lb-note');
  try { form.nick.value = localStorage.getItem(NICK_KEY) ?? ''; } catch { /* private mode */ }
  const show = async (you = null) => { const top = await fetchBoard(relay, origin, mission); list.innerHTML = top ? boardHTML(top, { you }) : '<p class="lb-empty">The leaderboard can’t be reached right now.</p>'; };
  show();
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = form.querySelector('button'), name = form.nick.value.trim();
    try { localStorage.setItem(NICK_KEY, name); } catch { /* private mode */ }
    btn.disabled = true; note.textContent = 'Replaying your run…';
    const r = await submitRun(relay, origin, { run, day, name });
    if (r.ok) {
      note.textContent = `Verified: day ${r.day}, rank ${r.rank ?? '–'}${r.name === 'anonymous' && name && name.toLowerCase() !== 'anonymous' ? ' (as anonymous)' : ''}.`;
      form.remove();
      await show(r.id);
    } else {
      note.textContent = r.error ?? 'Not accepted.';
      // A run that can never be accepted (already there, or played before the rules changed): no retry.
      if (r.stale || /already/.test(r.error ?? '')) form.remove(); else btn.disabled = false;
    }
  });
}
