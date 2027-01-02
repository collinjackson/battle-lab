// Remembers which side tab (Commentary, Chat, Recaps…) is open on this page for the browser
// tab's session, and reopens it on reload. Session storage only: nothing kept after the tab closes.
const key = `battle-lab-tab:${location.pathname}`;
document.addEventListener('click', (e) => {
  const t = e.target.closest?.('.tabs [role=tab][id]');
  if (!t || !e.isTrusted) return;
  try { sessionStorage.setItem(key, t.id); } catch {}
}, true);
let want = null;
try { want = sessionStorage.getItem(key); } catch {}
if (want) {
  // Some tabs (Recaps) are added by their own script: wait a moment for them. One that stays hidden was taken away since, and is left closed.
  const t0 = Date.now();
  const tryOpen = () => {
    const t = document.getElementById(want);
    if (t && !t.hidden) { if (t.getAttribute('aria-selected') !== 'true') t.click(); return; }
    if (Date.now() - t0 < 4000) setTimeout(tryOpen, 100);
  };
  addEventListener('load', tryOpen);
}
