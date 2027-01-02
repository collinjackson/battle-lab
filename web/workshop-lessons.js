// The lessons of /bots/tutorial (docs/workshop.md). Each starts from its own code, so that what comes before can't
// spoil it, and is done when the bot wins one fixed game (the first one: when it has played). `after` is what "Show me" fills in.
// tests/workshop-lessons.test.mjs plays all twenty games of every lesson: `after` has to win each of them,
// and `before` mustn't win the lesson's own.
const code = ({ capture = '', attack = '500', tank = ['  if (u.type == INFANTRY) return 300;', '  if (u.type == TANK) return 100;', '  return 0;'], move = '3 * nearer(a)' }) => `// score() runs once for each thing your side could do now.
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

// How many tiles nearer a move gets: Infantry to
// a property, others to the enemy.
function nearer(a: Action): i32 {
  if (a.unit.canCapture) {
    const from = captureDistance(a.fromX, a.fromY);
    return from - captureDistance(a.x, a.y);
  }
  const from = enemyDistance(a.fromX, a.fromY);
  return from - enemyDistance(a.x, a.y);
}
`;
const TANK = ['  if (u.type == INFANTRY) return 300;', '  if (u.type == TANK) return 400;', '  return 0;'];
const COUNTER = ['  if (u.type == INFANTRY) {', '    return count(INFANTRY) < 6 ? 400 : 200;', '  }', '  return 300 + matchup(u) / 10;'];
const CAPTURE = '  if (a.isCapture) return 900;\n', GAIN = 'a.gain > 0 ? 500 + a.gain / 100 : 0', SAFER = '3 * nearer(a) + a.safer / 400';
const stages = [code({}), code({ tank: TANK }), code({ tank: TANK, capture: CAPTURE }), code({ tank: TANK, capture: CAPTURE, attack: GAIN }),
  code({ tank: TANK, capture: CAPTURE, attack: GAIN, move: SAFER }), code({ tank: COUNTER, capture: CAPTURE, attack: GAIN, move: SAFER })];
const line = (i, text) => stages[i].split('\n').findIndex((l) => l.includes(text)) + 1;

// text: `backquotes` are code. write: the line to write, shown by itself. n: the game played (workshop-run.js gameSetup).
export const LESSONS = [
  { id: 'run', title: 'Run a bot', on: 'skirmish', opponent: 'random', n: 0, before: stages[0], after: stages[0],
    text: 'The code below is a whole bot. It gives every possible action a score, and the highest one is played. Press Play to see it against Random, a bot that picks its actions at random.',
    done: 'Your bot only ever builds Infantry, and Infantry alone rarely wins.' },
  { id: 'number', title: 'Change a number', on: 'skirmish', opponent: 'random', n: 0, before: stages[0], after: stages[1],
    text: `Infantry scores 300 and a Tank 100, so no Tank is ever built. On line ${line(0, 'TANK')}, give Tanks more than 300. Then press Play.`,
    done: 'With Tanks it wins.' },
  { id: 'capture', title: 'Capture properties', on: 'skirmish', opponent: 'hinted', n: 2, before: stages[1], after: stages[2],
    text: `Your opponent is now a bot called Hinted. It captures properties, and each one pays 1,000 funds a day. Your Infantry walks to properties but never captures them, because a capture scores 0. Add this above line ${line(1, 'isAttack')}:`, write: 'if (a.isCapture) return 900;',
    done: 'Captures come first now, and the money pays for more Tanks.' },
  { id: 'trade', title: 'Judge a trade', on: 'valley', opponent: 'hinted', n: 0, before: stages[2], after: stages[3],
    text: `Your bot takes every attack, even one that loses more than it destroys. \`a.gain\` is the difference in funds. Change line ${line(2, 'isAttack')} to:`, write: `if (a.isAttack) return ${GAIN};`,
    done: 'It takes the best trade first and leaves the bad ones.' },
  { id: 'danger', title: 'Look ahead', on: 'skirmish', opponent: 'greedy', n: 15, before: stages[3], after: stages[4],
    text: `Greedy, your next opponent, is stronger. \`a.safer\` says how much safer a move makes a unit: how much less the enemy could destroy next turn, in funds, than if it stayed. Add it to the score of a move, on line ${line(3, 'isMove')}:`, write: `if (a.isMove) return ${SAFER};`,
    done: 'Each move now weighs getting closer against what the enemy could destroy there.' },
  { id: 'counter', title: 'Counter the enemy', on: 'airfield', opponent: 'greedy', n: 0, before: stages[4], after: stages[5],
    text: `This map has Airports, and Greedy builds B-Copters, which Tanks can hardly hurt. \`matchup(u)\` says how well a unit does against what the enemy has. In buildScore, put these in place of lines ${line(4, '  if (u.type == INFANTRY)')} to ${line(4, 'TANK') + 1}:`, write: COUNTER.map((l) => l.slice(2)).join('\n'),
    done: 'Your bot builds what beats theirs. Next is Commander Wars Normal, in free play.' },
];
