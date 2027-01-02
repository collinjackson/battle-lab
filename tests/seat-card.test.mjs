// node tests/seat-card.test.mjs: a player's card as the stream and the replay page draw it (web/seat-card.js).
import assert from 'assert/strict';
import { seatCard, statsLine, meterHtml, kGold } from '../web/seat-card.js';

assert.equal(kGold(9500), '9,500');
assert.equal(kGold(12500), '12.5k');
assert.equal(kGold(119400), '119k');

// The stats line: each part only if known.
assert.equal(statsLine({ income: 20000, unitCount: 24, armyValue: 119000, funds: 11600, properties: 21 }), 'funds 11.6k · +20k/day · 21 props');
assert.equal(statsLine({ income: 3000, unitCount: 1, properties: 1 }), '+3,000/day · 1 unit · 1 prop');
assert.equal(statsLine({ income: null, unitCount: null, armyValue: null, properties: 13 }), '13 props');

// The meter: stars up to the Super, and a label only while a power is on.
assert.equal(meterHtml({ coMaxPower: 0 }, [3, 6]), '');
assert.equal(meterHtml({ coMaxPower: 90000, coPower: 0 }, [0, 0]), '');
const m = meterHtml({ coMaxPower: 90000, coMaxSpower: 180000, coPower: 45000, coPowerOn: 'N' }, [3, 6]);
assert.equal((m.match(/<svg/g) ?? []).length, 6);
assert.ok(!/active/.test(m));
assert.ok(/SCOP active/.test(meterHtml({ coMaxPower: 90000, coMaxSpower: 180000, coPower: 0, coPowerOn: 'S' }, [3, 6])));
assert.ok(/>COP active/.test(meterHtml({ coMaxPower: 90000, coMaxSpower: 180000, coPower: 0, coPowerOn: 'Y' }, [3, 6])));

// The card: to move, army value and units (no mark where fog hides them), names escaped.
const c = seatCard({ army: '#e8582c', on: true, toMove: true, name: 'A<b>', co: 'Andy', armyValue: 11600, unitCount: 1, stats: '+13k/day' });
assert.ok(c.startsWith('<div class="sx-seat on"'));
assert.ok(c.includes('sx-to') && c.includes('11,600') && c.includes('A&lt;b&gt;'));
const hidden = seatCard({ name: 'B', armyValue: null, unitCount: null, stats: '' });
assert.ok(!hidden.includes('sx-army') && !hidden.includes('sx-st') && !hidden.includes('?'));
assert.ok(c.includes('<small> unit</small>'));
assert.ok(seatCard({ name: 'B', meter: '', noPowers: 'No CO powers' }).includes('No CO powers'));
assert.ok(seatCard({ name: 'B', won: true, out: false }).includes('sx-won'));
{ const u = seatCard({ name: 'B', pic: 'x.png', unit: 'url(a.gif) 50% 50%, url("b.gif")' }); assert.ok(u.includes('<span class="sx-pic" style="background:url(a.gif) 50% 50%, url(&quot;b.gif&quot;)"></span>')); }   // a unit on its tile, in place of a portrait
assert.ok(seatCard({ name: 'B', out: true }).includes('sx-seat out'));
// Eliminated: "Eliminated" in place of the army value, and no meter or stats.
const gone = seatCard({ name: 'B', out: true, armyValue: 214000, meter: '<div class="stars"></div>', stats: '+0/day · 0 units' });
assert.ok(gone.includes('Eliminated') && !gone.includes('214,000') && !gone.includes('stars') && !gone.includes('sx-st'));
assert.ok(c.includes('title="Army value'));
{ const h = meterHtml({ coPower: 0, coMaxPower: null, coMaxSpower: 900000 }, [0, 10]); assert.equal(h.split('<svg').length - 1, 10); }   // only a Super
console.log('seat-card: ok');
