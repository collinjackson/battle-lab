// The site's footer, the same on every page: a page loads this at the end of <body>.
// Not in the stream layout (html.stream, which has its own .sx-foot), and not on the Battleground
// and Arena pages, which give the height to the board (Collin, 2026-12-22).
(function () {
  const root = document.documentElement;
  if (root.classList.contains('stream') || document.querySelector('.site-foot')) return;
  const add = () => {
    if (root.classList.contains('stream') || document.querySelector('.site-foot')) return;
    if (['battleground', 'exhibition'].includes(document.body.dataset.page)) return;
    const f = document.createElement('footer');
    f.className = 'site-foot';
    f.innerHTML = '<a href="https://awbw.amarriner.com" rel="noopener">Play on AWBW</a>' +
      '<a href="https://github.com/collinjackson/libaw-arena/blob/main/docs/submitting.md" rel="noopener">Add your bot</a>' +
      '<a href="https://github.com/collinjackson/battle-lab" rel="noopener">Source</a>';
    document.body.appendChild(f);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add();
})();
