// The speaker and Settings (Sound) on a page with no board: Stats, Predict, Map playtest and the
// campaign's leaderboard and playtest lists. Not on a chart card render (?card).
import { initPageSound } from './controls.js';
if (!new URLSearchParams(location.search).has('card')) initPageSound();
