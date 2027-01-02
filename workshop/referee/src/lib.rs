//! The browser's side of the arena (docs/local-playtest.md), called by web/workshop-run.js. Plain wasm
//! exports: text and bytes go in through `alloc`, and come back as a pointer and a length.

pub mod game;
pub mod meter;
pub mod playtest;

use game::Game;
use std::cell::RefCell;

thread_local! {
    static OUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
    static GAME: RefCell<Option<Game>> = const { RefCell::new(None) };
    static PLACES: RefCell<meter::Places> = const { RefCell::new(Vec::new()) };
}

/// Keeps `v` until the next answer; its address and length packed as `libaw.ask` packs them.
fn give(v: Vec<u8>) -> i64 {
    OUT.with_borrow_mut(|o| {
        *o = v;
        ((o.as_ptr() as u64) << 32 | o.len() as u64) as i64
    })
}
#[no_mangle]
pub extern "C" fn alloc(len: usize) -> *mut u8 {
    Box::into_raw(vec![0u8; len].into_boxed_slice()) as *mut u8
}
/// # Safety
/// `p` came from `alloc(len)` and is given up here.
unsafe fn take(p: *mut u8, len: usize) -> Vec<u8> {
    Box::from_raw(std::ptr::slice_from_raw_parts_mut(p, len)).into_vec()
}

/// A bot's module with a fuel meter in it: a 0 byte and the module, or a 1 byte and what's wrong.
/// # Safety
/// As `take`.
#[no_mangle]
pub unsafe extern "C" fn meter_module(p: *mut u8, len: usize, budget: i64) -> i64 {
    let wasm = take(p, len);
    give(match meter::meter(&wasm, budget) {
        Ok((m, places)) => {
            PLACES.set(places);
            [&[0u8][..], &m].concat()
        }
        Err(e) => [&[1u8][..], e.as_bytes()].concat(),
    })
}
/// Where the instruction at `at` in the last metered module was before, or -1.
#[no_mangle]
pub extern "C" fn place(at: u32) -> i32 {
    PLACES.with_borrow(|p| meter::original(p, at).map_or(-1, |x| x as i32))
}

/// Starts a game on a map (an AWBW-style turn file). 0, or -1 if the map can't be read.
/// # Safety
/// As `take`.
#[no_mangle]
pub unsafe extern "C" fn start(p: *mut u8, len: usize, seed: u64, story: i32) -> i32 {
    let map = String::from_utf8(take(p, len)).unwrap_or_default();
    match Game::new(&map, seed, story != 0) {
        Ok(g) => {
            GAME.set(Some(g));
            0
        }
        Err(_) => -1,
    }
}
fn with<T>(none: T, f: impl FnOnce(&mut Game) -> T) -> T {
    GAME.with_borrow_mut(|g| g.as_mut().map_or(none, f))
}
#[no_mangle]
pub extern "C" fn seat() -> u32 {
    with(0, |g| g.seat())
}
#[no_mangle]
pub extern "C" fn day() -> u32 {
    with(0, |g| g.day())
}
#[no_mangle]
pub extern "C" fn answer(kind: i32, arg: i32) -> i64 {
    give(with(vec![], |g| g.answer(kind, arg)))
}
#[no_mangle]
pub extern "C" fn answer_cost(kind: i32, bytes: usize) -> u64 {
    with(0, |g| game::ask_fuel(kind, g.legal.len(), bytes))
}
#[no_mangle]
pub extern "C" fn play(pick: i32, fault: u32, fuel: u64) -> u32 {
    with(0, |g| g.play(pick, fault, fuel))
}
#[no_mangle]
pub extern "C" fn result() -> i64 {
    give(with(vec![], |g| g.result().map_or(vec![], |r| r.to_string().into_bytes())))
}
#[no_mangle]
pub extern "C" fn record() -> i64 {
    give(with(vec![], |g| g.record().to_string().into_bytes()))
}
/// The game for libaw's replay viewer, once; `names` is JSON by player id.
/// # Safety
/// As `take`.
#[no_mangle]
pub unsafe extern "C" fn story(p: *mut u8, len: usize) -> i64 {
    let names = serde_json::from_slice(&take(p, len)).unwrap_or_default();
    give(with(vec![], |g| g.story(&names).to_string().into_bytes()))
}

// Map playtests (playtest.rs; docs/local-playtest.md), called by web/local-playtest-game.js. Their own game, beside GAME.
thread_local! {
    static PLAYTEST: RefCell<Option<playtest::Playtest>> = const { RefCell::new(None) };
}
fn with_pt<T>(none: T, f: impl FnOnce(&mut playtest::Playtest) -> T) -> T {
    PLAYTEST.with_borrow_mut(|g| g.as_mut().map_or(none, f))
}
/// Starts a game (Playtest::new). Nothing, or what's wrong.
/// # Safety
/// As `take`.
#[no_mangle]
pub unsafe extern "C" fn pt_start(p: *mut u8, len: usize) -> i64 {
    let ask = serde_json::from_slice(&take(p, len)).unwrap_or_default();
    give(match playtest::Playtest::new(&ask) {
        Ok(g) => {
            PLAYTEST.set(Some(g));
            vec![]
        }
        Err(e) => e.into_bytes(),
    })
}
#[no_mangle]
pub extern "C" fn pt_seat() -> u32 {
    with_pt(0, |g| g.seat())
}
#[no_mangle]
pub extern "C" fn pt_day() -> u32 {
    with_pt(0, |g| g.day())
}
#[no_mangle]
pub extern "C" fn pt_answer(kind: i32, arg: i32) -> i64 {
    give(with_pt(vec![], |g| g.answer(kind, arg)))
}
#[no_mangle]
pub extern "C" fn pt_answer_cost(kind: i32, bytes: usize) -> u64 {
    with_pt(0, |g| game::ask_fuel(kind, g.legal.len(), bytes))
}
/// How many actions the seat to move can pick from.
#[no_mangle]
pub extern "C" fn pt_legal() -> u32 {
    with_pt(0, |g| g.legal.len() as u32)
}

#[no_mangle]
pub extern "C" fn pt_play(pick: i32) -> u32 {
    with_pt(0, |g| g.play(pick))
}
#[no_mangle]
pub extern "C" fn pt_fault() {
    with_pt((), |g| g.fault())
}
#[no_mangle]
pub extern "C" fn pt_odds() -> i64 {
    give(with_pt(vec![], |g| g.odds().to_string().into_bytes()))
}
#[no_mangle]
pub extern "C" fn pt_story() -> i64 {
    give(PLAYTEST.take().map_or(vec![], |mut g| g.story().to_string().into_bytes()))
}

/// The turns from number `from`, and the one being played: {turns, now}.
#[no_mangle]
pub extern "C" fn pt_since(from: usize) -> i64 {
    give(with_pt(vec![], |g| g.since(from).to_string().into_bytes()))
}
/// What an outside bot is asked here (Playtest::question).
#[no_mangle]
pub extern "C" fn pt_question() -> i64 {
    give(with_pt(vec![], |g| g.question().to_string().into_bytes()))
}
/// The place in the legal list of its answer (JSON), -1 for the turn's end, -2 for one that isn't legal here.
/// # Safety
/// As `take`.
#[no_mangle]
pub unsafe extern "C" fn pt_place(p: *mut u8, len: usize) -> i32 {
    let answer = serde_json::from_slice(&take(p, len)).unwrap_or_default();
    with_pt(None, |g| g.place(&answer)).unwrap_or(-2)
}
/// An attack's least and most damage, packed as 1000 * least + most; -1 for an action that isn't an attack on a unit.
#[no_mangle]
pub extern "C" fn pt_damage(pick: usize) -> i32 {
    with_pt(None, |g| g.damage(pick)).map_or(-1, |(lo, hi)| 1000 * lo as i32 + hi as i32)
}
