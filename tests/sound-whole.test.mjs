import test from 'node:test';
import assert from 'node:assert/strict';

// A stand-in for the browser's Audio: records what was asked of it.
class FakeAudio {
  constructor(url) { this.url = url; this.paused = true; this.loop = false; this.currentTime = 0; this.duration = 100; this.h = {}; FakeAudio.made.push(this); }
  addEventListener(k, f) { (this.h[k] ??= []).push(f); }
  play() { this.paused = false; return Promise.resolve(); }
  pause() { this.paused = true; }
  removeAttribute() {}
  load() {}
  fire(k) { for (const f of this.h[k] ?? []) f(); }
}
FakeAudio.made = [];
globalThis.Audio = FakeAudio;
const { Sound, themeFiles } = await import('../web/sound.js');

test('wholeTracks: a new theme waits for the end of the track playing, even after its first play', () => {
  const s = new Sound(); s.enabled = true; s.wholeTracks = true;
  s.playTheme('/a.mp3', true);
  const a = FakeAudio.made.at(-1);
  a._through = true;                       // it has already played through once
  s.playTheme('/b.mp3');                   // a new turn
  assert.equal(FakeAudio.made.length, 1, 'no cut mid-track');
  assert.equal(s.pending, '/b.mp3'); assert.equal(a.loop, false);
  s.playTheme('/a.mp3');                   // back to the one playing: it carries on
  assert.equal(s.pending, null); assert.equal(a.loop, true);
  s.playTheme('/b.mp3'); a.fire('ended');  // the track ends: now the new one
  assert.equal(FakeAudio.made.at(-1).url, '/b.mp3');
  s.playTheme('/c.mp3', true);             // a Settings change cuts in at once
  assert.equal(FakeAudio.made.at(-1).url, '/c.mp3');
});

test('default: after the first play a new theme takes over at once (the other pages)', () => {
  FakeAudio.made.length = 0;
  const s = new Sound(); s.enabled = true;
  s.playTheme('/a.mp3', true); FakeAudio.made.at(-1)._through = true;
  s.playTheme('/b.mp3');
  assert.equal(FakeAudio.made.at(-1).url, '/b.mp3');
});

test('a set of themes (Endless): each ends and the next follows; a new turn starts further along', () => {
  FakeAudio.made.length = 0;
  const s = new Sound(); s.enabled = true;
  const set = 'https://x/music/cc0/endless-march.mp3#set=march,forward-base,victory-road';
  s.playTheme(set, true);
  const a = FakeAudio.made.at(-1);
  assert.ok(a.url.endsWith('/endless-march.mp3')); assert.equal(a.loop, false, 'plays once, then moves on');
  s.playTheme(set);                        // the same CO's next turn: it carries on
  assert.equal(FakeAudio.made.length, 1);
  a.fire('ended');
  assert.ok(FakeAudio.made.at(-1).url.endsWith('/endless-forward-base.mp3'));
  assert.equal(s.trackURL, set, 'still the same theme');
  FakeAudio.made.at(-1).fire('ended'); FakeAudio.made.at(-1).fire('ended');
  assert.ok(FakeAudio.made.at(-1).url.endsWith('/endless-march.mp3'), 'round again');
  s.playTheme('/b.mp3');                   // another CO, after a theme has played through: at once
  assert.equal(FakeAudio.made.at(-1).url, '/b.mp3');
  s.playTheme(set, true);                  // back to the set: one further along
  assert.ok(FakeAudio.made.at(-1).url.endsWith('/endless-forward-base.mp3'));
});

test('a reload resumes the file of the set that was playing', () => {
  FakeAudio.made.length = 0;
  const s = new Sound(); s.enabled = true;
  const set = 'https://x/music/cc0/endless-march.mp3#set=march,forward-base,victory-road';
  s.resume = { url: set, file: themeFiles(set)[2], t: 12 };
  s.playTheme(set, true);
  assert.ok(FakeAudio.made.at(-1).url.endsWith('/endless-victory-road.mp3'));
});
