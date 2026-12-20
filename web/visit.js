// One anonymous visit beacon a page load (server/analytics.py, POST /analytics/visit): the page's path,
// its ?ref= value, the referrer's hostname only, and whether this is the stream's kiosk view (?stream=1).
// No cookies, nothing stored in the browser. Battle Lab counts visits anonymously.
(() => {
  try {
    const q = new URLSearchParams(location.search);
    let rh = '';
    try { rh = document.referrer ? new URL(document.referrer).hostname : ''; } catch {}
    const body = JSON.stringify({ p: location.pathname, ref: (q.get('ref') || '').slice(0, 40), rh, s: q.get('stream') === '1' ? 1 : 0 });
    const url = `${(window.BATTLE_LAB_RELAY || '').replace(/\/$/, '')}/analytics/visit`;
    if (!(navigator.sendBeacon && navigator.sendBeacon(url, new Blob([body], { type: 'text/plain' }))))
      fetch(url, { method: 'POST', body, keepalive: true, mode: 'no-cors' }).catch(() => {});
  } catch {}
})();
