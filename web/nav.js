// The site's navigation, the same on every page. A page puts an empty
//   <nav class="pages site-nav" data-current="arena"></nav><script src="/nav.js"></script>
// in its header; this fills it in before the rest of the page is parsed (no layout shift).
// Wide screens show the sections as groups of links; a phone (720 px or less, lab.css) shows a
// menu button that opens a full-width panel with a heading per section.
// data-current names the page's link (the ids below without "nav-"); replay.js may set
// aria-current itself later (the replay page is Arena, Battleground or Spectate by its query).
(function () {
  // League is in the menu only for who may see it (the relay says so, asked once a tab); Bots is there for everyone else. What was said last is used until the answer comes.
  const MAY = 'battle-lab-league', may = () => { try { return sessionStorage.getItem(MAY); } catch { return null; } };
  const sections = (league) => [
    ['Watch', [
      ...(league ? [['league', '/league', 'League', 'Bot ratings and rated games']] : []),
      ['arena', '/arena', 'Arena', 'Featured games between bots'],
      ['bg', '/battleground', 'Battleground', 'Featured games between people, from AWBW'],
      ['spectate', '/spectate', 'Spectate', 'Any AWBW game, live or finished'],
    ]],
    ['Build', [
      ['editor', '/editor', 'Maps', 'Make AWBW maps'],
      ['playtest', '/maps/playtest', 'Playtest', 'Bots try out a map'],
      ...(league ? [] : [['bots', '/bots', 'Bots', 'Add your own bot, and manage its keys and games']]),
    ]],
    ['Read', [
      ['news', '/news', 'News', "What's new on Battle Lab"],
    ]],
  ];
  const nav = document.currentScript && document.currentScript.previousElementSibling;
  if (!nav || nav.tagName !== 'NAV' || nav.dataset.built) return;
  nav.dataset.built = '1';
  nav.classList.add('pages', 'site-nav');
  nav.setAttribute('aria-label', 'Site');
  const cur = nav.dataset.current || '';
  const esc = s => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  const menuIcon = '<svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path d="M2 4.5h14M2 9h14M2 13.5h14" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg>';
  const links = (league) => {
    let html = '';
    for (const [name, links] of sections(league)) {
      const hid = 'nav-h-' + name.toLowerCase();
      html += '<div class="nav-sec" role="group" aria-labelledby="' + hid + '"><span class="nav-h" id="' + hid + '">' + esc(name) + '</span>';
      for (const [id, href, label, title, badge] of links)
        html += '<a href="' + href + '" id="nav-' + id + '" title="' + esc(title) + '"' + (id === cur ? ' aria-current="page"' : '') + '>' + esc(label) +
          (badge ? ' <span class="nav-badge">' + esc(badge) + '</span>' : '') + '<small>' + esc(title) + '</small></a>';
      html += '</div>';
    }
    return html;
  };
  let league = may() === '1';
  nav.innerHTML = '<button type="button" class="nav-toggle" aria-expanded="false" aria-controls="site-nav-panel">' + menuIcon +
    '<span class="nav-toggle-text">Menu</span></button><div class="nav-panel" id="site-nav-panel">' + links(league) + '</div>';

  const btn = nav.querySelector('.nav-toggle'), text = btn.querySelector('.nav-toggle-text'), panel = nav.querySelector('.nav-panel');
  // The button names the page you're on (it's the only place a phone shows it); "Menu" for a page not in the list.
  const label = () => {
    const a = nav.querySelector('a[aria-current="page"]') || (cur === 'bots' && nav.querySelector('#nav-league'));   // /bots belongs to League once that is in the menu
    const name = a && a.firstChild.textContent.trim();
    text.textContent = name || 'Menu';
    btn.setAttribute('aria-label', name ? 'Menu (' + name + ')' : 'Menu');
  };
  label();
  if (may() == null) fetch('/league/api/open.json').then((r) => {
    if (!r.ok && r.status !== 404) return;
    try { sessionStorage.setItem(MAY, r.ok ? '1' : '0'); } catch {}
    if (r.ok === league) return;
    const at = panel.querySelector('a[aria-current="page"]');      // replay.js may have set it
    league = r.ok; panel.innerHTML = links(league); if (at) document.getElementById(at.id)?.setAttribute('aria-current', 'page'); label();
  }, () => {});
  new MutationObserver(label).observe(panel, { subtree: true, attributes: true, attributeFilter: ['aria-current'] });
  const set = open => {
    btn.setAttribute('aria-expanded', String(open));
    nav.classList.toggle('open', open);
    document.documentElement.classList.toggle('nav-open', open);
  };
  btn.addEventListener('click', () => {
    const open = btn.getAttribute('aria-expanded') !== 'true';
    set(open);
    if (open) { const a = panel.querySelector('a[aria-current="page"]') || panel.querySelector('a'); a && a.focus(); }
  });
  panel.addEventListener('click', e => { if (e.target.closest('a')) set(false); });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && nav.classList.contains('open')) { set(false); btn.focus(); }
  });
  // A click or tap outside the open panel closes it; so does focus leaving it (Tab past the last link).
  document.addEventListener('pointerdown', e => { if (nav.classList.contains('open') && !nav.contains(e.target)) set(false); });
  nav.addEventListener('focusout', e => { if (nav.classList.contains('open') && e.relatedTarget && !nav.contains(e.relatedTarget)) set(false); });
  // Widening past the phone layout closes it, so the panel isn't left open behind the desktop links.
  const wide = window.matchMedia('(min-width: 721px)');
  (wide.addEventListener ? wide.addEventListener.bind(wide, 'change') : wide.addListener.bind(wide))(() => { if (wide.matches) set(false); });
})();

// Gapless page changes while music plays. Every page is its own document, so a plain link click
// tears down the music's <audio> and the next page picks the track up again from sessionStorage,
// with a gap. Instead, a click on a link to another page below (PAGES) while the music plays turns
// this document into a shell: it keeps the music (window.__sound, controls.js) and shows each page
// after this in a full-size iframe, with the address, title and back/forward kept in step
// (history.pushState). This page's own app is stopped when the first framed page is up: its
// sockets closed, its timers and its content gone. Each framed page reports here (attach): its
// links and location changes come back as go(), so a page leaves the shell only for an address
// that isn't a page below (Twitch sign-in, another site), which loads the whole tab as usual.
// Needs the Navigation API (Chrome, Safari 26.2+, Firefox 147+); without it, or with the music off,
// links load pages as before. The stream's kiosk view (?stream=1) and chart cards (?card) never use it.
(function () {
  const PAGES = new Set(['/', '/arena', '/battleground', '/spectate', '/replay', '/editor', '/maps/playtest', '/plan', '/campaign', '/stats', '/predict']);
  // The League, a bot's page, the guide and the news too. Not /bots and /bots/new: they refuse to be framed (deploy/web.sh).
  const MORE = /^\/(league(\/(?!api\/).*)?|bots\/(?!new$)[^/]+|news(\/[a-z0-9-]+)?)$/;
  const isPage = (u) => u.origin === location.origin && (PAGES.has(u.pathname) || MORE.test(u.pathname)) && !u.searchParams.has('stream') && !u.searchParams.has('card');

  // A page in the shell: hand this window to it before the page's own scripts run.
  let shell = null;
  try { if (window.parent !== window && window.frameElement?.classList.contains('lab-page')) shell = window.parent.__labShell; } catch {}
  if (shell) { shell.attach(window); return; }

  if (window.top !== window || !('navigation' in window) || !isPage(new URL(location.href))) return;
  // This page's sockets, so they can be closed if it becomes the shell (its modules all load after this).
  const sockets = new Set();
  for (const name of ['WebSocket', 'EventSource']) {
    const Base = window[name];
    if (!Base) continue;
    window[name] = class extends Base { constructor(...a) { super(...a); sockets.add(this); } };
  }

  let cur = null, pending = null, seq = 0, keySeq = 0, stopped = false;
  const later = window.setTimeout.bind(window);   // this page's own timers stop with it (stopPage); these don't
  const scrolls = new Map();   // history entry key -> the page's scroll, for back and forward
  const noop = () => {};

  // A page's beforeunload handlers, asked as the browser would before it goes.
  function leaveOk(win) {
    try {
      const ev = new win.Event('beforeunload', { cancelable: true });
      win.dispatchEvent(ev);
      if (ev.defaultPrevented) return win.confirm('Leave this page? Changes you made may not be saved.');
    } catch {}
    return true;
  }
  const scrollOf = (win) => { try { return win.scrollY || 0; } catch { return 0; } };
  function saveScroll() { if (cur?.win) scrolls.set(cur.key, scrollOf(cur.win)); }

  // Load url in a new frame, shown once its document is parsed (until then the current one stays).
  function load(url, key) {
    if (pending) pending.f.remove();
    const f = document.createElement('iframe');
    f.className = 'lab-page';
    f.setAttribute('style', 'position:fixed;inset:0;width:100%;height:100%;border:0;margin:0;padding:0;z-index:2147483647;visibility:hidden;color-scheme:normal');
    f.allow = 'autoplay; fullscreen; clipboard-write; encrypted-media; picture-in-picture; web-share';
    const p = pending = { f, id: ++seq, key, win: null, shown: false };
    f.addEventListener('load', () => {
      if (!p.win) { location.replace(url); return; }   // not one of our pages after all (an error, a redirect): load it whole
      show(p);
    });
    later(() => { if (p.win) show(p); }, 8000);   // a page whose parsing never ends (a stalled script)
    f.src = url;
    document.body.appendChild(f);
    return p;
  }

  function show(p) {
    if (p.shown || p !== pending) return;
    p.shown = true; pending = null;
    const old = cur;
    cur = p;
    p.f.style.visibility = 'visible';
    if (old) {
      // Its callbacks on the music (the vote button, "click to unmute") go with it.
      const s = window.__sound;
      try { if (s && s.onTrack instanceof old.win.Function) s.onTrack = noop; if (s && s.onBlocked instanceof old.win.Function) s.onBlocked = noop; } catch {}
      old.f.remove();
    } else stopPage();
    syncTitle();
    try {
      if (p.win.location.href !== location.href) history.replaceState(history.state, '', p.win.location.href);
      const y = scrolls.get(p.key);
      if (y) p.win.scrollTo(0, y);
      p.win.focus();
    } catch {}
  }
  function syncTitle() { try { document.title = cur.win.document.title; cur.f.title = document.title; } catch {} }

  // Stop this document's own page: what keeps running after its content is gone.
  function stopPage() {
    if (stopped) return;
    stopped = true;
    window.__labNative = { setTimeout: window.setTimeout.bind(window), clearTimeout: window.clearTimeout.bind(window) };
    const last = setTimeout(noop, 0);
    for (let i = 1; i <= last; i++) { clearTimeout(i); clearInterval(i); }
    window.setTimeout = window.setInterval = window.requestAnimationFrame = window.requestIdleCallback = () => 0;
    for (const s of sockets) { try { s.close(); } catch {} }
    // Its listeners stay, but nothing reaches them (pagehide stays: it saves where the music is).
    for (const t of ['keydown', 'keyup', 'keypress', 'pointerdown', 'pointerup', 'mousedown', 'click', 'resize', 'scroll', 'wheel',
      'visibilitychange', 'focus', 'blur', 'storage', 'online', 'offline', 'message', 'hashchange', 'orientationchange'])
      window.addEventListener(t, (e) => e.stopImmediatePropagation(), true);
    for (const el of [...document.body.children]) if (el !== cur?.f && el !== pending?.f) el.remove();
    document.documentElement.style.overflow = 'hidden';
  }

  function go(url, { replace = false } = {}) {
    const u = new URL(url, location.href);
    if (!isPage(u)) { if (replace) location.replace(u.href); else location.assign(u.href); return; }
    if (cur && !leaveOk(cur.win)) return;
    saveScroll();
    const key = ++keySeq;
    const st = { labDoc: seq + 1, labKey: key };
    if (replace || u.href === location.href) history.replaceState(st, '', u.href); else history.pushState(st, '', u.href);
    load(u.href, key);
  }

  const shellApi = {
    go,
    // A framed page's window, before its scripts run.
    attach(win) {
      const p = [pending, cur].find((x) => x && x.f === win.frameElement);
      if (!p) return;
      p.win = win;
      if (p === cur) { syncTitle(); try { history.replaceState(history.state, '', win.location.href); } catch {} }   // it reloaded itself
      win.__labHost = shellApi;
      win.addEventListener('DOMContentLoaded', () => win.requestAnimationFrame(() => show(p)));
      // Its links and location changes come here (a reload, a download, a form post stay in the frame, and so does its own history.replaceState: it would load again, write its address again…).
      win.navigation.addEventListener('navigate', (e) => {
        if (!e.cancelable || e.hashChange || e.destination.sameDocument || e.downloadRequest != null || e.formData || e.navigationType === 'reload' || e.navigationType === 'traverse') return;
        e.preventDefault();
        go(e.destination.url, { replace: e.navigationType === 'replace' });
      });
      // Its history: the address bar shows the frame's address, and its entries are the tab's.
      const H = win.history, rep = p.rep = H.replaceState.bind(H);
      H.replaceState = (s, t, u) => {
        rep(s, t, u);
        if (p === cur || p === pending) history.replaceState({ ...(history.state || {}), labDoc: p.id, inner: s }, '', win.location.href);
      };
      H.pushState = (s, t, u) => {
        rep(s, t, u);
        if (p === cur) { saveScroll(); history.pushState({ labDoc: p.id, labKey: ++keySeq, inner: s }, '', win.location.href); }
      };
      new MutationObserver(() => { if (p === cur) syncTitle(); }).observe(win.document, { subtree: true, childList: true, characterData: true });
    },
    // The music, shared by every page in the shell (controls.js initSound).
    sound(prefs) {
      const s = window.__sound;
      if (!s) return null;
      s.onTrack = noop; s.onBlocked = noop; s.wholeTracks = false;
      if (s.track) s.track._through = false;   // the new page's own theme waits for the end of this track
      if (s.vol.music !== prefs.music) s.setVolume('music', prefs.music);
      if (s.vol.sfx !== prefs.sfx) s.setVolume('sfx', prefs.sfx);
      if (s.effects !== prefs.effects) s.setEffects(prefs.effects);
      s.game = prefs.game;
      return s;
    },
  };

  addEventListener('popstate', (e) => {
    if (!window.__labShell) return;
    e.stopImmediatePropagation();
    const st = e.state || {};
    if (cur && st.labDoc === cur.id) {   // an entry of the page shown (its own pushState)
      try { cur.rep(st.inner ?? null, '', location.href); cur.win.dispatchEvent(new cur.win.PopStateEvent('popstate', { state: st.inner ?? null })); } catch {}
      return;
    }
    saveScroll();
    const key = st.labKey || ++keySeq;
    if (!st.labKey) history.replaceState({ ...st, labKey: key }, '', location.href);
    load(location.href, key);
    history.replaceState({ ...(history.state || {}), labDoc: seq }, '', location.href);
  }, true);

  // A click on a link to a page while the music plays: become the shell.
  document.addEventListener('click', (e) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest?.('a[href]');
    if (!a || (a.target && a.target !== '_self') || a.hasAttribute('download')) return;
    const u = new URL(a.href, location.href);
    if (!isPage(u) || (u.pathname === location.pathname && u.search === location.search)) return;
    const s = window.__sound;
    if (!s?.enabled || !s.track || s.track.paused) return;
    if (!leaveOk(window)) { e.preventDefault(); return; }
    e.preventDefault();
    window.__labShell = shellApi;
    go(u.href);
  });
})();
