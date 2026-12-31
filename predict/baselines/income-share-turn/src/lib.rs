//! Baseline: income-share, plus credit for being the player to move: DAYS of that player's daily
//! income is added to its side's funds and unit value before the asset share is taken. In a team
//! game the side gets the one player's income, not the team's. Everything else is income-share's.
//!
//! Fitting note: C and DAYS were fit together (the best C for each DAYS, as `predict-fit mover`
//! does; the DAYS with the lowest log loss) on 46,910 finished human AWBW games without fog that
//! ended from June to October 2026, every game weighted the same, from the public dataset
//! (https://huggingface.co/datasets/battlelab/awbw-replays). DAYS alone, fit month by month, came
//! out between 0.35 and 0.39.
//!
//! Choosing: on 8,707 games from November 2026, a fitted DAYS beat both 0 and 0.5. On 7,135 games
//! from December 2026 (to 12-28), used for neither, log loss was 0.6295 against income-share's
//! 0.6356 (difference 0.0061, standard error 0.0007). The same fit with DAYS = 0 got 0.6328, so
//! a little over half of the gain is the credit and the rest is the new fit. The credit adds nothing
//! before day 6, and no clear gain in games with more than two players (128 games).
use arena_predict::{rows, Board};

const DAYS: f64 = 0.37;
const C: [f64; 5] = [-1.0596, -2.7841, 3.0418, 20.1715, 16.2337];

fn predict(b: &Board) -> Vec<f64> {
    rows::score(&rows::mover(b, DAYS), &C, &rows::out(b))
}
arena_predict::model!(predict);
