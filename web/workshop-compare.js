// Old code against new: both play the same games against the same opponent (docs/workshop.md). No DOM, and no idea where the new code came from.
const count = (games, k) => games.filter((g) => g.outcome === k).length;
const sum = (games) => ({ games, won: count(games, 'win'), lost: count(games, 'loss'), drew: count(games, 'draw') });
const known = new Map();      // the games are deterministic: the same code has the same results

/** {old: R, new: R}, where R is {games, won, lost, drew} or {errors}. */
export async function compareBots({ compile, test }, oldCode, newCode, { opponent, on }, onProgress) {
  const one = async (side, code) => {
    const key = `${opponent} ${on} ${code}`;
    if (known.has(key)) return known.get(key);
    const b = await compile(code);
    if (b.errors) return { errors: b.errors };
    let done = 0;
    const r = sum((await test(b, { opponent, on }, () => onProgress?.({ side, done: ++done, of: 20 }))).games);
    if (known.size > 60) known.delete(known.keys().next().value);
    if (r.games.length === 20) known.set(key, r);
    return r;
  };
  return { old: await one('old', oldCode), new: await one('new', newCode) };
}

/** How many of the same games went better and worse with the new code. */
export function changed(r) {
  const worth = { win: 2, draw: 1 }, by = r.new.games.map((g, i) => (worth[g.outcome] ?? 0) - (worth[r.old.games[i]?.outcome] ?? 0));
  return { up: by.filter((d) => d > 0).length, down: by.filter((d) => d < 0).length };
}
