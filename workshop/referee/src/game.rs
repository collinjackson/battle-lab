//! One game as the arena's referee plays it (libaw-arena crates/arena/src/referee.rs: the same rules,
//! dice, strikes and record), with the bots run by the page instead of by wasmtime. The page asks for
//! the seat to move, runs its bot, and hands back the pick. Kept in step with the arena by the
//! parity test (tests/workshop-parity.test.mjs): both play the same game from the same seed.

use libaw::actions::{is_legal, Action, Then};
use libaw::awbw::action_to_contract;
use libaw::{fog, sim, view, Hp, State, Unit};
use serde_json::{json, Map, Value};
use std::collections::BTreeMap;

pub const MAX_DAYS: u32 = 30;
pub const MAX_ACTIONS: u32 = 400;
/// What a `libaw.ask` costs (libaw-arena crates/arena/src/bot.rs).
pub fn ask_fuel(kind: i32, legal: usize, bytes: usize) -> u64 {
    2_000 + if kind == arena_abi::BASELINE { legal as u64 * 40_000 } else { bytes as u64 * 32 }
}

struct Dice(rand_chacha::ChaCha8Rng);
impl Dice {
    fn step(&mut self, s: &mut State, a: &Action) -> Result<(), String> {
        let mut rng = self.0.clone();
        let mut roll = |lo: i32, hi: i32| lo + (rand_core::RngCore::next_u64(&mut rng) % (hi - lo + 1) as u64) as i32;
        let r = sim::step(s, a, &mut roll);
        if r.is_ok() {
            self.0 = rng;
        }
        r
    }
}

pub struct Game {
    start: State,
    s: State,
    dice: Dice,
    seed: u64,
    this_turn: u32,
    view: State,
    pub legal: Vec<Action>,
    moves: Vec<Value>,
    strikes: BTreeMap<u32, u32>,
    fuel: BTreeMap<u32, u64>,
    turns: Option<Vec<Value>>,
    turn_start: State,
    steps: Vec<Value>,
}

/// Why the page has no pick from the bot.
pub const PICKED: u32 = 0;
pub const OUT_OF_FUEL: u32 = 1;

impl Game {
    /// `story`: keep the storyboards, for a game that is shown.
    pub fn new(map: &str, seed: u64, story: bool) -> Result<Game, String> {
        let v: Value = serde_json::from_str(map).map_err(|e| e.to_string())?;
        let start = libaw::awbw::state_from(&v);
        let mut g = Game {
            s: start.clone(), view: start.clone(), turn_start: start.clone(), start,
            dice: Dice(<rand_chacha::ChaCha8Rng as rand_core::SeedableRng>::seed_from_u64(seed)), seed,
            this_turn: 0, legal: vec![], moves: vec![], strikes: BTreeMap::new(), fuel: BTreeMap::new(),
            turns: story.then(Vec::new), steps: vec![],
        };
        g.look();
        Ok(g)
    }
    fn look(&mut self) {
        if self.result().is_none() {
            self.view = fog::player_view(&self.s, self.s.current);
            self.legal = arena_abi::legal(&self.view);
        }
    }
    pub fn day(&self) -> u32 {
        self.s.day
    }
    /// The seat to move; 0 when the game is over.
    pub fn seat(&self) -> u32 {
        if self.result().is_some() { 0 } else { self.s.current }
    }
    pub fn result(&self) -> Option<Value> {
        if let Some(t) = sim::winner(&self.s) {
            return Some(json!({"winner": t, "reason": "last_standing", "day": self.s.day}));
        }
        (self.s.day > MAX_DAYS).then(|| json!({"winner": Value::Null, "reason": "day_limit", "day": MAX_DAYS}))
    }
    pub fn answer(&self, kind: i32, arg: i32) -> Vec<u8> {
        arena_abi::answer(&self.view, &self.legal, kind, arg)
    }
    /// Plays the pick (or the end of the turn, for a fault). Returns 0, or a strike: 1 out of fuel,
    /// 2 crashed, 3 a pick outside the list, 4 too many actions in a turn.
    pub fn play(&mut self, pick: i32, fault: u32, fuel: u64) -> u32 {
        let me = self.s.current;
        let (mut a, mut note) = match fault {
            PICKED => match arena_abi::resolve(&self.legal, pick) {
                Some(a) if if self.s.fog { is_legal(&self.view, &a) } else { is_legal(&self.s, &a) } => (a, 0),
                _ => (Action::EndTurn, 3),
            },
            OUT_OF_FUEL => (Action::EndTurn, 1),
            _ => (Action::EndTurn, 2),
        };
        if note == 0 && self.this_turn >= MAX_ACTIONS && a != Action::EndTurn {
            (a, note) = (Action::EndTurn, 4);
        }
        *self.fuel.entry(me).or_default() += fuel;
        if note > 0 {
            *self.strikes.entry(me).or_default() += 1;
        }
        let before = self.s.clone();
        let mut m = json!({"seat": me, "fuel": fuel});
        if self.dice.step(&mut self.s, &a).is_err() {
            // The engine refused an action it had called legal (the referee's own case): the turn ends.
            self.s = before.clone();
            a = Action::EndTurn;
            let _ = self.dice.step(&mut self.s, &a);
            m = json!({"seat": me});
        }
        let contract = action_to_contract(&a);
        m["action"] = contract.clone();
        if note > 0 {
            m["note"] = json!(["", "out of fuel", "fault", "bad pick: not -1 or an index into the legal list", "action limit for the turn"][note as usize]);
        }
        self.moves.push(m);
        self.this_turn = if a == Action::EndTurn { 0 } else { self.this_turn + 1 };
        if self.turns.is_some() {
            self.steps.extend(steps(&before, &self.s, &a, &contract));
            if a == Action::EndTurn || self.result().is_some() {
                let sb = self.board();
                if let Some(t) = &mut self.turns {
                    t.push(sb);
                }
                self.turn_start = self.s.clone();
            }
        }
        self.look();
        note
    }
    fn board(&mut self) -> Value {
        json!({"format": "libaw-storyboard", "version": 1, "day": self.turn_start.day, "player": self.turn_start.current,
            "countries": {"101": "os", "102": "bm"}, "start": self.turn_start, "steps": std::mem::take(&mut self.steps)})
    }
    /// The game as a libaw game storyboard; `names` by player id.
    pub fn story(&mut self, names: &Value) -> Value {
        let last = self.board();
        let mut turns = self.turns.take().unwrap_or_default();
        // A game stopped mid-turn, or the start of one that hasn't been played.
        if self.result().is_none() {
            turns.push(last);
        }
        for t in &mut turns {
            t["names"] = names.clone();
        }
        json!({"format": "libaw-game", "version": 1, "turns": turns})
    }
    /// The arena's game record, without the bots' names and hashes (the page adds those): `arena verify` checks it.
    pub fn record(&self) -> Value {
        let counts = |m: &BTreeMap<u32, u32>| m.iter().map(|(k, v)| (k.to_string(), json!(v))).collect::<Map<_, _>>();
        json!({"format": "libaw-arena-game", "version": 1, "seed": self.seed,
            "rules": {"max_days": MAX_DAYS, "max_actions_per_turn": MAX_ACTIONS},
            "start": self.start, "moves": self.moves, "result": self.result(), "strikes": counts(&self.strikes),
            "fuel": self.fuel.iter().map(|(k, v)| (k.to_string(), json!(v))).collect::<Map<_, _>>(),
            "final_hash": view::state_hash(&self.s)})
    }
}

fn side(u: Option<&Unit>, id: u64, at: (u16, u16)) -> Value {
    match u {
        Some(u) => json!({"unit_id": u.id, "at": [u.x, u.y], "hp": u.hp, "display_hp": (u.hp.hi as u32 + 9) / 10}),
        None => json!({"unit_id": id, "at": [at.0, at.1], "hp": Hp { lo: 0, hi: 0 }, "display_hp": 0}),
    }
}

/// The storyboard steps of one action (libaw-arena crates/arena/src/storyboard.rs).
fn steps(before: &State, after: &State, a: &Action, contract: &Value) -> Vec<Value> {
    let mut out = vec![];
    match a {
        Action::Move { unit, path, then } => {
            out.push(json!({"type": "move", "unit_id": unit, "path": contract["path"], "trapped": false}));
            let to = path.last().copied().unwrap_or((0, 0));
            match then {
                Then::Attack { target } => {
                    let def = before.units.values().find(|u| (u.x, u.y) == *target);
                    let did = def.map_or(0, |u| u.id as u64);
                    out.push(json!({"type": "fire", "attacker": side(after.units.get(unit), *unit as u64, to),
                        "defender": side(def.and_then(|d| after.units.get(&d.id)), did, *target)}));
                }
                Then::Capture => {
                    if let Some(b) = after.buildings.get(&to) {
                        let done = before.buildings.get(&to).map(|x| x.owner) != Some(b.owner);
                        out.push(json!({"type": "capture", "at": [to.0, to.1], "capture": b.capture, "done": done,
                            "new_owner": if done { json!(b.owner) } else { Value::Null }}));
                    }
                }
                Then::Join => {
                    if let Some(into) = before.units.values().find(|u| (u.x, u.y) == to && u.id != *unit) {
                        out.push(json!({"type": "join", "from": unit, "into": into.id, "unit": after.units.get(&into.id)}));
                    }
                }
                _ => {}
            }
        }
        Action::Build { .. } => {
            if let Some(u) = after.units.values().find(|u| !before.units.contains_key(&u.id)) {
                out.push(json!({"type": "build", "unit": u}));
            }
        }
        Action::Power { kind } => {
            let co = before.player(before.current).map(|p| p.co).unwrap_or(libaw::data::Co::NoCO);
            out.push(json!({"type": "power", "player": before.current, "co": co, "name": kind, "super": *kind == libaw::data::Power::Scop}));
        }
        Action::EndTurn => out.push(json!({"type": "end", "next": after.current})),
    }
    out
}
