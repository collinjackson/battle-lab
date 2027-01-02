// Reads a Twitch channel's chat for "Chat plays" (docs/chat-plays.md): anonymously, with no account, and it can't write. No DOM.
const HOST = 'wss://irc-ws.chat.twitch.tv:443';

/** One IRC line: {ping}, {name, text} for a chat line, {cmd} for the rest. */
export function parse(raw) {
  const m = /^(?:@\S+ )?(?::(\S+) )?([A-Z]+|\d{3})(?: (.*))?$/s.exec(raw);
  if (!m) return {};
  const [, from, cmd, rest = ''] = m;
  if (cmd === 'PING') return { ping: rest };
  if (cmd !== 'PRIVMSG') return { cmd };
  const name = /^([a-z0-9_]{1,25})!/i.exec(from ?? '')?.[1], text = /^#\S+ :(.*)$/s.exec(rest)?.[1];
  return name && text != null ? { name, text: text.replace(/^\x01ACTION (.*)\x01$/s, '$1') } : { cmd };
}

/** Joins the channel and keeps at it. onLine({name, text}), onState(connected). Returns stop(). */
export function listen(channel, { onLine, onState = () => {}, Socket = globalThis.WebSocket, host = HOST, silent = 90, wait = 1 }) {
  let ws = null, tries = 0, timer = null, heard = 0, asked = false, stopped = false;
  const again = () => {
    clearInterval(timer); timer = null;
    if (ws) { ws.onopen = ws.onmessage = ws.onclose = ws.onerror = null; try { ws.close(); } catch { /* gone already */ } ws = null; }
    onState(false);
    if (!stopped) setTimeout(open, 1000 * Math.min(30, wait * 2 ** tries++) * (0.75 + Math.random() / 2));
  };
  function open() {
    if (stopped) return;
    try { ws = new Socket(host); } catch { return again(); }
    heard = Date.now(); asked = false;
    ws.onopen = () => { ws.send('PASS SCHMOOPIIE'); ws.send(`NICK justinfan${10000 + Math.floor(Math.random() * 80000)}`); ws.send(`JOIN #${channel}`); };
    ws.onmessage = ({ data }) => {
      heard = Date.now(); asked = false;
      for (const raw of String(data).split('\r\n')) {
        if (!raw) continue;
        const m = parse(raw);
        if (m.ping != null) ws?.send(`PONG ${m.ping}`);
        else if (m.text != null) onLine(m);
        else if (m.cmd === '366') { tries = 0; onState(true); }   // the channel's names: it has joined
        else if (m.cmd === 'RECONNECT') return again();
      }
    };
    ws.onclose = ws.onerror = again;
    // A connection that died without a word: ask after `silent` seconds without anything, and start over when no answer comes.
    timer = setInterval(() => {
      const quiet = (Date.now() - heard) / 1000;
      if (quiet > silent + 10) again(); else if (quiet > silent && !asked && ws.readyState === 1) { asked = true; ws.send('PING :battlelab'); }
    }, 1000);
  }
  open();
  return () => { stopped = true; again(); };
}

// Slurs and sexual terms, in rot13 so that the list isn't a wall of them: inside a name, and as a whole word of one (as server/campaign_board.py's).
const rot = (s) => s.replace(/[a-z]/g, (c) => String.fromCharCode((c.charCodeAt(0) - 84) % 26 + 97)).split(' ');
const STEMS = rot('avtt snttbg ergneq xvxr puvax tbbx genaal jrgonpx ornare juber fyhg phag chffl cravf intvan qvyqb oybjwbo unaqwbo phzfubg cbea encvfg wvmm obare shpx fuvg zbgures pbpxfhpx uvgyre trabpvq puvyqzbyrfg evzwbo betnfz rebgvp znfgheo');
const WORDS = new Set(rot('frk frkl phz gvg gvgf nff nefr qvpx pbpx nany nahf snt sntf qlxr pbba cnxv anmv encr encrq encrf ubeal ahqr ahqrf anxrq phzzvat fcvp crqb cnrqb'));
const LEET = { 0: 'o', 1: 'i', 3: 'e', 4: 'a', 5: 's', 7: 't', 8: 'b' };
/** A name as the screen shows it: Twitch's login, or "a viewer" for one that the screen shouldn't show. */
export function shownName(login) {
  const s = String(login).toLowerCase().replace(/[^a-z0-9_]/g, '').slice(0, 25);
  for (const form of [s, s.replace(/[0-9]/g, (d) => LEET[d] ?? '')]) {
    const letters = form.replace(/[^a-z]/g, ''), squeezed = letters.replace(/(.)\1+/g, '$1');
    if (STEMS.some((t) => letters.includes(t) || squeezed.includes(t)) || WORDS.has(letters) || WORDS.has(squeezed) || form.split(/[^a-z]+/).some((w) => WORDS.has(w))) return 'a viewer';
  }
  return s || 'a viewer';
}
