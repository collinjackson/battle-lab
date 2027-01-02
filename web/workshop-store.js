// What /bots/tutorial keeps in this browser, under one key: {code, at (free play's), lessons: {id: code}, done: {id: true},
// place ('free' or a lesson's id), kept: [{at, why, code}] (code that was replaced, newest first), opponent, map, pace}.
// Before the lessons there was only `code`, which is why free play's has that name. No DOM: the tests use it too.
export const KEY = 'battle-lab-workshop', KEPT = 30;

/** storage: a function that returns localStorage, which throws where a browser blocks it. */
export function makeStore(storage) {
  let here = null;   // the newest state, when it couldn't be saved: the page goes on with it
  const get = () => {
    if (here) return here;
    try { const v = JSON.parse(storage().getItem(KEY)); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; } catch { return {}; }
  };
  /** Changes some of it; false if it can't be saved. When storage is full, the oldest earlier versions go first. */
  const patch = (some) => {
    const v = { ...get(), ...some };
    for (;;) {
      try { storage().setItem(KEY, JSON.stringify(v)); here = null; return true; } catch {
        if (!Array.isArray(v.kept) || v.kept.length < 2) { here = { ...get(), ...some }; return false; }
        v.kept = v.kept.slice(0, v.kept.length >> 1);
      }
    }
  };
  const versions = () => (Array.isArray(get().kept) ? get().kept.filter((k) => typeof k?.code === 'string') : []);
  return {
    get, patch, versions,
    code(place) { const v = get(), c = place === 'free' ? v.code : v.lessons?.[place]; return typeof c === 'string' ? c : null; },
    save: (place, code) => patch(place === 'free' ? { code, at: Date.now() } : { lessons: { ...get().lessons, [place]: code } }),
    /** Keeps code that's about to be replaced. */
    keep(code, why) { return !code.trim() || versions()[0]?.code === code ? true : patch({ kept: [{ at: Date.now(), why, code }, ...versions().filter((k) => k.code !== code)].slice(0, KEPT) }); },
  };
}
