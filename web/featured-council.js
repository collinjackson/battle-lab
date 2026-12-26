// The stream's council look (featured-stream.js): the full screen while the council debates and votes, and the banner under
// the map. Its pure parts; tested in tests/featured-council.test.mjs. The motion is a proposal of the relay's law book
// (server/council.py) with a "session". Bots wrote all of the text: esc() every bit of it.
import { shares, weightSays, tallySays, kindOf } from './laws-core.js';
import { readMs } from './featured-core.js';

export const SETTLE_MS = 20000;     // the board still for this long before the council takes the screen
export const STALE_MS = 180000;     // no word of the debate for this long (a speech can take a minute and a half): back to the map
export const RESULT_MS = 25000;     // a result stays this long
export const LATE_MS = 90000;       // a result older than this isn't shown any more
export const VOTE_MS = 6000;        // the vote, at least

// Whether anything is, or is about to be, moving on the board. A bot whose turn it is moves at once; a person may take hours.
// b: {playing: a live turn is being shown, movedAt: when the board or whose turn it is last changed, botToMove, over}
export const moving = (b, now) => !!(b.over || b.playing || b.botToMove || now - b.movedAt < SETTLE_MS);

// The game's day: the board's, or the next one while the first seats of a round are to move and their turn isn't in yet.
export function gameDay(doc) {
  const w = doc?.exhibition?.awbw?.waiting?.pid, order = (pid) => (doc?.start?.players ?? []).find((p) => String(p.id) === String(pid))?.order;
  const a = order(doc?.player), b = order(w);
  return doc?.day == null ? null : a != null && b != null && b < a ? doc.day + 1 : doc.day;
}

// A chat line said in a debate has its motion's title before it; the look shows the title elsewhere.
export const bare = (text, title) => (title && text.startsWith(`"${title}": `) ? text.slice(title.length + 4) : text);
const CHAT = { motion: 'moves', second: 'seconds it', for: 'for', against: 'against', change: 'offers a change', taken: 'accepts the change', kept: 'keeps the motion as it was', call: 'calls the vote' };
export const chatRole = (tag) => (Object.hasOwn(CHAT, tag ?? '') ? CHAT[tag] : '');

// A speaker and what they do, before their words: "Max, against:", "Max seconds it:".
const lead = (name, role) => `${name}${role === 'for' || role === 'against' ? ',' : ''} ${role}:`;

// What each speech of a debate is: [{pid, name, co, seq, text, role, tag, tone}]. role goes after the name, tag on the list.
export function speeches(p) {
  const s = p.session ?? {}, a = s.amendment;
  let offered = false, answered = false;
  return (s.debate ?? []).map((x, i) => {
    const is = (q) => q && String(q.pid) === String(x.pid);
    const as = (role, tag, tone = '') => ({ ...x, role, tag, tone });
    if (i === 0 && is(s.seconded_by)) return as('seconds it', 'Second', 'for');
    if (x.side) return x.side === 'for' ? as('for', 'For', 'for') : as('against', 'Against', 'against');
    if (a && !offered && is(a.by)) { offered = true; return as('offers a change', 'Change'); }
    if (a && !answered && is(p.by) && a.accepted != null) { answered = true; return a.accepted ? as('accepts the change', 'Accepts') : as('keeps the motion as it was', 'Declines'); }
    return as('calls the vote', 'Calls the vote');
  });
}
// The full screen's scenes for a motion, in order: its mover, each speech, the vote, the result. words: the mover's own (from
// the chat), as the book has only the motion. ms: how long a scene stays at least.
export function scenes(p, words) {
  const s = p.session, out = [{ key: 'motion', kind: 'speech', who: p.by, role: 'moves', text: words || '', tag: 'Moved it' }];
  speeches(p).forEach((x, i) => out.push({ key: `s${x.seq ?? i}`, kind: 'speech', who: x, role: x.role, text: x.text, tag: x.tag }));
  if (s.stage === 'vote' || s.ended === 'vote') out.push({ key: 'vote', kind: 'vote' });
  if (s.stage === 'closed') out.push({ key: 'result', kind: 'result' });
  return out.map((x) => ({ ...x, ms: x.kind === 'vote' ? VOTE_MS : x.kind === 'result' ? RESULT_MS : Math.max(8000, readMs(x.text || p.text)) }));
}
// The scene to show next: the one after `key` once it has had its time, skipping ahead when more than one waits. at: since when.
export function nextScene(list, key, at, now) {
  const i = list.findIndex((x) => x.key === key), last = list.length - 1;
  if (i < 0) return list[last]?.kind === 'result' && list[last - 1]?.kind === 'vote' ? list[last - 1] : list[last];   // coming in: the newest, but a vote before its result
  return i === last || now - at < list[i].ms ? list[i] : list[Math.max(i + 1, last - 1)];
}

// Whether the council has the screen. t: {p, heardAt (the last news of it), closedAt, resultAt (when the result came up)}
export function onScreen(t, board, now) {
  if (!t?.p?.session || moving(board, now)) return false;
  if (t.p.session.stage !== 'closed') return now - t.heardAt < STALE_MS;
  return t.resultAt ? now - t.resultAt < RESULT_MS : now - t.closedAt < LATE_MS;
}

// ---------- the pictures ----------
// ctx: {esc, pic (a CO's portrait or null), army (a seat's color), voters: [{pid, name, co}] the bots still in}
const face = (w, c, cls) => {
  const src = w && c.pic(w.co ?? w.name);
  return `<span class="face ${cls}" style="--c:${w ? c.army(w.pid) : '#1f5da8'}">${src ? `<img src="${c.esc(src)}" alt="">` : w ? `<b>${c.esc([...(w.name || '?')][0])}</b>` : BALLOT}</span>`;
};
const BALLOT = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 13h18v8H3zM7 13V3h10v10M9.5 7.5l2 2 3.5-4M8 16.5h8" fill="none" stroke="#fff" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/></svg>';
export { face };

export function floorList(p, scene, c) {
  const all = speeches(p), now = scene.kind !== 'speech' ? all.length : all.findIndex((x, i) => `s${x.seq ?? i}` === scene.key) + 1;   // nobody is listed before they're heard
  const said = all.slice(0, now), s = p.session, second = s.seconded_by && !all.some((x) => x.tag === 'Second');
  const rows = [{ who: p.by, tag: 'Moved it', key: 'motion' }, ...(second ? [{ who: s.seconded_by, tag: 'Second', tone: 'for' }] : []), ...said.map((x, i) => ({ who: x, tag: x.tag, tone: x.tone, key: `s${x.seq ?? i}` }))];
  const stage = scene.kind, vote = stage === 'result' ? (p.status === 'passed' ? 'Passed' : 'Failed') : stage === 'vote' ? 'Now' : 'Later';
  const last = s.stage === 'motion' || s.ended === 'no_second' ? ['Second', scene.kind === 'result' ? 'Nobody' : 'Needed', true] : ['Vote', vote, stage !== 'speech'];
  return `<h3>On the floor</h3><div class="rows" style="--h:${Math.max(33, Math.min(59, Math.floor(372 / (rows.length + 1))))}px">` +
    rows.map((r) => `<div class="${r.key === scene.key ? 'on' : ''}">${face(r.who, c, 's')}<b>${c.esc(r.who?.name)}</b><em class="${r.tone ?? ''}">${r.tag}</em></div>`).join('') +
    `<div class="last${last[2] ? ' on' : ''}"><b>${last[0]}</b><em class="${last[1] === 'Passed' ? 'for' : last[1] === 'Failed' ? 'against' : ''}">${last[1]}</em></div></div>`;
}

const heads = (p) => (p.heads?.yes == null ? '' : `${p.heads.yes} ${p.heads.yes === 1 ? 'bot' : 'bots'} yes, ${p.heads.no} no`);
// The roll call: the share by weight, and each bot's answer as it comes. A secret one shows no bot's answer and no count until it closes.
export function rollCall(p, scene, c) {
  const done = scene.kind === 'result', secret = !p.votes, sh = shares(p), votes = new Map((p.votes ?? []).map((v) => [String(v.pid), v]));
  const list = [...(p.votes ?? []), ...c.voters.filter((v) => !votes.has(String(v.pid)))], cols = list.length > 12 ? 5 : 4;
  const by = weightSays({ ...p, heads: null });
  const top = p.yes == null ? '<div class="secret"><b>Secret ballot</b><span>The count is shown when the vote closes</span></div>'
    : `<div class="sums"><span class="y"><b>${sh ? sh[0] : 0}</b> Yes</span><span class="n">No <b>${sh ? sh[1] : 0}</b></span></div><div class="bar"><i style="width:${sh ? parseFloat(sh[0]) : 50}%"${sh ? '' : ' class="none"'}></i></div>` +
      `<p>${[by && `Share ${by}`, heads(p), !done && 'so far', secret && 'secret ballot'].filter(Boolean).join(' · ')}</p>`;
  return `<div class="roll${secret ? ' sec' : ''}"><h3>${done ? 'Result' : 'Roll call'}</h3>${done ? `<strong class="${p.status === 'passed' ? 'for' : 'against'}">${p.status === 'passed' ? 'Passed' : 'Failed'}</strong>` : ''}${top}` +
    (secret ? '' : `<div class="tiles" style="--n:${cols};--r:${Math.ceil(list.length / cols)}">${list.map((v) => { const x = votes.get(String(v.pid)); return `<div class="${x ? (x.yes ? 'y' : 'n') : 'w'}">${face(v, c, 't')}<b>${c.esc(v.name)}</b><em>${x ? (x.yes ? 'Yes' : 'No') : done ? 'No vote' : ''}</em></div>`; }).join('')}</div>`) + '</div>';
}

// What's on the yellow bar. It's a motion until its result is on the screen, whatever the book already says.
// "Motion 5: Title": what kind of motion it is, the law book says (the banner has one line).
export const titled = (p, scene) => `${kindOf(p, scene?.kind === 'result').replace(/^(Motion \d+), [^:]+:/, '$1:')}${p.title}`;
// The lower third's words for a scene: [lead, text, quoted].
export function wordsOf(p, scene, said) {
  if (scene.kind === 'speech') return scene.text ? [lead(scene.who?.name, scene.role), scene.text, true] : [`${scene.who?.name} moves:`, p.text, false];
  if (scene.kind === 'vote') return ['The motion:', p.text, false];
  if (p.session.ended === 'no_second') return ['No second.', `Nobody backs ${p.by?.name ?? 'the mover'}’s motion, so it falls without a vote.`, false];
  const law = p.status === 'passed' && p.text ? ` ${p.kind === 'law' ? 'The law' : 'The motion'}: ${p.text}` : '';
  if (said) return ['', said + law, false];
  const tie = p.yes === p.no && p.yes > 0;
  return [p.status === 'passed' ? 'Passed:' : 'Failed:', `${tallySays(p)}${weightSays({ ...p, heads: null }) ? `, ${weightSays({ ...p, heads: null })}` : ''}.${tie ? (p.status === 'passed' ? ' The chair broke the tie.' : ' A tie fails.') : ''}${law}`, false];
}
const unlinked = (t) => t.replace(/\s*\S*(?:https?:\/\/|battlelab\.tv)\S*\s*$/, '').trim(), capital = (t) => (t ? t[0].toUpperCase() + t.slice(1) : '');
// The result as the council announced it in the chat, without its title and link (both are on the screen).
export function announced(chat, p) {
  const e = [...(chat ?? [])].reverse().find((x) => x.tag === 'result' && x.text.includes(`"${p.title}"`));
  if (!e) return '';
  return capital(unlinked(e.text.replace(`"${p.title}"`, '')));
}
// The mover's own words, from the chat.
export function moverWords(chat, p) {
  const titles = [p.session?.original?.title, p.title].filter(Boolean);
  const e = [...(chat ?? [])].reverse().find((x) => x.tag === 'motion' && String(x.pid) === String(p.by?.pid) && titles.some((t) => x.text.startsWith(`"${t}": `)));
  return e ? bare(e.text, titles.find((t) => e.text.startsWith(`"${t}": `))) : '';
}

// ---------- the banner ----------
// e: the chat entry up now (or null); p: the open motion or vote; turn: {name, bot} to move; law: the newest law.
// {label, title, who (whose face), lead, text, quoted}
export function banner(e, p, turn, law) {
  if (e?.event === 'open' && !p) e = null;   // that motion is closed by now
  const say = e?.event === 'message', to = say && !e.tag ? ` to ${e.to && e.to !== 'all' ? e.to.join(', ') : 'everyone'}` : '';
  const label = p ? 'Bot Council' : !e ? 'Now' : e.event === 'message' ? (e.tag || e.pid == null ? 'Bot Council' : 'Bot talk') : { pacts: 'Pacts', betrayal: 'Broken pact' }[e.event] ?? 'Bot Council';
  const next = turn?.name ? `${turn.name} to move` : 'Between turns';
  if (e?.tag === 'result') { const m = /^"(.+)" (.+)$/.exec(unlinked(e.text)); return { label, title: m ? `${/^passes as law /.test(m[2]) ? 'Law: ' : ''}${m[1]}` : 'The council', who: null, lead: '', text: m ? capital(m[2]) : unlinked(e.text), quoted: false }; }
  if (!e) return { label, title: p ? titled(p) : next, who: p?.by ?? turn ?? null, lead: p ? 'The motion:' : law ? `Law ${law.id}:` : '', text: p ? p.text : law ? law.text : '', quoted: false };
  const who = e.pid == null ? null : { pid: e.pid, name: e.name, co: e.co ?? e.name }, name = e.name || 'The council', role = chatRole(e.tag);
  if (e.event === 'open') return { label, title: titled(p), who, lead: 'The motion:', text: p.text, quoted: false };
  if (!say || e.pid == null) return { label, title: p ? titled(p) : e.pid == null ? 'The council' : e.event === 'pacts' || e.event === 'betrayal' ? name : next, who, lead: e.pid == null || e.text.startsWith(name) ? '' : `${name}:`, text: e.text, quoted: false };
  return { label, title: p ? titled(p) : `${name}${to || ' to everyone'}`, who, lead: role ? lead(name, role) : p ? `${name}${to}:` : '', text: bare(e.text, p?.title), quoted: true };
}
