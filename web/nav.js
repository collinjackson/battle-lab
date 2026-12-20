// The site's navigation, the same on every page. A page puts an empty
//   <nav class="pages site-nav" data-current="arena"></nav><script src="/nav.js"></script>
// in its header; this fills it in before the rest of the page is parsed (no layout shift).
// Wide screens show the sections as groups of links; a phone (720 px or less, lab.css) shows a
// menu button that opens a full-width panel with a heading per section.
// data-current names the page's link (the ids below without "nav-"); replay.js may set
// aria-current itself later (the replay page is Arena, Battleground or Spectate by its query).
(function () {
  const SECTIONS = [
    ['Spectate', [
      ['arena', '/arena', 'Arena', 'Bot games played off AWBW, live'],
      ['bg', '/battleground', 'Battleground', "AWBW Battleground's stream game"],
      ['spectate', '/spectate', 'Custom', 'Replay any AWBW game, finished or live'],
    ]],
    ['Maps', [
      ['editor', '/editor', 'Edit', 'Make AWBW maps'],
      ['playtest', '/maps/playtest', 'Playtest', 'Bots try out a map'],
    ]],
    ['Play', [
      ['plan', '/plan', 'Plan a turn', 'Try a turn from your AWBW game in the browser'],
      ['campaign', '/campaign', 'Campaign', 'Co-op campaign against bots (beta)', 'Beta'],
    ]],
    ['Data', [
      ['stats', '/stats', 'Stats', 'The AWBW replay archive in numbers'],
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
  let html = '<button type="button" class="nav-toggle" aria-expanded="false" aria-controls="site-nav-panel">' + menuIcon +
    '<span class="nav-toggle-text">Menu</span></button><div class="nav-panel" id="site-nav-panel">';
  for (const [name, links] of SECTIONS) {
    const hid = 'nav-h-' + name.toLowerCase();
    html += '<div class="nav-sec" role="group" aria-labelledby="' + hid + '"><span class="nav-h" id="' + hid + '">' + esc(name) + '</span>';
    for (const [id, href, label, title, badge] of links)
      html += '<a href="' + href + '" id="nav-' + id + '" title="' + esc(title) + '"' + (id === cur ? ' aria-current="page"' : '') + '>' + esc(label) +
        (badge ? ' <span class="nav-badge">' + esc(badge) + '</span>' : '') + '</a>';
    html += '</div>';
  }
  nav.innerHTML = html + '</div>';

  const btn = nav.querySelector('.nav-toggle'), text = btn.querySelector('.nav-toggle-text'), panel = nav.querySelector('.nav-panel');
  // The button names the page you're on (it's the only place a phone shows it); "Menu" for a page not in the list.
  const label = () => {
    const a = nav.querySelector('a[aria-current="page"]');
    text.textContent = a ? a.textContent : 'Menu';
    btn.setAttribute('aria-label', a ? 'Menu (' + a.textContent + ')' : 'Menu');
  };
  label();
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
