// The header's controls, the same on every Battle Lab page (Battleground, Arena, Spectate and its
// replays): the speaker (sound on or off), and Settings (theme, the board's look, input, sound and
// volumes). Each page mounts them in its <div id="controls"> and says what a change means for its
// board through the callbacks below. Kept in this browser under the same keys on every page
// (battle-lab-theme, battle-lab-look, battle-lab-sound, battle-lab-menu; sound on/off per tab).
import { Sound, rotationURL, themeFiles } from './sound.js';
const $ = (id) => document.getElementById(id);

export const CONTROLS = `      <span id="vote" class="vote" hidden><button id="vote-name" type="button" aria-haspopup="true" aria-controls="menu" title="Sound settings"></button></span>
      <button id="speaker" class="icon speaker" aria-pressed="false" aria-label="Sound" title="Sound off"><svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H2v6h4l5 4V5z" fill="currentColor"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/></svg></button>
      <span class="gear"><button id="gear" class="icon" aria-haspopup="true" aria-expanded="false" aria-label="Settings" title="Settings"><svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg></button>
        <div class="menu" id="menu" hidden>
          <div class="mtabs" role="tablist">
            <button role="tab" data-pane="look" aria-selected="true">Board</button>
            <button role="tab" data-pane="moves" aria-selected="false">Input</button>
            <button role="tab" data-pane="sound" aria-selected="false">Sound</button>
          </div>
          <div class="pane" data-pane="look">
          <label class="row">Theme <select id="s-theme"><option value="auto">System</option><option value="light">Light</option><option value="dark">Dark</option>
            <optgroup label="Armies"><option value="os">Orange Star</option><option value="bm">Blue Moon</option><option value="ge">Green Earth</option><option value="yc">Yellow Comet</option><option value="bh">Black Hole</option><option value="army">Auto (army to move)</option></optgroup>
            <optgroup label="More"><option value="nord">Nord</option><option value="tokyo">Tokyo Night</option><option value="classic">Classic</option></optgroup></select></label>
          <label class="row" title="A darker, GBA-like tone">Dim map <input type="checkbox" id="s-dim"></label>
          <p class="hint">Alt+T toggles. Army, Nord and Tokyo Night from <a href="https://greasyfork.org/en/scripts/608154-awbw-colorschemes-themes" title="AWBW Colorschemes &amp; Themes by TheFineMelody (MIT)">TheFineMelody's themes</a> (MIT).</p>
          <hr style="border:0;border-top:1px solid var(--line);margin:2px 0">
          <label class="row">Tileset <select id="s-art"><option value="awbw">AWBW</option><option value="libaw">libaw</option></select></label>
          <label class="row">Animate <input type="checkbox" id="s-anim"></label>
          <label class="row">Shoals <select id="s-shoals"><option value="custom">Custom</option><option value="classic">Classic</option></select></label>
          <label class="row">HP bars <input type="checkbox" id="s-hp"></label>
          <label class="row">Follow the action <input type="checkbox" id="s-camera"></label>
          <label class="row" title="Arena fog games: clouds over what the bot to move can't see">Fog cloud <input type="checkbox" id="s-cloud"></label>
          <label class="row" title="How a CO power is shown">Powers <select id="s-powanim"><option value="off">Off</option><option value="simple">Simple</option><option value="aw2">Animated</option></select></label>
          <p class="hint" id="s-powanim-credit" hidden>Animations and sounds by agm's <a href="https://github.com/agmccar/AWBW-Power-Animation">AWBW Power Animation</a> (MIT); its art and sounds load from its sprite repository.</p>
          <label class="row" title="Canvas draws the map as one picture instead of thousands of pieces: lighter on huge maps. Switches in place.">Renderer <select id="s-render"><option value="svg">SVG</option><option value="canvas">Canvas</option></select></label>
          <p class="hint">Drawn by <a href="https://github.com/collinjackson/libaw">libaw</a>'s replay viewer; these are its settings.</p>
          </div>
          <div class="pane" data-pane="moves" hidden>
          <label class="row">Ghost Input <input type="checkbox" id="s-ghost"></label>
          <p class="hint">A cursor plays each move as the player made it: the unit's range, the arrow along its path, its menu, and for an attack its targets. Inspired by <a href="https://greasyfork.org/en/scripts/604828-awbw-ghost-input">AWBW Ghost Input</a> by onetrickwolf, which does this live on AWBW.</p>
          <label class="row" title="A player's moves overlap, at 2× speed, no Ghost Input. Auto: off">Fast turns <select id="s-fast"><option value="auto">Auto</option><option value="on">On</option><option value="off">Off</option></select></label>
          <label class="row">Terrain info <input type="checkbox" id="s-tip"></label>
          <p class="hint">Hovering or tapping a tile shows the unit on it and its terrain, with defence stars.</p>
          </div>
          <div class="pane" data-pane="sound" hidden>
          <div class="row track-now" id="track-now" hidden><span id="track-title"></span><span class="track-votes"><button id="vote-up" type="button" class="chipbtn" aria-pressed="false" title="Love this track">❤️ Love</button><button id="vote-down" type="button" class="chipbtn" aria-pressed="false" title="Skip (and play it less)">⏭️ Skip</button></span></div>
          <label class="row">Sound <input type="checkbox" id="s-sound"></label>
          <label class="row">Music volume <input type="range" id="s-music" min="0" max="1" step="0.05"></label>
          <label class="row">Effects volume <input type="range" id="s-sfx" min="0" max="1" step="0.05"></label>
          <label class="row">Music <select id="s-game"><option value="cc0-endless">CC0: Endless</option><option value="cc0-march">CC0: March</option><option value="cc0-retro">CC0: Retro</option><option value="DS">Dual Strike</option><option value="AW2">Advance Wars 2</option></select></label>
          <label class="row">Effects <select id="s-effects"><option value="game">AWBW Music Player</option><option value="cc0">CC0</option></select></label>
          <p class="hint">Dual Strike, Advance Wars 2 and the Music Player's effects are as in <a href="https://greasyfork.org/en/scripts/518170-improved-awbw-music-player">Improved AWBW Music Player</a> by DeveloperJose and _twiggy; that audio loads from its author's site. The CC0 music (Zane Little, Juhani Junkala, Wolfgang, via OpenGameArt) and effects (<a href="https://kenney.nl">Kenney</a>) are this page's own. Volume at 0 turns either off.</p>
          </div>
        </div></span>
    `;

/** Puts the controls in the page's header (once). soundOnly: a page with no board, whose Settings
 *  has just the Sound tab. */
export function mountControls({ soundOnly = false } = {}) {
  if (!$('controls') || $('controls').children.length) return;
  $('controls').innerHTML = CONTROLS;
  if (!soundOnly) return;
  for (const el of $('controls').querySelectorAll('.mtabs, .pane:not([data-pane="sound"])')) el.remove();
  $('controls').querySelector('.pane[data-pane="sound"]').hidden = false;
}

/** A page with no board (Stats, Predict, Playtest, the campaign's lists): the speaker and Settings
 *  (Sound only), playing the Endless soundtrack's themes in turn. */
export function initPageSound() {
  if (!$('controls')) return null;
  mountControls({ soundOnly: true });
  initMenu();
  return initSound();
}

/** Plays every Endless theme in turn (rotationURL), from a random one on a page's first play. */
export function playRotation(sound, force = false) {
  const url = rotationURL(sound.game), n = themeFiles(url).length;
  if (n > 1 && !sound.setAt.has(url) && sound.resume?.url !== url) sound.setAt.set(url, Math.floor(Math.random() * n) - 1);
  sound.playTheme(url, force);
}

// Theme: Auto (the system's), Light or Dark, per browser.
export const isDark = () => document.documentElement.dataset.theme === 'dark' || (document.documentElement.dataset.theme !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches);
let onTheme = () => {};
/** Sets the theme (not saved; the menu saves it). libaw's viewers (the board, the reel) take the
 *  same theme for their menus, tips and captions. */
// Palettes (lab.css data-palette): each with its scheme, which libaw's viewers and the board's
// margin take. 'army' follows the army to move (followArmy) in the system's scheme.
export const PALETTES = { os: 'light', yc: 'light', bm: 'dark', ge: 'dark', bh: 'dark', nord: 'dark', tokyo: 'dark', classic: 'light' };
// Every army's nearest of the five army palettes, for Auto (army to move).
const ARMY_PALETTE = { os: 'os', rf: 'os', ab: 'os', pc: 'os', bd: 'yc', yc: 'yc', uw: 'yc', bm: 'bm', ci: 'bm', aa: 'bm', tg: 'bm',
  ge: 'ge', js: 'ge', ar: 'ge', bh: 'bh', pl: 'bh', ne: 'bh', gs: 'bh', sc: 'bh', wn: 'bh' };
let themeChoice = 'auto';
export function setTheme(t, first = false) {
  const was = isDark(), r = document.documentElement;
  if (!(t in PALETTES) && !['auto', 'light', 'dark', 'army'].includes(t)) t = 'auto';
  themeChoice = t;
  const scheme = PALETTES[t] ?? (t === 'light' || t === 'dark' ? t : null);
  if (scheme) r.dataset.theme = scheme; else delete r.dataset.theme;
  if (PALETTES[t]) r.dataset.palette = t; else if (t !== 'army') delete r.dataset.palette;
  r.classList.toggle('army-follow', t === 'army');
  if (t === 'army' && armyNow) followArmy(armyNow);
  $('s-theme').value = t;
  onTheme(t, first || isDark() !== was);
  const lt = scheme ?? 'auto';
  for (const f of document.querySelectorAll('iframe')) if (f.src.includes('/libaw/')) f.contentWindow?.postMessage({ type: 'libaw-theme', theme: lt }, location.origin);
}
/** The army whose turn the board shows (an AWBW country code): Auto (army to move) takes its palette. */
let armyNow = null;
export function followArmy(code) {
  armyNow = code || null;
  if (themeChoice !== 'army') return;
  const p = ARMY_PALETTE[armyNow];
  if (p) document.documentElement.dataset.palette = p; else delete document.documentElement.dataset.palette;
}
/** cb(theme, flipped): the page repaints around the board (flipped: light and dark swapped). */
export function initTheme(cb) {
  if (cb) onTheme = cb;
  let theme = 'auto';
  try { theme = localStorage.getItem('battle-lab-theme') || 'auto'; } catch {}
  setTheme(theme, true);
  const choose = (t) => { try { localStorage.setItem('battle-lab-theme', t); if (t !== 'auto') localStorage.setItem('battle-lab-theme-last', t); } catch {} setTheme(t); };
  $('s-theme').onchange = () => choose($('s-theme').value);
  // Alt+T: your theme and System, back and forth (not while typing).
  addEventListener('keydown', (e) => {
    if (!e.altKey || e.ctrlKey || e.metaKey || e.code !== 'KeyT') return;
    const el = document.activeElement;
    if (el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName))) return;
    e.preventDefault();
    let last = 'dark';
    try { last = localStorage.getItem('battle-lab-theme-last') || last; } catch {}
    choose(themeChoice === 'auto' ? last : 'auto');
  });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { if ($('s-theme').value === 'auto') onTheme('auto', true); });
}

/** Sound, and the speaker and Sound tab that drive it. boardTheme(force): play the theme for what
 *  the board shows now (no board: the Endless rotation). Returns {sound, setSound, wakeSound, hearBoard}. */
export function initSound({ boardTheme = null } = {}) {
  boardTheme ??= (force) => playRotation(sound, force);
  // Sound: off until the viewer turns it on (browsers need a click first). Volumes and soundtrack
  // are remembered; whether it's on is not, so a reload never starts playing by itself.
  const SPK_ON = '<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H2v6h4l5 4V5z" fill="currentColor"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M19 5a10 10 0 0 1 0 14"/></svg>';
  const SPK_OFF = '<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H2v6h4l5 4V5z" fill="currentColor"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/></svg>';
  // Music defaults to the page's own CC0: Endless soundtrack (2026-12-13; it was Dual Strike). Settings saved
  // before then (no v) stored 'DS' whenever a volume changed, chosen or not, so an old 'DS' counts as the old
  // default and gives way to the new one; any other old choice, and every choice saved since (v: 2), is kept.
  const SOUND_DEFAULT = { music: 0.35, sfx: 0.5, game: 'cc0-endless', effects: 'game' };
  let soundPrefs = { ...SOUND_DEFAULT };
  try {
    const saved = JSON.parse(localStorage.getItem('battle-lab-sound') || '{}');
    if (!saved.v && saved.game === 'DS') delete saved.game;
    Object.assign(soundPrefs, saved);
  } catch {}
  // In the shell (nav.js: a page in a frame while the music plays on) the music is the shell's, so it
  // plays straight through page changes.
  const host = window.__labHost, shared = host?.sound(soundPrefs) || null;
  const sound = shared || new Sound(soundPrefs);
  window.__sound = sound;   // for checking from the console
  sound.id ??= Math.random().toString(36).slice(2);   // whose music a saved spot is
  trackVotes(sound);
  const saveSound = () => { try { localStorage.setItem('battle-lab-sound', JSON.stringify({ v: 2, music: sound.vol.music, sfx: sound.vol.sfx, game: sound.game, effects: sound.effects })); } catch {} };
  function setSound(on) {
    if (on) sound.on(); else sound.off();
    $('speaker').setAttribute('aria-pressed', String(on)); $('speaker').title = on ? 'Sound on' : 'Sound off';
    $('speaker').innerHTML = on ? SPK_ON : SPK_OFF;
    $('s-sound').checked = on;
    try { sessionStorage.setItem('battle-lab-sound-on', on ? '1' : ''); } catch {}
    if (on) {
      // Carry on the track that was playing on the last page (this tab), from the same spot; this page's
      // own theme waits for it to end (playTheme holds a new theme until the first play is through).
      const r = sound.resume;
      if (r?.url && r.t > 0 && !sound.track) sound.playTheme(r.url, true);
      boardTheme();
    }
  }
  // Sound on or off is remembered per tab (a reload keeps it). Browsers hold audio back until the
  // page is touched, so after a reload it starts with the first click or key.
  let wokeAt = 0;
  function wakeSound() { if (sound.enabled && $('speaker').classList.contains('blocked')) wokeAt = Date.now(); if (!sound.enabled) return;
    sound.ctx?.resume?.();
    // The theme held back after a reload is already at its old spot: play that one. One already
    // playing carries on (a click on the board restarted it from the top).
    if (sound.track?.paused && sound.track.src) sound.track.play().then(() => sound.onBlocked(false), () => {});
    else if (!sound.track || sound.track.paused) boardTheme(true);
  }
  // Held back (the browser lets a site play sound only after a click, unless it has played a lot there
  // before, as Twitch has): as Twitch does, the speaker shows muted and "Click to unmute" shows over
  // the board for a few seconds. Any click or key, on the board too, brings the sound in.
  let unmuteTimer = 0;
  sound.onBlocked = (blocked) => {
    const held = blocked && sound.enabled, was = $('speaker').classList.contains('blocked');
    $('speaker').classList.toggle('blocked', held);
    $('speaker').innerHTML = held || !sound.enabled ? SPK_OFF : SPK_ON;
    $('speaker').title = held ? 'Click to unmute (the browser holds sound back until the page is clicked)' : sound.enabled ? 'Sound on' : 'Sound off';
    const u = $('unmute');
    if (!u) return;   // a page with no board yet
    // The overlay only once it's clearly held (just after a reload Chrome often lets it play a moment later).
    if (held && !was) { clearTimeout(unmuteTimer); unmuteTimer = setTimeout(() => {
      if (!$('speaker').classList.contains('blocked')) return;
      u.hidden = false; requestAnimationFrame(() => u.classList.add('on'));
      unmuteTimer = setTimeout(() => u.classList.remove('on'), 4000);
    }, 1500); }
    if (!held) { clearTimeout(unmuteTimer); u.classList.remove('on'); }
  };
  const wakeIfHeld = () => { if ($('speaker').classList.contains('blocked')) wakeSound(); };
  for (const ev of ['pointerdown', 'keydown']) { addEventListener(ev, wakeSound, { once: true, capture: true }); addEventListener(ev, wakeIfHeld, { capture: true }); }
  // The board is its own page (an iframe): listen in it too. A click there counts for this page as well.
  function hearBoard(f) {
    f.addEventListener('load', () => { try { for (const ev of ['pointerdown', 'keydown']) f.contentWindow.addEventListener(ev, wakeIfHeld, { capture: true }); } catch {} });
    // A CO power's AW2 sounds (libaw's viewer, Power animations: AW2 art): with sound on and the
    // game's effects (not the CC0 set). The viewer says when the animation is cut.
    f.addEventListener('load', () => {
      try {
        f.contentWindow.addEventListener('libaw-power-sounds', (e) => { if (sound.effects !== 'cc0') sound.playCues(e.detail?.sounds ?? []); });
        f.contentWindow.addEventListener('libaw-power-stop', () => sound.stopCues());
      } catch {}
    });
  }
  try { if (sessionStorage.getItem('battle-lab-sound-on')) queueMicrotask(() => setSound(true)); } catch {}
  // Where the theme was, so a reload carries on from there (per tab, like sound on/off).
  if (!sound.track) try { sound.resume = JSON.parse(sessionStorage.getItem('battle-lab-theme-at') || 'null'); } catch {}
  addEventListener('pagehide', () => {
    try { sessionStorage.setItem('battle-lab-theme-at', JSON.stringify(sound.spot() ? { ...sound.spot(), by: sound.id } : sound.enabled ? sound.resume : null)); } catch {}
  });
  // Back or forward to a page the browser kept as it was: it goes on with what played last, not with its own old track. The page
  // just left may save its spot only after this one shows, so this waits for it, a second at most.
  addEventListener('pageshow', (e) => {
    if (!e.persisted) return;
    if (sound.enabled) sound.track?.pause();
    const until = Date.now() + 1000, look = () => {
      let on = false, at = null;
      try { on = !!sessionStorage.getItem('battle-lab-sound-on'); at = JSON.parse(sessionStorage.getItem('battle-lab-theme-at') || 'null'); } catch {}
      if (!on) { if (sound.enabled) setSound(false); return; }
      if (!at?.url || at.by === sound.id) {
        if (Date.now() < until) { (window.__labNative?.setTimeout ?? setTimeout)(look, 50); return; }
        if (sound.enabled && sound.track?.paused) sound.track.play().catch(() => {});
        return;
      }
      try { sessionStorage.removeItem('battle-lab-theme-at'); } catch {}      // another frame of this page has the same music
      sound.resume = at; sound.pending = null;
      if (sound.enabled) { sound.playTheme(at.url, true); boardTheme(); }
      else { sound.trackURL = null; sound.track = null; setSound(true); }
    };
    look();
  });
  // A click on the speaker while sound is held back resumes it rather than turning it off.
  $('speaker').onclick = (e) => {
    e.stopPropagation();
    if (Date.now() - wokeAt < 1500) return;   // this click was the one that resumed it
    if ($('speaker').classList.contains('blocked')) { sound.onBlocked(false); wakeSound(); return; }
    setSound(!sound.enabled);
  };
  $('s-sound').onchange = () => setSound($('s-sound').checked);
  $('s-music').value = sound.vol.music; $('s-sfx').value = sound.vol.sfx; $('s-game').value = sound.game; $('s-effects').value = sound.effects;
  $('s-music').oninput = () => { sound.setVolume('music', +$('s-music').value); saveSound(); };
  $('s-sfx').oninput = () => { sound.setVolume('sfx', +$('s-sfx').value); saveSound(); };
  $('s-game').onchange = () => { sound.game = $('s-game').value; saveSound(); boardTheme(true); };
  $('s-effects').onchange = () => { sound.setEffects($('s-effects').value); saveSound(); };
  if (shared?.track && !shared.track.paused) queueMicrotask(() => sound.onTrack(shared.track.src));   // the track playing on: its name by the speaker
  return { sound, setSound, wakeSound, hearBoard };
}

/** The board's settings (libaw's viewer options) and the menu's Board and Input tabs.
 *  onChange(key): redraw the board with them. Returns the settings (kept up to date). */
export function initLook(onChange = () => {}) {
  // HP bars are off by default (players preferred AWBW's numbers, 2026-11-26). Settings saved before
  // then (v < 2) always had hp: true, so that one is dropped from them.
  const LOOK_DEFAULT = { art: 'awbw', anim: true, shoals: 'custom', hp: false, camera: false, cloud: true, dim: false, fast: 'auto', ghost: true, ghostReplay: false, tip: true, render: 'svg', v: 2 };
  // Ghost Input has its own setting on the replay page, off by default (a map author's ask: a clean
  // replay); the live and stream boards keep theirs, on by default.
  const REPLAY_PAGE = document.body?.dataset.page === 'replay';
  let look = { ...LOOK_DEFAULT };
  try {
    const saved = JSON.parse(localStorage.getItem('battle-lab-look') || '{}');
    if (!(saved.v >= 2)) delete saved.hp;
    Object.assign(look, saved, { v: 2 });
  } catch {}
  const liveGhost = look.ghost;
  if (REPLAY_PAGE) look.ghost = look.ghostReplay;
  const saveLook = () => { try { localStorage.setItem('battle-lab-look', JSON.stringify(REPLAY_PAGE ? { ...look, ghost: liveGhost, ghostReplay: look.ghost } : look)); } catch {} };
  // ?render=canvas (or svg) on the page: that renderer for this visit (the menu's choice is kept).
  const rq = new URLSearchParams(location.search).get('render');
  if (rq === 'canvas' || rq === 'svg') look.render = rq;
  const ctl = { art: $('s-art'), anim: $('s-anim'), shoals: $('s-shoals'), hp: $('s-hp'), camera: $('s-camera'), cloud: $('s-cloud'), dim: $('s-dim'), fast: $('s-fast'), ghost: $('s-ghost'), tip: $('s-tip'), render: $('s-render'), powanim: $('s-powanim') };
  function syncMenu() {
    for (const [k, c] of Object.entries(ctl)) if (c) c[c.type === 'checkbox' ? 'checked' : 'value'] = k === 'powanim' ? powAnimShown(look) : look[k];
    ctl.anim.disabled = ctl.shoals.disabled = look.art !== 'awbw';
    if ($('s-powanim-credit')) $('s-powanim-credit').hidden = powAnimShown(look) !== 'aw2';
  }
  syncMenu();
  // Dim map: a filter on the board's frame (lab.css), no redraw.
  const dim = () => { if (look.dim) document.documentElement.dataset.dim = '1'; else delete document.documentElement.dataset.dim; };
  dim();
  for (const [k, c] of Object.entries(ctl)) if (c) c.onchange = () => {
    look[k] = c.type === 'checkbox' ? c.checked : c.value;
    saveLook();
    syncMenu();
    if (k === 'dim') return dim();
    // The renderer switches in place in every libaw board on the page: same moment, no reload.
    // Power animations switch in place too (libaw's viewer, js/powanim.js).
    if (k === 'powanim') { for (const f of document.querySelectorAll('iframe[src^="/libaw/"]')) f.contentWindow?.postMessage({ type: 'libaw-powanim', mode: look.powanim }, location.origin); return; }
    if (k === 'render') { for (const f of document.querySelectorAll('iframe[src^="/libaw/"]')) f.contentWindow?.postMessage({ type: 'libaw-render', render: look.render }, location.origin); return; }
    onChange(k);   // the page redraws its board with them
  };
  return look;
}

/** The power animation mode the menu shows: the reader's choice, else libaw's default (AWBW Power
 *  Animation on AWBW's art, simple on libaw's, off with reduced motion or Animate off). Only a
 *  choice is passed to the viewer (powAnimParam). */
function powAnimShown(look) {
  return look.powanim ?? (matchMedia('(prefers-reduced-motion: reduce)').matches || !look.anim ? 'off' : look.art === 'awbw' ? 'aw2' : 'simple');
}
/** &powanim= for libaw's viewer: the reader's choice, or '' (the viewer's own default). */
export function powAnimParam(look) {
  return ['off', 'simple', 'aw2'].includes(look?.powanim) ? `&powanim=${look.powanim}` : '';
}

/** The gear and its menu: opens and closes, its tabs remembered. Returns closeMenu (a click on
 *  the board, which is an iframe, should close it too). */
export function initMenu() {
  $('gear').onclick = (e) => { e.stopPropagation(); const m = $('menu'); m.hidden = !m.hidden; $('gear').setAttribute('aria-expanded', String(!m.hidden)); };
  $('menu').onclick = (e) => e.stopPropagation();
  // The settings menu's tabs (Board, Input, Sound; Input's pane is still "moves" for saved choices), remembered per browser.
  function menuPane(name) {
    for (const b of document.querySelectorAll('.mtabs button')) b.setAttribute('aria-selected', String(b.dataset.pane === name));
    for (const p of document.querySelectorAll('.menu .pane')) p.hidden = p.dataset.pane !== name;
    try { localStorage.setItem('battle-lab-menu', name); } catch {}
  }
  for (const b of document.querySelectorAll('.mtabs button')) b.onclick = () => menuPane(b.dataset.pane);
  try { const m = localStorage.getItem('battle-lab-menu'); if (m && document.querySelector(`.mtabs [data-pane="${m}"]`)) menuPane(m); } catch {}
  const closeMenu = () => { $('menu').hidden = true; $('gear').setAttribute('aria-expanded', 'false'); };
  document.addEventListener('battle-lab-open-sound', () => {
    if (document.querySelector('.mtabs [data-pane="sound"]')) menuPane('sound');
    $('menu').hidden = false; $('gear').setAttribute('aria-expanded', 'true');
  });
  // While Settings is open, the side panel under it dims and blurs (lab.css, html.menu-open).
  new MutationObserver(() => document.documentElement.classList.toggle('menu-open', !$('menu').hidden))
    .observe($('menu'), { attributes: true, attributeFilter: ['hidden'] });
  // A tap on the page outside the board closes the board's tile tip (libaw's viewer, in the iframe).
  addEventListener('pointerdown', (e) => { if (e.pointerType !== 'mouse') try { document.querySelector('.view iframe:last-of-type')?.contentWindow?.__replay?.hideTip?.(); } catch {} }, { capture: true });
  document.addEventListener('click', closeMenu);
  // Clicks on the board land in its iframe, not this page: listen there too.
  window.addEventListener('blur', () => setTimeout(() => { if (document.activeElement?.tagName === 'IFRAME') closeMenu(); }));
  return closeMenu;
}

/** Hot or not for the Endless soundtrack: ❤️ / ⏭️ beside the speaker on the track playing, one vote
 *  a track per browser (a random id kept in localStorage; the relay keeps only a hash of it, see
 *  server/track_votes.py), changed or taken back by clicking again. Settings → Sound lists the
 *  tracks by their votes. */
const RELAY_URL = (window.BATTLE_LAB_RELAY || '').replace(/\/$/, '');
const trackName = (t) => t.replace(/^endless-/, '').replace(/-/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()).replace(/\bCo\b/g, 'CO');
function trackVotes(sound) {
  if (!$('vote')) return;
  const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
  let voter = load('battle-lab-voter', null);
  if (typeof voter !== 'string' || !/^[A-Za-z0-9_-]{16,64}$/.test(voter)) {
    const b = crypto.getRandomValues(new Uint8Array(16));
    voter = btoa(String.fromCharCode(...b)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    try { localStorage.setItem('battle-lab-voter', JSON.stringify(voter)); } catch {}
  }
  const mine = load('battle-lab-votes', {});
  let track = null;
  const show = () => {
    $('vote').hidden = !track; $('track-now').hidden = !track;
    if (!track) return;
    $('track-title').textContent = '♪ ' + trackName(track);
    $('vote-name').textContent = '♪ ' + trackName(track) + (mine[track] === 1 ? ' ❤️' : '');
    $('vote-name').title = `Now playing: ${trackName(track)} (CC0: Endless)`;
    $('vote-up').setAttribute('aria-pressed', String(mine[track] === 1));
    $('vote-down').setAttribute('aria-pressed', String(mine[track] === -1));
  };
  sound.onTrack = (file) => { const m = /\/(endless-[a-z0-9-]+)\.mp3/.exec(file || ''); track = m ? m[1] : null; show(); };
  const cast = (v) => {
    if (!track) return;
    const t = track, next = mine[t] === v ? 0 : v;
    if (next) mine[t] = next; else delete mine[t];
    try { localStorage.setItem('battle-lab-votes', JSON.stringify(mine)); } catch {}
    show();
    fetch(`${RELAY_URL}/music/vote`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ track: t, voter, v: next }) })
      .then((r) => (r.ok ? r.json() : null)).then((d) => { if (d && t === track) $('vote-name').title = `Now playing: ${trackName(t)} · ❤️ ${d.up} · ⏭️ ${d.down}`; }).catch(() => {});
  };
  // The track name opens Settings on its Sound tab: Love and Skip are at its top, with every sound setting.
  $('vote-name').onclick = (e) => { e.stopPropagation(); document.dispatchEvent(new CustomEvent('battle-lab-open-sound')); };
  $('vote-up').onclick = () => cast(1);
  $('vote-down').onclick = () => { if (mine[track] !== -1) cast(-1); sound.skip?.(); };
}
