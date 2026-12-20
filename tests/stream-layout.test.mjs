// node tests/stream-layout.test.mjs: the stream's phone view (?stream=1&layout=vertical): which layout an
// address asks for, that the rotation keeps it between the two pages, and the commentary line as shown.
import assert from 'assert/strict';
import { layoutOf, lineView } from '../web/stream-layout.js';
import { bgUrl, arenaUrl } from '../web/stream-rotation.js';

assert.equal(layoutOf('?stream=1'), 'wide');
assert.equal(layoutOf('?stream=1&layout=vertical'), 'vertical');
assert.equal(layoutOf('?layout=vertical&stream=1'), 'vertical');
assert.equal(layoutOf('?stream=1&layout=portrait'), 'wide');   // only the one name

// The rotation carries the layout both ways, so a vertical stream stays vertical through a Battleground segment.
assert.equal(bgUrl('?stream=1&layout=vertical', 1000, '17'), '/battleground?stream=1&layout=vertical&seg=1000&after=17');
assert.equal(arenaUrl('?stream=1&layout=vertical&seg=1000&after=17'), '/arena?stream=1&layout=vertical');
assert.equal(arenaUrl('?stream=1&seg=1000'), '/arena?stream=1');

// The commentary line: the speaker (a CO, else "Commentary") and the text on one line, long ones cut at a word.
assert.deepEqual(lineView({ text: 'Fixbot builds\n an Infantry. ', co: null }), { who: 'Commentary', text: 'Fixbot builds an Infantry.' });
assert.deepEqual(lineView({ text: 'Tanks roll.', co: 'Andy' }), { who: 'Andy', text: 'Tanks roll.' });
assert.equal(lineView({ text: '  ' }), null);
assert.equal(lineView(null), null);
const long = lineView({ text: 'word '.repeat(80) }, 50);
assert.ok(long.text.length <= 50 && long.text.endsWith('word…'), long.text);
console.log('stream-layout: ok');
