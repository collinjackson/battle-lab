// node tests/sound.test.mjs: theme and effect choices (as Improved AWBW Music Player makes them).
import assert from 'assert/strict';
import { Sound, themeFiles, themeURL, stepSounds, sfxURL } from '../web/sound.js';
import { existsSync as exists } from 'fs';
import { fileURLToPath as toPath } from 'url';

const B = 'https://josegperez.com/music';
assert.equal(themeURL('Jess'), `${B}/aw-ds/t-jess.ogg`);
assert.equal(themeURL('Jess', null, 'AW2'), `${B}/aw2/t-jess.ogg`);
assert.equal(themeURL('Von Bolt', null, 'AW2'), `${B}/aw-ds/t-vonbolt.ogg`);   // DS only
assert.equal(themeURL('Sturm'), `${B}/aw2/t-sturm.ogg`);                      // no DS theme
assert.equal(themeURL('Lash', 'cop'), `${B}/aw-ds/t-bh-co-power.ogg`);
assert.equal(themeURL('Andy', 'scop', 'AW2'), `${B}/aw2/t-ally-super-co-power.ogg`);
assert.equal(themeURL(null), null);
assert.equal(sfxURL('unit-explode'), `${B}/sfx/unit-explode.ogg`);

const move = { type: 'move', unit_id: 1, path: [[0, 0], [1, 0], [2, 0]] };
assert.deepEqual(stepSounds(move, { kind: 'Tank', seconds: 0.3 }),
  [{ name: 'move-tread-light', at: 0, stop: 0.3 }, { name: 'move-tread-light-rolloff', at: 0.3 }]);
assert.deepEqual(stepSounds(move, { kind: 'Infantry', seconds: 0.3 }), [{ name: 'move-inf', at: 0, stop: 0.3 }]);
assert.deepEqual(stepSounds(move, { kind: 'Rockets', seconds: 0.3 })[0].name, 'move-tires-heavy');   // libaw's name
assert.deepEqual(stepSounds({ ...move, path: [[0, 0]] }, { kind: 'Tank' }), []);                     // didn't move
assert.deepEqual(stepSounds({ type: 'fire', attacker: { display_hp: 10 }, defender: { display_hp: 4 } }, { seconds: 1.1 }), []);
assert.equal(stepSounds({ type: 'fire', attacker: { display_hp: 10 }, defender: { display_hp: 0 } }, { seconds: 1.1 })[0].name, 'unit-explode');
assert.deepEqual(stepSounds({ type: 'fire', attacker: { display_hp: null }, defender: { display_hp: 7 } }, { seconds: 1.1 }), [], 'hidden HP (Sonja) is no kill');
assert.equal(stepSounds({ type: 'capture', done: true })[0].name, 'unit-capture-ally');
assert.equal(stepSounds({ type: 'capture', done: false })[0].name, 'unit-capture-progress');
assert.equal(stepSounds({ type: 'build' })[0].name, 'unit-supply');
assert.equal(stepSounds({ type: 'other', action: 'AttackSeam' })[0].name, 'unit-attack-pipe-seam');
assert.deepEqual(stepSounds({ type: 'end' }), []);
console.log('sound ok');

// The CC0 set: every sound stepSounds can ask for has a file in web/sfx/cc0.
{
  const { existsSync } = await import('fs');
  const { fileURLToPath } = await import('url');
  const names = ['move-inf', 'move-mech', 'move-tread-light', 'move-tread-heavy', 'move-tires-light', 'move-tires-heavy',
    'move-plane', 'move-bcopter', 'move-tcopter', 'move-naval', 'move-sub', 'move-piperunner', 'move-tread-light-rolloff',
    'move-plane-rolloff', 'move-bcopter-rolloff', 'unit-explode', 'unit-capture-ally', 'unit-capture-progress', 'unit-supply',
    'unit-attack-pipe-seam'];
  for (const n of names) {
    const u = sfxURL(n, 'cc0');
    assert.ok(u && u.endsWith('.mp3'), n);
    assert.ok(existsSync(fileURLToPath(u)), `${n}: ${u}`);
  }
  assert.equal(sfxURL('no-such', 'cc0'), null);
  assert.equal(sfxURL('unit-explode', 'game'), `${B}/sfx/unit-explode.ogg`);
}

// The CC0 soundtracks: the same theme for every CO, the tense one for either power; the files exist.
for (const g of ['cc0-march', 'cc0-retro']) {
  const play = themeURL('Sami', null, g), cop = themeURL('Max', 'cop', g), scop = themeURL('Sami', 'scop', g);
  assert.equal(play, themeURL('Max', null, g));
  assert.ok(cop.endsWith('/music/cc0/battle-loop.mp3') && cop === scop && play !== cop, g);
  for (const u of [play, cop]) assert.ok(exists(toPath(u)), u);
}
assert.equal(themeURL(null, null, 'cc0-march'), null);
// Endless: a set of three themes per CO (listed or hashed), the first its own; a pair per kind of
// power; every file exists, and all 18 play themes are used.
{
  const g = 'cc0-endless', u = (co, pw = null) => themeURL(co, pw, g);
  const files = (co, pw) => themeFiles(u(co, pw));
  assert.ok(files('Drake')[0].endsWith('/music/cc0/endless-naval-tide.mp3') && files('Drake').length === 3);
  assert.notEqual(u('Andy'), u('Sami'));
  assert.equal(files('Andy')[0], files('Kanbei')[0]);
  assert.ok(files('Max', 'cop')[0].endsWith('/endless-co-power.mp3') && files('Max', 'scop')[0].endsWith('/endless-super-co-power.mp3'));
  assert.equal(files('Max', 'cop').length, 2);
  assert.ok(u('Some New CO').includes('/endless-') && u('Some New CO') === u('some new co') && files('Some New CO').length === 3);
  const cos = ['Andy', 'Kanbei', 'Olaf', 'Jake', 'Sami', 'Grit', 'Jess', 'Max', 'Grimm', 'Sturm', 'Jugger', 'Von Bolt', 'Flak', 'Eagle', 'Sensei',
    'Rachel', 'Drake', 'Javier', 'Sonja', 'Adder', 'Kindle', 'Lash', 'Koal', 'Hawke', 'Colin', 'Hachi', 'Nell', 'Sasha', 'Some New CO'];
  const all = new Set(cos.flatMap((c) => files(c)));
  assert.equal(all.size, 18, 'all 18 play themes are used');
  for (const x of [...all, ...files('Max', 'cop'), ...files('Max', 'scop')]) assert.ok(exists(toPath(x)), x);
  assert.deepEqual(themeFiles('https://x/aw-ds/t-andy.ogg'), ['https://x/aw-ds/t-andy.ogg']);   // other soundtracks: one file
  assert.equal(u(null), null);
}
assert.ok(themeURL('Sami', null, 'DS').startsWith(B));

// A theme plays through once before the next CO's takes over (a power's cuts in at once).
{
  const { Sound } = await import('../web/sound.js');
  class FakeAudio {
    constructor(src) { this.src = src; this.paused = true; this.loop = false; this.currentTime = 0; this.duration = 100; this.on = {}; FakeAudio.made.push(this); }
    addEventListener(k, f) { (this.on[k] ||= []).push(f); }
    play() { this.paused = false; return Promise.resolve(); }
    pause() { this.paused = true; }
    removeAttribute() {} load() {}
    fire(k) { for (const f of this.on[k] ?? []) f(); }
  }
  FakeAudio.made = [];
  globalThis.Audio = FakeAudio;
  const s = new Sound(); s.enabled = true;
  const a = themeURL('Andy'), b = themeURL('Sami'), c = themeURL('Max'), pw = themeURL('Sami', 'cop');
  s.playTheme(a);
  const first = s.track;
  first.currentTime = 10; first.fire('timeupdate');
  s.playTheme(b);
  assert.equal(s.track, first, 'the next theme waits');
  assert.equal(s.pending, b); assert.equal(first.loop, false);
  s.playTheme(a);
  assert.equal(s.pending, null, 'back to the one playing: it carries on'); assert.equal(first.loop, true);
  s.playTheme(c);
  first.fire('ended');
  assert.equal(s.trackURL, c, 'the waiting theme takes over at the end'); assert.notEqual(s.track, first);
  const second = s.track;
  second.currentTime = 99; second.fire('timeupdate'); second.currentTime = 1; second.fire('timeupdate');   // looped: played through
  s.playTheme(a);
  assert.equal(s.trackURL, a, 'once played through, a new theme comes on at once');
  s.playTheme(pw);
  assert.equal(s.trackURL, pw, 'a power theme cuts in');
}
console.log('sound ok (play-through)');

// The spot for the next page: kept while paused or still loading, none with the sound off.
{
  const s = new Sound();
  assert.equal(s.spot(), null);
  s.enabled = true; s.trackURL = 'set'; s.track = { src: 'a.mp3', currentTime: 7, paused: true, pause() {} };
  assert.deepEqual(s.spot(), { url: 'set', file: 'a.mp3', t: 7 });
  s.track._from = 31;
  assert.equal(s.spot().t, 31);
  s.off();
  assert.equal(s.spot(), null);
}
