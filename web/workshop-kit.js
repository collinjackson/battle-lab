// The ways on from /bots/tutorial, at the end of the lessons' row: how to add the bot to the site, and "Work on it with Claude", which gives a folder with the
// bot and the page's own compiler, rules and games for a coding agent (workshop/kit/, docs/workshop.md).
const CRC = Uint32Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
const crc = (b) => { let c = ~0; for (const x of b) c = CRC[(c ^ x) & 255] ^ (c >>> 8); return ~c >>> 0; };

/** A zip file, uncompressed. files: {name: text}. */
export function zip(files) {
  const parts = [], index = []; let at = 0;
  const head = (size, f) => { const b = new Uint8Array(size), d = new DataView(b.buffer); f((i, x) => d.setUint16(i, x, true), (i, x) => d.setUint32(i, x, true)); return b; };
  for (const [name, text] of Object.entries(files)) {
    const n = new TextEncoder().encode(name), data = new TextEncoder().encode(text), sum = crc(data);
    // Version 2.0, UTF-8 names, stored, January 1, 1980.
    const same = (o, u16, u32) => { u16(o, 20); u16(o + 2, 0x800); u16(o + 8, 33); u32(o + 10, sum); u32(o + 14, data.length); u32(o + 18, data.length); u16(o + 22, n.length); };
    parts.push(head(30, (u16, u32) => { u32(0, 0x04034b50); same(4, u16, u32); }), n, data);
    index.push(head(46, (u16, u32) => { u32(0, 0x02014b50); u16(4, 20); same(6, u16, u32); u32(42, at); }), n);
    at += 30 + n.length + data.length;
  }
  const size = index.reduce((s, b) => s + b.length, 0), count = index.length / 2;
  const all = [...parts, ...index, head(22, (u16, u32) => { u32(0, 0x06054b50); u16(8, count); u16(10, count); u32(12, size); u32(16, at); })];
  const out = new Uint8Array(at + size + 22); let i = 0;
  for (const b of all) { out.set(b, i); i += b.length; }
  return out;
}

/** The folder's files. map: what workshop.js's mapFor gives. */
export async function folder({ code, opponent, map, site }) {
  const get = (f) => fetch(f).then((r) => { if (!r.ok) throw new Error('The folder can’t be made now. Try again later.'); return r.text(); });
  const [lab, agents, lib] = await Promise.all(['/workshop/kit/lab.mjs', '/workshop/kit/AGENTS.md', '/workshop/lib/battlelab.ts'].map(get));
  const on = String(map.on).replace(/\W/g, ''), line = "SITE = 'https://battlelab.tv', DEFAULT = ['greedy', 'skirmish']";
  if (!lab.includes(line)) throw new Error('The folder can’t be made now.');
  const set = lab.replace(line, () => `SITE = '${site}', DEFAULT = ['${opponent}', '${on}']`), d = 'battle-lab-bot/';
  return { [`${d}bot.ts`]: code, [`${d}battlelab.ts`]: lib, [`${d}lab.mjs`]: set, [`${d}AGENTS.md`]: agents, [`${d}CLAUDE.md`]: '@AGENTS.md\n', [`${d}.gitignore`]: '.lab/\nbot.wasm\n', ...(map.mapText ? { [`${d}maps/${on}.json`]: map.mapText } : {}) };
}

/** The two buttons in the row and the panel under it. p: what they need of the page (workshop.js). */
export function mountWays(at, p) {
  const { el } = p;
  const button = (id, textContent, onclick, go) => el('button', { type: 'button', className: `btn small${go ? ' go' : ''}`, id, textContent, onclick });
  const ext = (path, textContent) => el('a', { href: path, target: '_blank', rel: 'noopener', textContent });
  const say = (t) => { const s = at.querySelector('[role=status]'); if (s) s.textContent = t; };
  let open = null;

  const add = () => [el('p', { textContent: 'Battle Lab runs open-source bots from a GitHub release. You need a GitHub and a Twitch account.' }),
    el('ol', {}, el('li', {}, 'Download the compiled bot and its code. ', el('br'), button('way-wasm', 'Download .wasm', p.wasm), ' ', button('way-code', 'Download bot.ts', () => p.download('bot.ts', p.code(), 'text/plain'))),
      el('li', {}, ext('https://github.com/new', 'Make a public repository'), ' with bot.ts and a license file (GitHub can add one). Then make a release in it, with a tag such as v1 and the .wasm file attached.'),
      el('li', {}, ext('/bots/new#webassembly', 'Add your bot'), ' with the repository’s address, the tag and the file’s name. Battle Lab tests it, which takes up to 10 minutes. Then anyone can play against it, and with “Rated games” on it gets a rating.')),
    el('p', {}, ext('/bots/guide#open-source-bots-that-run-here', 'How open-source bots run here'))];

  const claude = () => {
    const [opponent, map] = p.names(), prompt = `Read AGENTS.md here and make my bot win more games against ${opponent} on ${map}.`, text = el('code', { textContent: prompt }), copy = button('copy-claude', 'Copy', async () => {
      const ok = await navigator.clipboard.writeText(prompt).then(() => true, () => false); copy.textContent = ok ? 'Copied' : 'Select the text and copy it';
    });
    const file = el('input', { type: 'file', accept: '.ts,.txt,text/plain', hidden: true });
    file.onchange = async () => { const f = file.files[0]; if (!f) return; if (f.size > 200_000) say('That file is too big to be a bot’s code.'); else { const t = await f.text(); hide(); p.open(t); } };
    return [el('p', { textContent: 'Claude Code or another coding agent can change, build and test your bot on your computer, with the same compiler, rules and games as this page.' }),
      el('ol', {}, el('li', {}, 'Download your bot’s folder and unpack it. Testing needs Node 22 or later. ', el('br'), button('folder', 'Download the folder', async () => {
        try { p.download('battle-lab-bot.zip', zip(await folder({ code: p.code(), opponent: p.opponent(), map: await p.map(), site: location.origin })), 'application/zip'); } catch (e) { say(e.message); }
      }, true)), el('li', {}, 'Start your agent in that folder and give it this: ', text, ' ', copy),
      el('li', {}, 'Bring the changed file back. This page plays it against the code that’s here now. ', el('br'), button('open-bot', 'Open bot.ts', () => file.click()), file))];
  };

  const WAYS = { add: ['Add it to Battle Lab', 'Add your bot to Battle Lab', add], claude: ['Work on it with Claude', 'Work on it with Claude', claude] };
  function draw() {
    at.hidden = !open; p.steps();
    if (!open) { at.replaceChildren(); return; }
    const status = el('p', { className: 'muted' }); status.setAttribute('role', 'status');
    at.replaceChildren(el('div', { className: 'top' }, el('h3', { textContent: WAYS[open][1] }), button('way-close', 'Close', () => hide())), ...WAYS[open][2](), status);
  }
  const hide = () => { open = null; draw(); };
  return {
    hide, show(id) { open = id; draw(); p.top(); },
    buttons: () => Object.entries(WAYS).map(([id, [textContent]]) => {
      const b = el('button', { type: 'button', id: `to-${id}`, className: id === 'claude' ? 'aside' : '', textContent, onclick: () => { open = open === id ? null : id; draw(); } });
      b.setAttribute('aria-expanded', String(open === id)); b.setAttribute('aria-controls', 'way'); return b;
    }),
  };
}
