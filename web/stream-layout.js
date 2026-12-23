// The stream's phone view: ?stream=1&layout=vertical, 1080x1920 (9:16), on the Arena and on a
// Battleground segment. The same page, overlay and drawing code as the 1280x720 view; only the layout
// differs (lab.css, html.stream.vertical): the header (the link to watch and the mode) on top, the board
// large under it, then the seats, odds, the desk's picks and the newest commentary line, all in big type.
// This module moves the header above the board and keeps the commentary line (commentary.js's lab:said).
// A vertical page is a follower: it never tells the relay what the stream shows (bg-stream.js), so the
// 1280x720 page stays the one source of the stream's mode. Pure parts are tested in tests/stream-layout.test.mjs.
export const layoutOf = (search) => (new URLSearchParams(search).get('layout') === 'vertical' ? 'vertical' : 'wide');

// The commentary line as shown: the speaker (a CO, or the caster) and the text, trimmed to a phone's
// few lines. null for nothing worth showing.
export function lineView(l, max = 220) {
  const text = String(l?.text ?? '').replace(/\s+/g, ' ').trim();
  if (!text) return null;
  return { who: l.co ? String(l.co) : 'Commentary', text: text.length > max ? text.slice(0, max - 1).replace(/\s+\S*$/, '') + '…' : text };
}

if (typeof document !== 'undefined' && document.documentElement.classList.contains('stream') && layoutOf(location.search) === 'vertical') {
  const $ = (id) => document.getElementById(id);
  const root = document.documentElement;
  root.classList.add('vertical');
  const setup = () => {
    const sx = $('sx'), stage = $('stage');
    if (!sx || !stage || $('sx-head')) return;
    const head = document.createElement('div');
    head.id = 'sx-head'; head.className = 'sx-head';
    for (const el of [sx.querySelector('.sx-top'), sx.querySelector('.sx-map'), sx.querySelector('.sx-mode')]) if (el) head.appendChild(el);
    stage.before(head);
    let line = $('sx-line');
    if (!line) { line = document.createElement('section'); line.id = 'sx-line'; line.className = 'sx-line'; line.hidden = true; const cta = sx.querySelector('.sx-cta'); if (cta) cta.before(line); else sx.appendChild(line); }
    addEventListener('lab:said', (e) => {
      const v = lineView(e.detail?.line);
      if (!v) return;
      line.style.setProperty('--army', e.detail.color || 'var(--accent)');
      line.innerHTML = '';
      const who = document.createElement('small'), p = document.createElement('p');
      who.textContent = v.who; p.textContent = v.text;
      line.append(who, p);
      line.hidden = false;
      dispatchEvent(new CustomEvent('stream:refit'));   // the panel is taller now: the page refits it (arena-market.js, bg-stream.js)
    });
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setup); else setup();
}
