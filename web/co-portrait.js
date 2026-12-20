// A CO's portrait URL on AWBW's site (aw2/ for AW2's COs, ds/ for Dual Strike's), loaded at view
// time: linked, never copied. Resolves to the URL, or null if AWBW has none. Shared by the board
// (lab.js) and the stats page.
const AWBW_SITE = 'https://awbw.amarriner.com/';
const portraits = new Map();
export function portrait(co) {
  if (portraits.has(co)) return portraits.get(co);
  const file = String(co).toLowerCase().replace(/[^a-z]/g, '');
  const p = new Promise((ok) => {
    const tryDir = (dirs) => { if (!dirs.length) return ok(null); const i = new Image(), src = `${AWBW_SITE}terrain/co-portraits/${dirs[0]}/${file}.png`;
      i.onload = () => ok(src); i.onerror = () => tryDir(dirs.slice(1)); i.src = src; };
    tryDir(['aw2', 'ds']);
  });
  portraits.set(co, p); return p;
}
