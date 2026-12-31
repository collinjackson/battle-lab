//! Baseline: income-share-turn, plus each side's share of unit value on its own and what happened
//! over the last five rounds: how each side's share of assets, income and unit value changed since
//! each of the mover's last five turns, and the unit value each side lost in the last turn. What
//! happened before counts in full to day 12 and not at all from day 18 (`rows::history` in the SDK).
//!
//! Fitting note: C was fit on 46,910 finished human AWBW games without fog that ended from June to
//! October 2026, every game weighted the same, from the public dataset
//! (https://huggingface.co/datasets/battlelab/awbw-replays), with predict/study. The number of
//! rounds and the fade were chosen on 8,707 games from November 2026. The fade is there because an
//! earlier version without it did worse than no history from day 16 of Arena games.
//!
//! On 7,135 games from December 2026 (to 12-28): log loss 0.6122, against 0.6295 for
//! income-share-turn and 0.6356 for income-share. December had been looked at while this was being
//! designed, so the live scores are the clean test. On 2,145 Arena games, none used for fitting:
//! 0.4962, against 0.5266 and 0.5327; but from day 16 it did worse there than income-share-turn.
use arena_predict::{rows, Board};

const DAYS: f64 = 0.37;
#[rustfmt::skip]
const C: [f64; 39] = [
    // assets, income, properties, assets x t, income x t, unit value, unit value x t
    -0.132, -2.434, 2.8489, 10.0414, 6.1654, 0.1065, 5.1056,
    // for each of the last five rounds, the change in assets, income, unit value; then value lost last turn
    0.407, -0.1356, 0.2951, 0.8924, -0.9927, 0.1078, -0.3484, -1.0556, 0.3243, -1.8167, -0.9557, 0.3696, -7.1753, -0.2046, -0.5601, -7.8128,
    // the same x t
    -2.8198, -0.4337, -3.7893, -3.8322, 6.883, -0.2173, 7.6776, 9.2894, -0.6058, 15.5596, 6.5479, 0.1425, 40.0008, 1.0621, 5.0912, 38.1792,
];

fn predict(b: &Board) -> Vec<f64> {
    rows::score(&rows::history(b, DAYS), &C, &rows::out(b))
}
arena_predict::model!(predict);
