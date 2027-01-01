// Optional music and sound effects, in step with the board.
//
// The choices of which theme and which sound follow "Improved AWBW Music Player" by DeveloperJose
// and _twiggy (MIT, https://greasyfork.org/en/scripts/518170-improved-awbw-music-player), and the
// audio files load from the same place that script loads them (the author's server). The files are
// game audio, not part of this repo. See docs/sources.md.

const BASE = 'https://josegperez.com/music';

// From the script: Black Hole COs get Black Hole power themes; some COs only have DS themes, and
// Sturm has no DS theme.
const BLACK_HOLE = new Set(['flak', 'lash', 'adder', 'hawke', 'sturm', 'jugger', 'koal', 'kindle', 'vonbolt']);
const DS_ONLY = new Set(['jake', 'rachel', 'sasha', 'javier', 'grimm', 'kindle', 'jugger', 'koal', 'vonbolt']);

// From the script: the sound a unit makes as it starts to move, and as it stops (if any).
const MOVE = {
  APC: 'move-tread-light', 'Anti-Air': 'move-tread-light', Artillery: 'move-tread-light', 'B-Copter': 'move-bcopter',
  Battleship: 'move-naval', 'Black Boat': 'move-naval', 'Black Bomb': 'move-plane', Bomber: 'move-plane', Carrier: 'move-naval',
  Cruiser: 'move-naval', Fighter: 'move-plane', Infantry: 'move-inf', Lander: 'move-naval', 'Md.Tank': 'move-tread-heavy',
  Mech: 'move-mech', 'Mega Tank': 'move-tread-heavy', Missile: 'move-tires-heavy', Neotank: 'move-tread-heavy',
  Piperunner: 'move-piperunner', Recon: 'move-tires-light', Rocket: 'move-tires-heavy', Stealth: 'move-plane', Sub: 'move-sub',
  'T-Copter': 'move-tcopter', Tank: 'move-tread-light',
};
const ROLLOFF = new Set(['APC', 'Anti-Air', 'Artillery', 'B-Copter', 'Black Bomb', 'Bomber', 'Fighter', 'Md.Tank', 'Mega Tank',
  'Missile', 'Neotank', 'Recon', 'Rocket', 'Stealth', 'T-Copter', 'Tank']);
// libaw's unit names that differ from AWBW's.
const ALIAS = { Missiles: 'Missile', Rockets: 'Rocket' };

const isPowerTheme = (url) => /co-power|battle-loop/.test(String(url ?? ''));
const coKey = (co) => String(co ?? '').toLowerCase().replace(/[^a-z]/g, '');

// The CC0 soundtracks (web/music/cc0, see its README): one theme for play, the tense one for a power.
const CC0_MUSIC = { 'cc0-march': 'toy-soldiers', 'cc0-retro': 'retro-level-1' };
const CC0_POWER = 'battle-loop';

// The Endless soundtrack (synth-only tracks made for this page, CC0; see web/music/cc0's README):
// each CO gets a set of three themes picked to suit them, the first its own, and each kind of
// power a pair. A set plays in turn: when a theme ends, the next in the set follows (one theme
// looping for a whole game got repetitive, 2026-12-19).
const ENDLESS = ['march', 'front-line', 'iron-will', 'air-command', 'naval-tide', 'night-recon', 'desert-ops', 'supply-lines',
  'forward-base', 'mountain-pass', 'blitz', 'harbor-watch', 'war-room', 'sky-patrol', 'convoy', 'rainfront', 'victory-road', 'dark-silo'];
const ENDLESS_CO = {
  andy: 'march forward-base victory-road', kanbei: 'march victory-road mountain-pass', olaf: 'march mountain-pass rainfront',
  jake: 'front-line blitz forward-base', sami: 'front-line blitz convoy', grit: 'front-line desert-ops rainfront',
  jess: 'front-line convoy forward-base', max: 'iron-will mountain-pass blitz', grimm: 'iron-will blitz war-room',
  sturm: 'iron-will dark-silo war-room', jugger: 'iron-will dark-silo blitz', vonbolt: 'iron-will dark-silo war-room',
  flak: 'iron-will dark-silo mountain-pass', eagle: 'air-command sky-patrol victory-road', sensei: 'air-command sky-patrol mountain-pass',
  rachel: 'air-command forward-base victory-road', drake: 'naval-tide harbor-watch rainfront', javier: 'naval-tide mountain-pass victory-road',
  sonja: 'night-recon war-room rainfront', adder: 'night-recon dark-silo blitz', kindle: 'night-recon dark-silo war-room',
  lash: 'desert-ops blitz war-room', koal: 'desert-ops convoy dark-silo', hawke: 'desert-ops dark-silo war-room',
  colin: 'supply-lines convoy forward-base', hachi: 'supply-lines harbor-watch convoy', nell: 'supply-lines forward-base sky-patrol',
  sasha: 'supply-lines convoy harbor-watch',
};
const ENDLESS_POWER = { cop: ['co-power', 'co-power-2'], scop: ['super-co-power', 'super-co-power-2'] };
function endlessSet(c) {
  if (ENDLESS_CO[c]) return ENDLESS_CO[c].split(' ');
  let i = 0; for (const ch of c) i = (i * 31 + ch.charCodeAt(0)) % ENDLESS.length;   // a CO not listed
  return [0, 7, 13].map((k) => ENDLESS[(i + k) % ENDLESS.length]);
}
const endlessFile = (name) => new URL(`music/cc0/endless-${name}.mp3`, import.meta.url).href;
/** The files a theme URL plays in turn: an Endless set (its #set= fragment), else just itself. */
export function themeFiles(url) {
  const m = /#set=([a-z0-9,-]+)$/.exec(String(url ?? ''));
  return m ? m[1].split(',').map(endlessFile) : [url];
}

/** The music for a page with no game on it: on the Endless soundtrack every Endless theme in turn,
 *  on another soundtrack Andy's theme. */
export function rotationURL(game = 'cc0-endless') {
  if (game !== 'cc0-endless') return themeURL('Andy', null, game);
  return `${endlessFile(ENDLESS[0])}#set=${ENDLESS.join(',')}`;
}

/** The theme's URL for a CO (power: null | 'cop' | 'scop'), on soundtrack 'DS' or 'AW2' (the
 *  Music Player's), 'cc0-march' / 'cc0-retro' (the same for every CO), or 'cc0-endless' (a
 *  set of themes per CO, and a pair per kind of power, played in turn: see themeFiles). */
export function themeURL(co, power = null, game = 'DS') {
  const c = coKey(co);
  if (!c) return null;
  if (game === 'cc0-endless') {
    const set = power ? ENDLESS_POWER[power === 'scop' ? 'scop' : 'cop'] : endlessSet(c);
    return `${endlessFile(set[0])}#set=${set.join(',')}`;
  }
  if (CC0_MUSIC[game]) return new URL(`music/cc0/${power ? CC0_POWER : CC0_MUSIC[game]}.mp3`, import.meta.url).href;
  let dir = game === 'AW2' && !DS_ONLY.has(c) ? 'aw2' : 'aw-ds';
  if (c === 'sturm') dir = 'aw2';
  if (!power) return `${BASE}/${dir}/t-${c}.ogg`;
  return `${BASE}/${dir}/t-${BLACK_HOLE.has(c) ? 'bh' : 'ally'}-${power === 'scop' ? 'super-co-power' : 'co-power'}.ogg`;
}

// The CC0 effects (Kenney's packs, CC0 1.0; a rotor and a sub's hum made here): this repo's own
// files, in web/sfx/cc0 (see its README), one standing in for several of the game's sounds.
const CC0 = {
  'move-inf': 'walk', 'move-mech': 'march', 'move-tread-light': 'tread-light', 'move-tread-heavy': 'tread-heavy',
  'move-tires-light': 'tires-light', 'move-tires-heavy': 'tires-heavy', 'move-plane': 'jet', 'move-bcopter': 'rotor',
  'move-tcopter': 'rotor', 'move-naval': 'naval', 'move-sub': 'sub', 'move-piperunner': 'pipe',
  'unit-explode': 'explode', 'unit-capture-ally': 'capture-done', 'unit-capture-progress': 'capture-progress',
  'unit-supply': 'supply', 'unit-attack-pipe-seam': 'seam',
};
/** An effect's URL: the game's sound (set 'game', from the Music Player's server), or its CC0
 *  stand-in (set 'cc0'; every rolloff is the one engine winding down). Null: no such sound. */
export function sfxURL(name, set = 'game') {
  if (set !== 'cc0') return `${BASE}/sfx/${name}.ogg`;
  const f = name.endsWith('-rolloff') ? 'rolloff' : CC0[name];
  return f ? new URL(`sfx/cc0/${f}.mp3`, import.meta.url).href : null;
}

/** The sounds for one storyboard step: [{name, at (s after the step starts), stop (s, to cut a
 *  loop)}]. kind: the moving unit's kind; seconds: the step's length on the timeline. */
export function stepSounds(st, { kind = null, seconds = 0 } = {}) {
  switch (st.type) {
    case 'move': {
      const k = ALIAS[kind] ?? kind;
      if (!MOVE[k] || (st.path?.length ?? 0) < 2) return [];
      const out = [{ name: MOVE[k], at: 0, stop: seconds }];
      if (ROLLOFF.has(k)) out.push({ name: `${MOVE[k]}-rolloff`, at: seconds });
      return out;
    }
    case 'fire': {
      const dead = [st.attacker, st.defender].some((s) => s && s.display_hp != null && s.display_hp <= 0);   // null: hidden HP (Sonja)
      return dead ? [{ name: 'unit-explode', at: Math.min(0.6, seconds * 0.6) }] : [];
    }
    case 'capture': return [{ name: st.done ? 'unit-capture-ally' : 'unit-capture-progress', at: 0.1 }];
    case 'build': return [{ name: 'unit-supply', at: 0 }];
    case 'join': return [{ name: 'unit-supply', at: 0 }];
    case 'other': return st.action === 'AttackSeam' ? [{ name: 'unit-attack-pipe-seam', at: 0 }] : [];
    default: return [];
  }
}

/** Plays music and effects. Nothing sounds until on() is called from a click (browsers allow
 *  audio only after the viewer interacts).
 *
 *  Effects go through one AudioContext: each file is fetched and decoded once, and each play is a
 *  short-lived buffer source that frees itself when it ends. (A new <audio> per effect piles up
 *  media players until the browser stops starting new ones, which silenced effects after a while
 *  while the music played on.) If decoding fails (a browser without Ogg in Web Audio), effects
 *  fall back to a few reused <audio> elements. */
export class Sound {
  constructor({ music = 0.35, sfx = 0.5, game = 'cc0-endless', effects = 'game' } = {}) {
    this.enabled = false; this.vol = { music, sfx }; this.game = game;
    this.effects = effects === 'cc0' ? 'cc0' : 'game';   // which effects: the game's, or CC0 stand-ins
    this.track = null; this.trackURL = null;
    this.setAt = new Map();   // theme URL -> how far along its set (themeFiles) it has got
    this.pending = null;   // the theme to play once the one playing has played through (playTheme)
    this.wholeTracks = false;   // true: a new theme (not forced) always waits for the end of the track playing, never cutting in mid-track
    this.ctx = null; this.gain = null; this.buffers = new Map(); this.live = new Set();
    this.pool = []; this.useElements = false;
    this.recent = new Map();   // effect name -> when it last started (play: no pile-ups)
    this.stats = { played: 0, failed: 0 };   // for checking from the console / tests
    this.resume = null;   // {url, file, t}: where a theme was when the page went away (a reload)
    this.onTrack = () => {};   // (file | null): a theme's file started playing, or the music stopped
    this.onBlocked = () => {};   // (blocked: boolean) the browser is holding sound back until a click
  }

  on() {
    const playing = this.enabled && this.track && !this.track.paused;   // already on (a page in nav.js's shell): carry on
    this.enabled = true;
    try {
      this.ctx ??= new (window.AudioContext || window.webkitAudioContext)();
      if (!this.gain) { this.gain = this.ctx.createGain(); this.gain.connect(this.ctx.destination); }
      this.gain.gain.value = this.vol.sfx;
      this.ctx.resume?.();
    } catch { this.useElements = true; }
    if (playing) return;
    const u = this.pending ?? this.trackURL;
    this.pending = null;
    if (u) this.playTheme(u, true);
  }

  off() {
    this.enabled = false;
    if (this.track) { this.track.pause(); this.track._held = false; }
    this.onTrack(null);
    this.stopAll();
  }

  stopAll() {
    this.stopCues();
    for (const n of this.live) { try { n.stop(); } catch {} }
    this.live.clear();
    for (const a of this.pool) a.pause();
  }

  setVolume(kind, v) {
    this.vol[kind] = v;
    if (kind === 'music' && this.track) this.track.volume = v;
    else if (kind === 'music' && v && this.enabled && this.trackURL) this.playTheme(this.trackURL, true);   // up from 0
    if (kind === 'sfx' && this.gain) this.gain.gain.value = v;
  }

  /** Loop a theme (by URL); the same URL keeps playing. A theme plays through at least once: a
   *  new one (not forced) waits for the end of its first play, then takes over (a power's theme
   *  cuts in at once). Turns can be far shorter than a theme (the Arena's bots, 8 seats: each
   *  seat's CO theme came on for a few seconds, 2026-12-05). */
  playTheme(url, force = false) {
    if (url && url === this.trackURL && this.pending) { this.pending = null; if (this.track) this.track.loop = themeFiles(url).length < 2; }   // back to the one playing: it carries on
    if (url && url !== this.trackURL && !force && this.enabled && this.going() && !isPowerTheme(url) && (this.wholeTracks || this.firstPlayLeft() > 0)) {
      this.pending = url; this.track.loop = false;   // 'ended' (below) plays it
      return;
    }
    if (!url || (url === this.trackURL && !force && this.going())) { this.trackURL = url; return; }
    this.trackURL = url; this.pending = null;
    if (!this.enabled || !this.vol.music) return;   // music at 0 (the stream's kiosk view): no player at all
    // A set's themes play in turn, and each start of the set begins one further along it.
    const files = themeFiles(url);
    const back = this.resume?.url === url ? files.indexOf(this.resume.file) : -1;   // a reload: the file that was playing
    const k = back >= 0 ? back : (this.setAt.get(url) ?? -1) + 1;
    this.setAt.set(url, k);
    this.startFile(url, files[k % files.length]);
  }

  /** Play one file of the theme `url` (the theme stays this.trackURL). */
  /** Skip to the set's next theme (a single-theme set has nothing to skip to). Returns whether it skipped. */
  skip() {
    const files = themeFiles(this.trackURL || '');
    if (!this.track || files.length < 2) return false;
    const k = (this.setAt.get(this.trackURL) ?? 0) + 1;
    this.setAt.set(this.trackURL, k);
    this.startFile(this.trackURL, files[k % files.length]);
    this.track._through = true;
    return true;
  }
  startFile(url, file) {
    const old = this.track;
    const a = new Audio(file);
    a.loop = themeFiles(url).length < 2; a.volume = this.vol.music;
    // Whether it has played through once yet (looping wraps currentTime back to the start).
    a._last = 0; a._through = false;
    a._held = true;   // until it plays: the browser may hold it back for a click
    a.addEventListener('timeupdate', () => { if (a.currentTime < a._last - 1) a._through = true; a._last = a.currentTime; });
    a.addEventListener('ended', () => {
      if (this.track !== a) return;
      const next = this.pending; this.pending = null;
      if (next) return this.playTheme(next, true);
      const files = themeFiles(this.trackURL);   // the set's next theme, or the same one again
      if (files.length > 1) {
        const k = (this.setAt.get(this.trackURL) ?? 0) + 1;
        this.setAt.set(this.trackURL, k);
        this.startFile(this.trackURL, files[k % files.length]);
        this.track._through = true;   // the set has played through a theme: a new one may take over
      } else { a.loop = true; a.play().catch(() => {}); }
    });
    a.onerror = () => {   // no such theme on this soundtrack: try the other one, then stay quiet
      if (url.includes('/aw-ds/')) this.playTheme(url.replace('/aw-ds/', '/aw2/'), true);
    };
    // Pick up where the same theme was before a reload.
    if (this.resume?.url === url && (!this.resume.file || this.resume.file === file) && this.resume.t > 0) {
      const t = a._from = this.resume.t;   // its spot, until the file is in
      a.addEventListener('loadedmetadata', () => { a._from = null; try { a.currentTime = t % (a.duration || Infinity); } catch {} }, { once: true });
    }
    this.resume = null;
    // Just after a reload Chrome can refuse the first play() and allow it a moment later (the
    // tab's earlier click carries over once the page is up): try again a few times.
    const tries = [300, 800, 1500, 3000, 6000];
    // Held back is shown at once (the speaker muted, "Click to unmute"); the retries carry on quietly.
    const go = () => a.play().then(() => { a._held = false; this.onBlocked(false); }, (e) => {
      if (e?.name !== 'NotAllowedError') { a._held = false; return; }
      this.onBlocked(true);
      if (!tries.length) return;
      (globalThis.__labNative?.setTimeout ?? setTimeout)(() => { if (this.track === a && this.enabled && a.paused) go(); }, tries.shift());   // nav.js's shell stops the page's own timers
    });
    go();
    if (old) { old.pause(); old.removeAttribute('src'); old.load(); }   // release its player
    this.track = a;
    this.onTrack(file);
  }

  /** Whether a track plays, or waits only for the browser to let it. */
  going() { return !!this.track && (!this.track.paused || this.track._held); }

  /** Where the music is, for the next page ({url, file, t}), or null. Paused counts too: going back to a page it
   *  kept, Chrome pauses the page left before that page's pagehide. */
  spot() { const a = this.track; return this.enabled && a?.src ? { url: this.trackURL, file: a.src, t: a._from ?? a.currentTime } : null; }

  /** Seconds left in the theme's first play (0 once it has played through, or if unknown). */
  firstPlayLeft() {
    const a = this.track;
    if (a?._from) return Infinity;   // carried on from the last page, its file still loading
    if (!a || a._through || !isFinite(a.duration) || !a.duration) return 0;
    return Math.max(0, a.duration - a.currentTime);
  }

  /** The effects to play: 'game' or 'cc0'. */
  setEffects(set) {
    this.effects = set === 'cc0' ? 'cc0' : 'game';
    this.stopAll();
  }

  buffer(url) {
    if (!this.buffers.has(url)) {
      const p = fetch(url).then((r) => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
        .then((b) => new Promise((ok, no) => this.ctx.decodeAudioData(b, ok, no)));
      p.catch(() => {});
      this.buffers.set(url, p);
    }
    return this.buffers.get(url);
  }

  /** One effect, now; if stop is given, it loops and is cut after that many seconds (movement). */
  play(name, stop = null) {
    if (!this.enabled || !this.vol.sfx) return;
    const url = sfxURL(name, this.effects);
    if (!url) return;
    // Fast playback (stacked steps, a turn played quickly) can start one effect on top of itself:
    // the same effect again within 120 ms is dropped, and a new movement loop cuts its last one.
    const now = performance.now(), last = this.recent.get(name);
    if (last != null && now - last < 120) return;
    this.recent.set(name, now);
    if (stop) for (const n of this.live) if (n._name === name && n.loop) { try { n.stop(); } catch {} }
    if (this.useElements || !this.ctx) return this.playElement(url, stop);
    if (this.ctx.state === 'suspended') this.ctx.resume?.();
    this.buffer(url).then((buf) => {
      if (!this.enabled) return;
      const n = this.ctx.createBufferSource();
      n.buffer = buf; n.loop = !!stop; n._name = name; n.connect(this.gain);
      n.onended = () => { n.disconnect(); this.live.delete(n); };
      this.live.add(n);
      n.start();
      if (stop) n.stop(this.ctx.currentTime + stop);
      this.stats.played++;
    }, () => { this.stats.failed++; this.useElements = true; this.playElement(url, stop); });
  }

  /** Timed effects by URL: [{url, at (s from now), until (s, or null: to its end)}], e.g. a CO
   *  power's AW2 sounds from libaw's viewer. stopCues() cuts them (the animation was cut). */
  playCues(cues) {
    if (!this.enabled || !this.vol.sfx || this.useElements || !this.ctx) return;
    this.stopCues();
    if (this.ctx.state === 'suspended') this.ctx.resume?.();
    const id = this.cueId = (this.cueId ?? 0) + 1, t0 = this.ctx.currentTime;
    this.cues = new Set();
    for (const c of cues.slice(0, 80)) {
      if (!String(c?.url).startsWith('https://raw.githubusercontent.com/agmccar/')) continue;   // agm's sprite repository only
      this.buffer(c.url).then((buf) => {
        if (id !== this.cueId || !this.enabled) return;
        const at = t0 + Math.max(0, +c.at || 0);
        if (at < this.ctx.currentTime - 0.05) return;
        const n = this.ctx.createBufferSource(), g = this.ctx.createGain();
        n.buffer = buf; n.connect(g).connect(this.gain);
        n.start(Math.max(at, this.ctx.currentTime));
        if (c.until != null) { const end = t0 + +c.until; g.gain.setValueAtTime(1, end); g.gain.linearRampToValueAtTime(0, end + 0.005); n.stop(end + 0.005); }
        n.onended = () => { n.disconnect(); this.cues?.delete(n); };
        this.cues.add(n);
        this.stats.played++;
      }, () => { this.stats.failed++; });
    }
  }

  stopCues() {
    this.cueId = (this.cueId ?? 0) + 1;
    for (const n of this.cues ?? []) { try { n.stop(); } catch {} }
    this.cues?.clear();
  }

  // Fallback: at most 8 <audio> elements, reused.
  playElement(url, stop) {
    let a = this.pool.find((x) => x.paused || x.ended);
    if (!a) { if (this.pool.length >= 8) return; a = new Audio(); this.pool.push(a); }
    clearTimeout(a._stop);
    a.src = url; a.volume = this.vol.sfx; a.loop = !!stop; a.currentTime = 0;
    a.play().then(() => this.stats.played++, () => this.stats.failed++);
    if (stop) a._stop = setTimeout(() => a.pause(), stop * 1000);
  }
}
