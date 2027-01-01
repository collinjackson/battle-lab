// The simple markdown in an author's notes (server/version_notes.py): bold, italic, `code`, links and short bullet lists. It's other people's text: every part becomes
// an element or a text node, never HTML, and only an https address becomes a link. Anything else stays as it was typed.
const INLINE = /\\([\\`*_[\]()-])|`([^`]+)`|\[((?:\\.|[^[\]\\])+)\]\(((?:[^\s()]|\([^\s()]*\))+)\)|\*\*(?=\S)((?:\\.|[^\\])*?[^\s\\])\*\*(?!\*)|(?<![\p{L}\p{N}_*])([*_])(?=[^\s*_])((?:\\.|[^\\])*?[^\s\\])\6(?![\p{L}\p{N}_*])/u;

/** The address to link to, or '': https only, and no name or password in it, which could pass for a site's. */
export function address(text) {
  try { const u = new URL(text); return /^https:\/\//i.test(text) && u.protocol === 'https:' && !u.username && !u.password ? u.href : ''; } catch { return ''; }
}
/** One line: [text | {is: 'strong' | 'em' | 'code' | 'a', kids | text, href}]. linked: it is a link's text, where no other link goes. */
export function inline(text, linked = false) {
  const out = [], say = (t) => { if (!t) return; if (typeof out.at(-1) === 'string') out[out.length - 1] += t; else out.push(t); };
  for (let m; (m = INLINE.exec(text)); text = text.slice(m.index + m[0].length)) {
    say(text.slice(0, m.index));
    const href = m[4] && !linked ? address(m[4]) : '';
    if (m[1]) say(m[1]);
    else if (m[2]) out.push({ is: 'code', text: m[2] });
    else if (m[3]) { if (href) out.push({ is: 'a', href, kids: inline(m[3], true) }); else say(m[0]); }
    else out.push({ is: m[5] ? 'strong' : 'em', kids: inline(m[5] ?? m[7], linked) });
  }
  say(text);
  return out;
}
/** All of it: [{is: 'p' | 'ul', lines: [inline()]}]. An empty line starts another paragraph. */
export function blocks(text) {
  const out = [];
  let gap = true;
  for (const line of String(text).split('\n')) {
    const item = /^\s*[-*]\s+(\S.*)$/.exec(line), is = item ? 'ul' : 'p';
    if (!line.trim()) { gap = true; continue; }
    if (gap || out.at(-1).is !== is) out.push({ is, lines: [] });
    out.at(-1).lines.push(inline(item ? item[1] : line));
    gap = false;
  }
  return out;
}

const make = (tag, kids, props = {}) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const node = (x) => (typeof x === 'string' ? x : x.is === 'code' ? make('code', [x.text]) : x.is === 'a' ? make('a', x.kids.map(node), { href: x.href, title: x.href, target: '_blank', rel: 'nofollow ugc noopener' }) : make(x.is, x.kids.map(node)));
/** The elements for a page. */
export const markdown = (text) => blocks(text).map(({ is, lines }) => (is === 'ul' ? make('ul', lines.map((l) => make('li', l.map(node)))) : make('p', lines.flatMap((l, i) => [...(i ? [document.createElement('br')] : []), ...l.map(node)]))));
