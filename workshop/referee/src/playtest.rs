//! A game of a map playtest (docs/local-playtest.md), as Battle Lab's servers play one: an AWBW map with its COs, funds, bans,
//! Lab units, fog and sides, pipe seams, luck from the game's seed, a day limit that the most properties win, and the losing side
//! resigning a lost game. The page runs the bots. A bot's failure stops the game there, and it doesn't count.
//! tests/local-playtest-parity.test.mjs compares whole games with ones the servers' own runner played.

use crate::game::MAX_ACTIONS;
use libaw::actions::{is_legal, Action, Then};
use libaw::awbw::{action_from_contract, map_countries, state_from, to_turn_json, COUNTRIES};
use libaw::data::{tables, BuildingKind, Co, UnitType};
use libaw::{co, fog, sim, storyboard, State};
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, BTreeSet};

/// xorshift64*, the luck of a game with a number for a seed (libaw-arena docs/observations.md).
struct Luck(u64);
impl Luck {
    fn roll(&mut self, lo: i32, hi: i32) -> i32 {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        lo + (self.0.wrapping_mul(0x2545_F491_4F6C_DD1D) % (hi - lo + 1).max(1) as u64) as i32
    }
}

fn number(v: &Value) -> i64 {
    v.as_i64().or_else(|| v.as_str().and_then(|s| s.trim().parse().ok())).unwrap_or(0)
}
fn kinds(v: &Value) -> Vec<UnitType> {
    v.as_array().into_iter().flatten().filter_map(|x| x.as_str().and_then(UnitType::from_name)).collect()
}
fn unit_by_id(id: i64) -> Option<UnitType> {
    UnitType::ALL.iter().copied().find(|k| k.info().id as i64 == id)
}
fn building(tid: i64) -> Option<(BuildingKind, &'static str)> {
    let t = tables().try_tile(u16::try_from(tid).ok()?)?;
    Some((t.building?, t.name.as_ref()))
}

/// Day 1 of a game on an AWBW map, as a turn file: `ask` has "map" (AWBW's map_info), "cos", "teams" and "funds". The countries
/// that own a property play, in AWBW's order. The first player has its income, the others nothing yet.
pub fn first_turn(ask: &Value) -> Result<Value, String> {
    let map = &ask["map"];
    let tiles = map["Terrain Map"].as_array().filter(|t| !t.is_empty()).ok_or("the map has no terrain")?;
    let mut armies = map_countries(map);
    armies.sort_by_key(|code| COUNTRIES.iter().position(|(c, _)| c == code));
    let n = armies.len();
    let (cos, teams) = (ask["cos"].as_array().ok_or("no COs")?, ask["teams"].as_array().ok_or("no sides")?);
    if n < 2 || cos.len() != n || teams.len() != n {
        return Err(format!("{n} armies, {} COs and {} sides", cos.len(), teams.len()));
    }
    let country = |code: &str| COUNTRIES.iter().find(|(c, _)| *c == code).map_or("", |(_, name)| *name);
    let (mut terrain, mut buildings, mut pays) = (Map::new(), Map::new(), vec![0i64; n]);
    let mut made = 0;
    for (x, col) in tiles.iter().enumerate() {
        let (mut ts, mut bs) = (Map::new(), Map::new());
        for (y, t) in col.as_array().ok_or("a column has no tiles")?.iter().enumerate() {
            let tid = number(t);
            ts.insert(y.to_string(), json!({"tiles_x": x, "tiles_y": y, "terrain_id": tid}));
            let Some((kind, name)) = building(tid) else { continue };
            let owner = armies.iter().position(|code| name.starts_with(country(code)));
            if let Some(i) = owner {
                use BuildingKind::*;
                pays[i] += matches!(kind, HQ | City | Base | Airport | Port) as i64;
            }
            made += 1;
            // A Pipe Seam keeps its HP there: 99, where a property has 20 to capture.
            bs.insert(y.to_string(), json!({"buildings_id": made, "buildings_x": x, "buildings_y": y, "terrain_id": tid,
                "buildings_players_id": owner.map_or(json!(""), |i| json!(i + 1)), "buildings_capture": if kind == BuildingKind::PipeSeam { 99 } else { 20 }}));
        }
        terrain.insert(x.to_string(), ts.into());
        buildings.insert(x.to_string(), bs.into());
    }
    let mut units = Map::new();
    for (i, u) in map["Predeployed Units"].as_array().into_iter().flatten().enumerate() {
        let kind = unit_by_id(number(&u["Unit ID"])).ok_or("a unit the engine doesn't know")?;
        // A unit of a country nobody plays is gone when the game starts (libaw's ghost units).
        let Some(p) = armies.iter().position(|c| u["Country Code"] == **c) else { continue };
        units.insert((i + 1).to_string(), json!({"units_id": i + 1, "units_players_id": p + 1, "units_name": kind.name(),
            "units_x": number(&u["Unit X"]), "units_y": number(&u["Unit Y"]), "units_hit_points": if u["Unit HP"].is_null() { 10 } else { number(&u["Unit HP"]) },
            "units_fuel": kind.info().fuel, "units_ammo": kind.info().ammo, "units_moved": 0, "units_cargo1_units_id": 0, "units_cargo2_units_id": 0,
            "units_sub_dive": "N"}));
    }
    let funds = ask["funds"].as_i64().filter(|f| (1..=10_000).contains(f)).ok_or("funds")?;
    let (mut players, mut purse) = (Map::new(), vec![]);
    for (i, code) in armies.iter().enumerate() {
        let name = cos[i].as_str().unwrap_or("");
        let (cop, scop) = Co::from_name(name).and_then(co::power_base).ok_or_else(|| format!("no CO {name:?}"))?;
        // A CO's own funds per property (Sasha) are in the income, where libaw takes them out again.
        let income = pays[i] * (funds + co::property_fund_increase(name));
        let has = if i == 0 { income } else { 0 };
        players.insert((i + 1).to_string(), json!({"players_id": i + 1, "players_team": teams[i], "countries_code": code, "countries_name": country(code),
            "co_name": name, "players_funds": has, "players_order": i + 1, "players_eliminated": "N", "players_co_power": 0, "players_co_power_on": "N",
            "players_co_max_power": cop, "players_co_max_spower": scop, "players_income": income}));
        purse.push(json!({"id": i + 1, "funds": has, "order": i + 1}));
    }
    Ok(json!({"day": 1, "players": purse, "gameState": {"players": players, "terrain": terrain, "buildings": buildings, "units": units,
        "gameWeather": {"code": "C"}, "currentTurnPId": 1, "fog_array": null, "haunted": libaw::awbw::haunted_from_map(map)}}))
}

pub struct Playtest {
    /// Day 1 as a turn file: what the engine's state leaves out of one (to_turn_json).
    first: Value,
    s: State,
    luck: Luck,
    max_days: u32,
    names: Map<String, Value>,
    countries: Map<String, Value>,
    show: Value,
    board: Value,
    turns: Vec<Value>,
    this_turn: u32,
    view: State,
    pub legal: Vec<Action>,
    resign: Resign,
    plays_on: Option<String>,
    odds: BTreeMap<String, f64>,
    over: bool,
}

impl Playtest {
    /// `ask`: first_turn's, with "seed", "names" (each player's), "max_days", "fog", "banned", "lab_units" and "title".
    /// "plays_on": a side that never resigns.
    pub fn new(ask: &Value) -> Result<Playtest, String> {
        let turn = first_turn(ask)?;
        let mut s = state_from(&turn);
        (s.powers, s.dives, s.seams, s.fog) = (true, true, true, ask["fog"] == true);
        (s.banned, s.lab_units) = (kinds(&ask["banned"]), kinds(&ask["lab_units"]));
        let (mut names, mut countries, mut seats) = (Map::new(), Map::new(), Map::new());
        for p in &s.players {
            let k = p.id.to_string();
            names.insert(k.clone(), ask["names"][p.id as usize - 1].clone());
            countries.insert(k.clone(), turn["gameState"]["players"][&k]["countries_code"].clone());
            seats.insert(k.clone(), json!({"name": names[&k], "bot": "open"}));
        }
        let mut g = Playtest {
            luck: Luck(ask["seed"].as_u64().ok_or("no seed")?.max(1)), max_days: ask["max_days"].as_u64().unwrap_or(30) as u32, names, countries,
            show: json!({"kind": "bot exhibition", "map": ask["title"], "seats": seats}), board: Value::Null, turns: vec![], this_turn: 0,
            view: s.clone(), legal: vec![], resign: Resign::default(), plays_on: ask["plays_on"].as_str().map(String::from), odds: BTreeMap::new(), over: false, s, first: turn,
        };
        g.begin();
        Ok(g)
    }
    /// A turn starts: its board, and on a new day whether the losing side resigns.
    fn begin(&mut self) {
        self.this_turn = 0;
        self.board = storyboard::engine_turn(&self.s, &self.names, &self.countries);
        self.board["turn"] = json!(self.turns.len() + 1);
        self.board["exhibition"] = self.show.clone();
        if let Some(lead) = self.resign.check(&self.s, &mut self.odds).filter(|lead| self.plays_on.as_ref().is_none_or(|t| t == lead)) {
            let losers: Vec<&str> = self.s.players.iter().filter(|p| p.team != lead && !p.eliminated).filter_map(|p| self.names[&p.id.to_string()].as_str()).collect();
            let text = format!("{} {}", losers.join(" + "), if losers.len() == 1 { "resigns" } else { "resign" });
            return self.end(Some(&lead), json!(text));
        }
        self.look();
    }
    fn look(&mut self) {
        self.view = fog::player_view(&self.s, self.s.current);
        self.legal = arena_abi::legal(&self.view);
    }
    fn end(&mut self, winner: Option<&str>, message: Value) {
        let (won, lost): (Vec<_>, Vec<_>) = self.s.players.iter().partition(|p| Some(p.team.as_str()) == winner);
        let ids = |ps: Vec<&libaw::Player>| ps.iter().map(|p| p.id.to_string()).collect::<Vec<_>>();
        self.board["over"] = json!({"winners": ids(won), "losers": ids(lost), "message": message});
        self.turns.push(std::mem::take(&mut self.board));
        self.over = true;
    }
    /// The player to move, or 0 when the game is over.
    pub fn seat(&self) -> u32 {
        if self.over { 0 } else { self.s.current }
    }
    pub fn day(&self) -> u32 {
        self.s.day
    }
    pub fn answer(&self, kind: i32, arg: i32) -> Vec<u8> {
        arena_abi::answer(&self.view, &self.legal, kind, arg)
    }
    /// Takes an action and keeps its steps; an error is one that the engine refuses.
    fn step(&mut self, a: &Action, least: bool) -> Result<(), String> {
        let before = self.s.clone();
        let luck = &mut self.luck;
        sim::step(&mut self.s, a, &mut |lo: i32, hi: i32| if least { lo } else { luck.roll(lo, hi) })?;
        let steps = storyboard::steps_of_action(&before, a, &self.s);
        if let Some(all) = self.board["steps"].as_array_mut() {
            all.extend(steps);
        }
        Ok(())
    }
    /// Plays the pick: 0, or 1 for one that isn't in the list (the game stops there), or 2 when the engine can't go on.
    pub fn play(&mut self, pick: i32) -> u32 {
        let Some(a) = arena_abi::resolve(&self.legal, pick).filter(|a| self.s.fog || is_legal(&self.s, a)) else {
            self.fault();
            return 1;
        };
        let me = self.s.current;
        if self.step(&a, false).is_err() && (a == Action::EndTurn || self.step(&Action::EndTurn, true).is_err()) {
            self.stop();
            return 2;
        }
        self.this_turn += 1;
        if let Some(w) = sim::winner(&self.s) {
            self.end(Some(&w), Value::Null);
            return 0;
        }
        if self.s.current == me && self.this_turn >= MAX_ACTIONS && self.step(&Action::EndTurn, true).is_err() {
            self.stop();
            return 2;
        }
        if self.s.current == me {
            self.look();
        } else if self.s.day > self.max_days {
            self.day_limit();
        } else {
            self.turns.push(std::mem::take(&mut self.board));
            self.begin();
        }
        0
    }
    /// A bot failed: its turn ends, and the game stops there.
    pub fn fault(&mut self) {
        if !self.over {
            let _ = self.step(&Action::EndTurn, true);
            self.stop();
        }
    }
    /// The game ends with no result, as far as it got.
    fn stop(&mut self) {
        if !self.over {
            self.turns.push(std::mem::take(&mut self.board));
            self.over = true;
        }
    }
    /// The side with the most properties wins; a tie is a draw.
    fn day_limit(&mut self) {
        let mut own: BTreeMap<String, usize> = BTreeMap::new();
        for p in self.s.buildings.values().filter_map(|b| self.s.player(b.owner?)) {
            *own.entry(p.team.clone()).or_default() += 1;
        }
        let most = own.values().copied().max().unwrap_or(0);
        let top: Vec<String> = own.into_iter().filter(|(_, n)| *n == most).map(|(t, _)| t).collect();
        let days = self.max_days;
        match &top[..] {
            [t] => self.end(Some(t), json!(format!("Day limit ({days}): most properties"))),
            _ => self.end(None, json!(format!("Day limit ({days}): a draw"))),
        }
    }
    /// Each side's chance to win as of the day's start (the public win model).
    pub fn odds(&self) -> Value {
        json!(self.odds)
    }
    /// The turns from number `from` (the first is 0), and the board of the turn being played, if there is one. The game goes on.
    pub fn since(&self, from: usize) -> Value {
        json!({"turns": self.turns.get(from..).unwrap_or_default(), "now": self.board})
    }
    /// The least and the most damage (in HP of 100) of an attack in the legal list on a unit; None for any other action.
    pub fn damage(&self, pick: usize) -> Option<(u8, u8)> {
        let Some(Action::Move { unit, path, then: Then::Attack { target } }) = self.legal.get(pick) else { return None };
        let mut s = self.view.clone();
        let (x, y) = *path.last()?;
        let att = s.units.get_mut(unit)?;
        (att.x, att.y) = (x, y);
        let (att, def) = (att.clone(), s.unit_at(target.0, target.1)?.clone());
        let hit = |roll| sim::damage(&s, &att, &def, roll, false);
        Some((hit(0), hit(9)))
    }
    /// The position as the servers' referee asks an outside bot about it (libaw's match runner), without the game's seed. Null when it's over.
    pub fn question(&self) -> Value {
        if self.over {
            return Value::Null;
        }
        let s = &self.view;
        json!({"player_id": s.current, "powers": s.powers, "dives": s.dives, "seams": s.seams, "banned": s.banned, "state": to_turn_json(s, &self.first)})
    }
    /// The place in the legal list of an outside bot's answer, -1 for the turn's end; None when it isn't legal here.
    pub fn place(&self, answer: &Value) -> Option<i32> {
        let said = action_from_contract(&self.view, answer).ok()?;
        if said == Action::EndTurn {
            return Some(-1);
        }
        // Another way to the same tile is the same action.
        let same = |a: &Action| match (a, &said) {
            (Action::Move { unit: u, path: p, then: t }, Action::Move { unit, path, then }) => u == unit && p.last() == path.last() && t == then,
            _ => *a == said,
        };
        self.legal.iter().position(same).map(|i| i as i32)
    }
    /// The whole game as a libaw game storyboard, once.
    pub fn story(&mut self) -> Value {
        json!({"format": "libaw-game", "turns": std::mem::take(&mut self.turns)})
    }
}

/// The losing side resigns when the win model gives one side at least 97% at the start of two days in a row, from day 6, and that
/// side also has the most properties.
#[derive(Default)]
struct Resign {
    day: u32,
    last: Option<(u32, String)>,
}
const SURE: f64 = 0.97;
const FROM_DAY: u32 = 6;

impl Resign {
    fn check(&mut self, s: &State, odds: &mut BTreeMap<String, f64>) -> Option<String> {
        if s.day == self.day {
            return None;
        }
        self.day = s.day;
        let (p, props) = win_model(s);
        *odds = p;
        let lead = odds.iter().max_by(|a, b| a.1.total_cmp(b.1)).filter(|(_, p)| s.day >= FROM_DAY && **p >= SURE).map(|(t, _)| t.clone());
        let Some(lead) = lead else {
            self.last = None;
            return None;
        };
        let again = self.last.replace((s.day, lead.clone())) == Some((s.day - 1, lead.clone()));
        let others = props.iter().filter(|(t, _)| **t != lead).map(|(_, n)| *n).max().unwrap_or(0);
        (again && props.get(&lead).copied().unwrap_or(0) > others).then_some(lead)
    }
}

/// The public win model that the servers' games resign by (server/house.py as of 4654270: funds and army, properties and units,
/// the first two counting more as the game goes on), and each side's properties. Sides that are out have no chance.
fn win_model(s: &State) -> (BTreeMap<String, f64>, BTreeMap<String, u32>) {
    #[derive(Default)]
    struct Side { assets: f64, props: u32, units: u32 }
    let teams: BTreeSet<&str> = s.players.iter().map(|p| p.team.as_str()).collect();
    let mut sides: BTreeMap<&str, Side> = BTreeMap::new();
    for p in s.players.iter().filter(|p| !p.eliminated) {
        sides.entry(&p.team).or_default().assets += p.funds.max(0) as f64;
    }
    let side_of = |id: u32| s.player(id).filter(|p| !p.eliminated).map(|p| p.team.as_str());
    for u in s.units.values() {
        if let Some(x) = side_of(u.owner).and_then(|t| sides.get_mut(t)) {
            x.assets += u.kind.info().cost as f64 * ((u.hp.hi as f64 + u.hp.lo as f64) / 2.0) / 100.0;
            x.units += 1;
        }
    }
    for b in s.buildings.values() {
        use BuildingKind::*;
        let Some(HQ | City | Base | Airport | Port | ComTower | Lab) = tables().tile(b.terrain).building else { continue };
        if let Some(x) = b.owner.and_then(side_of).and_then(|t| sides.get_mut(t)) {
            x.props += 1;
        }
    }
    let late = (s.day as f64 / 20.0).min(1.0);
    let score = |x: &Side| (x.assets + 1000.0).ln() * (3.6076 + 1.4575 * late) + (x.props as f64).ln_1p() * (2.4459 + 0.7595 * late) + (x.units as f64).ln_1p() * 2.3790;
    let top = sides.values().map(score).fold(f64::MIN, f64::max);
    let all: f64 = sides.values().map(|x| (score(x) - top).exp()).sum();
    let least = if teams.len() < 2 { 0.0 } else { 0.02 / (teams.len() - 1) as f64 };   // nobody is given less
    let p = teams.iter().map(|t| {
        let v = sides.get(t).map_or(0.0, |x| (score(x) - top).exp() / all);
        (t.to_string(), least + (1.0 - teams.len() as f64 * least) * v)
    }).collect();
    (p, sides.iter().map(|(t, x)| (t.to_string(), x.props)).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn small(funds: i64) -> Value {
        // An Orange Star and a Blue Moon HQ and Base, two neutral Cities; a ghost Infantry on neither's side.
        json!({"map": {"Terrain Map": [[42, 39, 1], [1, 34, 1], [1, 34, 1], [1, 44, 47]], "Predeployed Units": [
            {"Unit ID": 1, "Unit X": 2, "Unit Y": 0, "Country Code": "ge"}, {"Unit ID": 1, "Unit X": 3, "Unit Y": 0, "Country Code": "bm", "Unit HP": 5}]},
            "cos": ["Sasha", "Andy"], "teams": ["1", "2"], "funds": funds, "seed": 5, "names": ["A (A)", "B (B)"], "max_days": 3, "banned": ["Mech"], "title": "t"})
    }

    #[test]
    fn a_map_starts_as_on_awbw() {
        let g = Playtest::new(&small(1500)).unwrap();
        assert_eq!((g.s.funds_per_property, g.s.players[0].funds, g.s.players[1].funds), (1500, 3200, 0));
        assert_eq!(g.s.units.len(), 1);
        assert_eq!(g.s.units.values().next().unwrap().hp.display_hi(), 5);
        assert_eq!(g.s.banned, vec![UnitType::Mech]);
        assert!(Playtest::new(&json!({"map": {"Terrain Map": [[42, 1]]}, "cos": [], "teams": [], "funds": 1000, "seed": 1})).is_err());
    }

    #[test]
    fn a_game_followed_as_it_is_played() {
        let mut g = Playtest::new(&small(1000)).unwrap();
        let build = g.legal.iter().position(|a| matches!(a, Action::Build { .. })).unwrap();
        g.play(build as i32);
        let (none, steps) = (g.since(0), g.since(0)["now"]["steps"].as_array().unwrap().len());
        assert_eq!((none["turns"].as_array().unwrap().len(), steps), (0, 1));
        g.play(-1);
        let after = g.since(0);
        assert_eq!((after["turns"].as_array().unwrap().len(), after["now"]["player"].as_i64()), (1, Some(2)));
        assert_eq!(g.since(1)["turns"].as_array().unwrap().len(), 0);
    }

    #[test]
    fn an_attack_s_damage() {
        let mut ask = small(1000);
        ask["map"]["Predeployed Units"] = json!([{"Unit ID": 1, "Unit X": 0, "Unit Y": 2, "Country Code": "os"}, {"Unit ID": 1, "Unit X": 1, "Unit Y": 2, "Country Code": "bm"}]);
        let g = Playtest::new(&ask).unwrap();
        let hits: Vec<_> = (0..g.legal.len()).filter_map(|i| g.damage(i)).collect();
        assert!(!hits.is_empty() && hits.iter().all(|(lo, hi)| *lo > 40 && hi > lo && *hi < 70), "{hits:?}");
    }

    #[test]
    fn an_outside_bot_s_question_and_answer() {
        let mut g = Playtest::new(&small(3000)).unwrap();
        for _ in 0..4 {
            let q = g.question();
            assert_eq!((q["player_id"].as_u64().unwrap() as u32, q["state"]["gameState"]["currentTurnPId"].as_u64().unwrap() as u32), (g.seat(), g.seat()));
            assert!(!q.to_string().contains("seed"));
            let mut read = state_from(&q["state"]);
            (read.powers, read.dives, read.seams, read.banned) = (true, true, true, g.s.banned.clone());
            assert_eq!(arena_abi::legal(&read), g.legal);   // the same choices, read from the question
            for (i, a) in g.legal.iter().enumerate().filter(|(_, a)| **a != Action::EndTurn) {
                assert_eq!(g.place(&libaw::awbw::action_to_contract(a)), Some(i as i32));
            }
            assert_eq!(g.place(&json!({"type": "end_turn"})), Some(-1));
            for bad in [json!(null), json!("end_turn"), json!({"type": "build", "at": [0, 0], "unit": "Tank"}), json!({"type": "move", "unit_id": 99, "path": [[0, 0]], "then": {"type": "wait"}}), json!({"type": "build", "at": [0, 1], "unit": "Mech"})] {
                assert_eq!(g.place(&bad), None, "{bad}");
            }
            if let Some(i) = g.legal.iter().position(|a| matches!(a, Action::Build { .. })) {
                g.play(i as i32);
            }
            g.play(-1);
        }
        while g.seat() > 0 {
            g.play(-1);
        }
        assert!(g.question().is_null());
    }

    #[test]
    fn the_day_limit_and_a_bad_pick() {
        let mut g = Playtest::new(&small(1000)).unwrap();
        while g.seat() > 0 {
            assert_eq!(g.play(-1), 0);
        }
        let doc = g.story();
        assert_eq!(doc["turns"].as_array().unwrap().len(), 6);
        assert_eq!(doc["turns"][5]["over"]["message"], "Day limit (3): a draw");
        let mut g = Playtest::new(&small(1000)).unwrap();
        assert_eq!((g.play(99_999), g.seat()), (1, 0));
    }
}
