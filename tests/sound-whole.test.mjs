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
const { Sound } = await import('../web/sound.js');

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
