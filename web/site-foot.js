// The site's footer, the same on every page: a page loads this at the end of <body>.
// Not in the stream layout (html.stream, which has its own .sx-foot).
(function () {
  const root = document.documentElement;
  if (root.classList.contains('stream') || document.querySelector('.site-foot')) return;
  const add = () => {
    if (root.classList.contains('stream') || document.querySelector('.site-foot')) return;
    // The visit line is only true on pages that load visit.js (no cookies, nothing stored).
    const counted = !!document.querySelector('script[src$="visit.js"]');
    const f = document.createElement('footer');
    f.className = 'site-foot';
    f.innerHTML = '<a href="https://awbw.amarriner.com" rel="noopener">Play on AWBW</a>' +
      '<a href="https://github.com/collinjackson/libaw-arena/blob/main/docs/submitting.md" rel="noopener">Add your bot</a>' +
      '<a href="https://github.com/collinjackson/battle-lab" rel="noopener">Source</a>' +
      (counted ? '<span>Visits are counted anonymously (no cookies).</span>' : '');
    document.body.appendChild(f);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add();
})();
