// The lessons of /bots/tutorial (docs/workshop.md). Each starts from its own code, so that what comes before can't
// spoil it, and is done when the bot wins one fixed game (the first one: when it has played). `after` is what "Show me" fills in.
// tests/workshop-lessons.test.mjs plays all twenty games of every lesson: `after` has to win each of them,
// and `before` mustn't win the lesson's own.
// The bot makes its own estimates: each comes with the lesson that first needs it (`fresh`), already written, and the learner writes the line
// that uses it. The library (workshop/lib/battlelab.ts) has facts and the game's rules only.
const GAIN = `// What an attack destroys, less what the enemy's answer
// destroys, in funds.
function gain(a: Action): i32 {
  const me = a.unit, enemy = a.target;
  const hit = damage(me, me.hp, enemy, enemy.x, enemy.y);
  const left = enemy.hp - hit / 10;
  let answer = 0;
  // Artillery and other indirect units neither answer nor get one.
  if (left > 0 && !me.isIndirect && !enemy.isIndirect) {
    answer = damage(enemy, left, me, a.x, a.y);
  }
  return (enemy.cost * hit - me.cost * answer) / 100;
}

// How much a unit with this HP takes off another one that
// stands at (x, y), in percent. Without luck, which can add
// up to 9, and without CO effects.
function damage(by: Unit, hp: i32, to: Unit, x: i32, y: i32): i32 {
  const stars = to.isAir ? 0 : defense(x, y);
  const full = baseDamage(by.type, to.type);
  return min(full * hp * (100 - stars * to.hp) / 1000, to.hp * 10);
}
`;
const SAFER = `// How much less the enemy could destroy if the unit makes
// this move than if it stays, in funds.
function safer(a: Action): i32 {
  const stay = danger(a.unit, a.fromX, a.fromY);
  return stay - danger(a.unit, a.x, a.y);
}

// What the enemy could destroy next turn of a unit that stands
// at (x, y), in funds. Adds up every enemy that could reach it.
// They may not all fit around it, or may attack something else,
// and units they build next turn aren't counted.
function danger(u: Unit, x: i32, y: i32): i32 {
  const all = units();
  let sum = 0;
  for (let i = 0; i < all.length; i++) {
    const enemy = all[i];
    if (enemy.isMine || !canAttack(enemy, x, y)) continue;
    sum += damage(enemy, enemy.hp, u, x, y);
  }
  return u.cost * min(sum, u.hp * 10) / 100;
}
`;
const MATCHUP = `// How well a unit trades with the enemy's units, in funds: what
// one attack by it destroys, less what one attack on it does.
// The average over all their units, at full HP on open ground,
// however far away they are.
function matchup(u: Unit): i32 {
  const all = units();
  let sum = 0, enemies = 0, best = 0;
  for (let i = 0; i < all.length; i++) {
    const enemy = all[i];
    if (enemy.isMine) continue;
    const win = min(100, baseDamage(u.type, enemy.type));
    const lose = min(100, baseDamage(enemy.type, u.type));
    sum += (enemy.cost * win - u.cost * lose) / 100;
    best = max(best, win);
    enemies++;
  }
  if (enemies == 0) return 0;
  // A unit that can't hurt any of them would waste its price.
  return best == 0 ? -u.cost : sum / enemies;
}
`;
const code = ({ capture = '', attack = '500', tank = ['  if (u.type == INFANTRY) return 300;', '  if (u.type == TANK) return 100;', '  return 0;'], move = '3 * nearer(a)', add = [] }) => `// score() runs once for each thing your side could do now.
// The highest score is played. Then all are scored again.
// When nothing scores above 0, your turn ends.
export function score(a: Action): f64 {
${capture}  if (a.isAttack) return ${attack};
  if (a.isBuild) return buildScore(a.unit);
  if (a.isMove) return ${move};
  return 0;
}

function buildScore(u: Unit): f64 {
${tank.join('\n')}
}

${add.map((f) => `${f}\n`).join('')}// How many tiles nearer a move gets: Infantry to
// a property, others to the enemy.
function nearer(a: Action): i32 {
  if (a.unit.canCapture) {
    const from = captureDistance(a.fromX, a.fromY);
    return from - captureDistance(a.x, a.y);
  }
  const from = enemyDistance(a.fromX, a.fromY);
  return from - enemyDistance(a.x, a.y);
}

// Tiles to the nearest property to capture, in a straight count:
// mountains and water on the way are ignored.
function captureDistance(x: i32, y: i32): i32 {
  const all = buildings();
  let best = 99;
  for (let i = 0; i < all.length; i++) {
    const b = all[i], here = b.x == x && b.y == y;
    if (!b.canBeCaptured) continue;
    // Another of your units is on it already.
    if (!here && unitAt(b.x, b.y).isMine) continue;
    best = min(best, distance(x, y, b.x, b.y));
  }
  return best;
}

// Tiles to the nearest enemy you can see, counted the same way.
function enemyDistance(x: i32, y: i32): i32 {
  const all = units();
  let best = 99;
  for (let i = 0; i < all.length; i++) {
    const u = all[i];
    if (!u.isMine) best = min(best, distance(x, y, u.x, u.y));
  }
  return best;
}
`;
const TANK = ['  if (u.type == INFANTRY) return 300;', '  if (u.type == TANK) return 400;', '  return 0;'];
const COUNTER = ['  if (u.type == INFANTRY) {', '    return count(INFANTRY) < 6 ? 400 : 200;', '  }', '  return 300 + matchup(u) / 10;'];
const CAPTURE = '  if (a.isCapture) return 900;\n', ATTACK = 'gain(a) > 0 ? 500 + gain(a) / 100 : 0', MOVE = '3 * nearer(a) + safer(a) / 400';
const two = { tank: TANK }, three = { ...two, capture: CAPTURE }, four = { ...three, attack: ATTACK, add: [GAIN] }, five = { ...four, move: MOVE, add: [SAFER, GAIN] }, six = { ...five, tank: COUNTER, add: [MATCHUP, SAFER, GAIN] };
// Each lesson's code before and after; what it adds already written is in `before` too.
const before = [code({}), code({}), code(two), code({ ...three, add: four.add }), code({ ...four, add: five.add }), code({ ...five, add: six.add })], after = [code({}), ...[two, three, four, five, six].map(code)];
const line = (i, text) => before[i].split('\n').findIndex((l) => l.includes(text)) + 1;

// text: `backquotes` are code, and *stars* name the lines of `fresh`, which the editor marks. write: the line to write, shown by itself. n: the game played (workshop-run.js gameSetup).
export const LESSONS = [
  { id: 'run', title: 'Run a bot', on: 'skirmish', opponent: 'random', n: 0, before: before[0], after: after[0],
    text: 'The code below is a whole bot. It gives every possible action a score, and the highest one is played. Press Play to see it against Random, a bot that picks its actions at random.',
    done: 'Your bot only ever builds Infantry, and Infantry alone rarely wins.' },
  { id: 'number', title: 'Change a number', on: 'skirmish', opponent: 'random', n: 0, before: before[1], after: after[1],
    text: `Infantry scores 300 and a Tank 100, so no Tank is ever built. On line ${line(1, 'TANK')}, give Tanks more than 300. Then press Play.`,
    done: 'With Tanks it wins.' },
  { id: 'capture', title: 'Capture properties', on: 'skirmish', opponent: 'hinted', n: 2, before: before[2], after: after[2],
    text: `Your opponent is now a bot called Hinted. It captures properties, and each one pays 1,000 funds a day. Your Infantry walks to properties but never captures them, because a capture scores 0. Add this above line ${line(2, 'isAttack')}:`, write: 'if (a.isCapture) return 900;',
    done: 'Captures come first now, and the money pays for more Tanks.' },
  { id: 'trade', title: 'Judge a trade', on: 'valley', opponent: 'hinted', n: 0, fresh: GAIN, before: before[3], after: after[3],
    text: `Your bot takes every attack, even one that loses more than it destroys. *Two new functions* work out the difference in funds: \`gain(a)\` and \`damage()\`, which it uses. Change line ${line(3, 'isAttack')} to:`, write: `if (a.isAttack) return ${ATTACK};`,
    done: 'It takes the best trade first and leaves the bad ones.' },
  { id: 'danger', title: 'Look ahead', on: 'skirmish', opponent: 'greedy', n: 15, fresh: SAFER, before: before[4], after: after[4],
    text: `Greedy, your next opponent, is stronger. *Two new functions* look ahead one turn: \`danger()\` adds up what the enemy could destroy of a unit on a tile, and \`safer(a)\` is how much less that is after a move. Add \`safer(a)\` to the score of a move, on line ${line(4, 'isMove')}:`, write: `if (a.isMove) return ${MOVE};`,
    done: 'Each move now weighs getting closer against what the enemy could destroy there.' },
  { id: 'counter', title: 'Counter the enemy', on: 'airfield', opponent: 'greedy', n: 0, fresh: MATCHUP, before: before[5], after: after[5],
    text: `This map has Airports, and Greedy builds B-Copters, which Tanks can hardly hurt. *A new function*, \`matchup(u)\`, says how well a unit trades with what the enemy has. In buildScore, put these in place of lines ${line(5, '  if (u.type == INFANTRY)')} to ${line(5, 'TANK') + 1}:`, write: COUNTER.map((l) => l.slice(2)).join('\n'),
    done: 'Your bot builds what beats theirs. Next is Commander Wars Normal, in free play.' },
];
