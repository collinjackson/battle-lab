// score() runs once for each thing your side could do now.
// The highest score is played. Then all are scored again.
// When nothing scores above 0, your turn ends.
export function score(a: Action): f64 {
  if (a.isCapture) return 900;

  if (a.isAttack) {
    // gain: funds you'd destroy, less funds you'd lose.
    return a.gain > 0 ? 500 + a.gain / 100 : 0;
  }

  if (a.isBuild) return buildScore(a.unit);

  if (a.isMove) {
    // Infantry go for buildings, others for the enemy.
    if (a.unit.canCapture) {
      const from = captureDistance(a.fromX, a.fromY);
      return closer(from, captureDistance(a.x, a.y));
    }
    const from = enemyDistance(a.fromX, a.fromY);
    return closer(from, enemyDistance(a.x, a.y));
  }
  return 0;
}

function buildScore(u: Unit): f64 {
  if (u.type == INFANTRY) {
    return count(INFANTRY) < 4 ? 400 : 200;
  }
  // Try 300 + matchup(u) / 10, to build what beats theirs.
  return 100;
}

// A move that gets nearer scores 50 to 100, any other 0.
function closer(before: i32, after: i32): f64 {
  return after < before ? 100 - after / 2 : 0;
}
