# Map editor

The map editor is at `/editor` (Map editor in the header).

Make AWBW maps in the browser, on libaw's board in AWBW's art or libaw's, light or dark. Nothing
is stored anywhere but your browser: the map you're editing is kept there (one draft, so a reload
loses nothing; New map clears it), and **export** is how you keep a map or take it to AWBW.

## Features

- Paint terrain with a brush (sizes 1 to 7), fill, rectangle and eyedropper; undo and redo. Every
  AWBW terrain and building, each army's (all 20) and neutral. Roads, rivers, pipes, shoals,
  bridges and pipe seams join their neighbors as you paint (turn Join off to place exact pieces);
  seas and shoals join themselves in AWBW's art, as on AWBW.
- Symmetry: mirror left–right or top–bottom, rotate 180°, mirror both ways, or rotate 90° (square
  maps); a building or unit's copy goes to the next army (Orange Star's HQ becomes Blue Moon's).
- Units: any unit for any army, with counts per army.
- New maps up to 100×100 (AWBW's own limit may be lower: a hint says so past 50×50); resize or
  crop, keeping the map at any corner, side or the middle.
- Import: AWBW's map text, the editor's JSON, a units list, or a finished AWBW game's map (from
  the replay mirror, as Spectate loads it), by file, paste or drop.
- Export: AWBW's map text (copy or download), the units list, JSON, and a PNG.
- Image to map: the image is reduced to its few dominant colors (k-means in OKLab, k picked by an
  elbow test, at most 8, transparent a color of its own), and each color gets ONE terrain, so a
  color with no close terrain can't come out as a checkerboard of two. A table (swatch, share,
  terrain) shows the choice and lets you change it; by default white and light colors are plains,
  blue sea, grey road, black and strong reds mountains, green plains or woods, transparent the
  sea, and the two biggest colors get different terrains. Each tile then takes one color:
  **Keep lines (logos, text)**, the default, lets a thin stroke win a tile it covers about a third
  of (pixels in parts narrower than 1.5 tiles count double), then repairs shapes the check finds
  lost; or **Most common color**, or **Average color (photos)**; or Dither (each tile's average
  to the nearest allowed terrain, with error diffusion). A topology check counts the enclosed
  shapes (letters, the holes in o, e, a) in the image and on the map and warns when some merge or
  vanish; the suggested size is the smallest that keeps them all (from the thinnest stroke up), a
  drawing is bumped to it, pixel art goes to one tile a pixel, and past the editor's 100 tiles it
  says to crop. Three candidates (Keep lines, Most common, Dither) side by side; click one. Trim
  empty margins, choose the terrains allowed, or Funny mode (every army's buildings, pipes, silos,
  bridges). Preview, then edit as usual. The image is read in the page, never uploaded.
- Hints (the Check pane; warnings, never blockers): an HQ per army, units and properties per
  army, units on terrain they can't stand on, bases cut off by land from every other army, ports
  with no sea, how symmetric the map is (tap a hint to see its tiles).
- Keys: B brush, F fill, R rectangle, I eyedropper (or Alt+click), E erase units, [ ] brush size,
  M symmetry, J join, Ctrl+Z / Ctrl+Shift+Z, + − 0 zoom, Space+drag pan. On a phone: drag to paint,
  two fingers to pinch and pan.
- **Play this map** puts the map in `sessionStorage` under `battle-lab-play-map` and opens
  `/campaign?map=editor`: `{format: "battle-lab-play", version: 1, map: <the JSON below>,
  turnFile: <an AWBW turn file of day 1>}`. The turn file is what libaw's engine starts a game
  from (wasm `start` / `start_with`): one player per army in AWBW's country order (players_id
  1, 2, ...), every building and unit (`tests/map-engine.test.mjs` starts one). The Campaign
  page doesn't read it yet; that's the hook.
- The code: `web/editor.js` (the page), and its pure modules with node tests
  (`tests/map-editor.test.mjs`): `web/map-core.js` (the map, joining, symmetry, resizing, the
  formats), `web/map-image.js`, `web/map-check.js`, `web/map-png.js`. Terrain ids and what each
  is come from libaw's tables (`data/terrain.json`, keyed by AWBW's ids; `web/assets/terrain-map.json`
  for which way each road, river and pipe runs), not typed out here.

## Formats

- **AWBW map text** (`.txt`): one line per row, top to bottom; each line the row's terrain ids,
  left to right, separated by commas (`28,28,42,1`). AWBW's map designer imports it (terrain only).
  Ids are AWBW's (`libaw/data/terrain.json`: 1 plain, 28 sea, 42 Orange Star HQ, ...). Reading is
  lenient: commas, semicolons, tabs or spaces; blank lines skipped; short rows padded with plains;
  unknown ids made plains; the Replay Player's joined seas and shoals (1000 and up) read as sea and shoal.
- **Units list**: `Orange Star Infantry at (3, 7)`, one a line, x then y counted from 0 at the top
  left, grouped by army under `# Orange Star: 2 units`. Importing one adds its units to the map.
- **JSON**: `{"format": "battle-lab-map", "version": 1, "name", "width", "height", "terrain":
  [[row of ids], ...], "units": [{"x", "y", "country": "os", "kind": "Infantry"}]}`; countries are
  AWBW's codes (`os`, `bm`, ...), kinds libaw's unit names (`data/units.json`).
