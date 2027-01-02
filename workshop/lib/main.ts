// The module's exports (libaw-arena docs/bot-abi.md), around the bot's own score().
import { _begin, _log, actions } from "battlelab";
import { score } from "./bot";

export function arena_alloc(len: i32): usize { return heap.alloc(len); }

export function arena_pick(seat: i32): i32 {
  _begin(seat);
  const all = actions();
  let best = -1, top: f64 = 0;
  for (let i = 0; i < all.length; i++) {
    const s = <f64>score(all[i]);
    if (s > top && !all[i].isEndTurn) { top = s; best = i; }
  }
  return best;
}

/** For the page (rated games call neither): what went wrong and the log, as AssemblyScript strings; 0 for none. */
export function arena_error(): usize { return load<usize>(slot()); }
export function arena_log(): usize { return _log(); }

// In memory, not a global: AssemblyScript compiles _abort before this file's globals exist.
function slot(): usize { return memory.data(8); }

// Where AssemblyScript reports a failed check (an index outside an array, say), instead of an import.
export function _abort(message: string | null, file: string | null, line: u32, column: u32): void {
  if (message) store<usize>(slot(), changetype<usize>(message));
  unreachable();
}
