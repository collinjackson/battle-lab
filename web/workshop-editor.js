// The bot editor: a plain textarea that works at once, and CodeMirror (vendor/workshop/editor, MIT) in its place as soon
// as it's loaded, with the text, cursor and scrolling kept. If that never loads, the textarea stays (docs/workshop.md).
//   const ed = makeEditor(parent, { label, names, onChange, onRun, onPaste });   names: a promise of names.json
//   ed.value             the text. Setting it starts a new text: no problems, no marks, nothing to undo
//   ed.replace(code)     other code in its place, which can be undone
//   ed.problems(list)    [{line, column, length, text}] underlined; without a column, the whole line
//   ed.mark(lines, fresh) lines to point out, and lines that are new; typing keeps them
//   ed.show(n)           scrolls there
//   ed.goLine(n), ed.focus(), ed.line (where the cursor is)
// onChange is called for what the reader does, undo too, not for value and replace. onPaste(text) says true when it took the text itself.
import { makeNames } from './workshop-names.js';

const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const esc = (s) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]);
const TOKENS = /(\/\/.*|\/\*[\s\S]*?\*\/)|("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`[^`]*`)|\b(export|function|return|if|else|for|while|do|let|const|class|new|this|true|false|null|break|continue|switch|case|default|import|from|extends|static|get|set)\b|\b(0x[\da-f]+|\d[\d_]*(?:\.\d+)?)\b/gi;
const paint = (code) => { let out = '', at = 0; for (const m of code.matchAll(TOKENS)) { const c = m[1] ? 'c' : m[2] ? 's' : m[3] ? 'k' : 'n'; out += esc(code.slice(at, m.index)) + m[0].split('\n').map((l) => `<span class="${c}">${esc(l)}</span>`).join('\n'); at = m.index + m[0].length; }
  return `${out}${esc(code.slice(at))}`.split('\n').map((l) => `<div>${l || '<br>'}</div>`).join(''); };   // a line may take a few rows: its number is as tall

export function makeEditor(parent, { label, names, onChange = () => {}, onRun = () => {}, onPaste = () => false }) {
  parent.classList.add('ed');
  const touch = matchMedia('(pointer: coarse)').matches;
  let now = plain(), big = false, first = '', bad = [], marked = [], added = [];   // first: the text before the reader changed it

  function plain() {
    const lines = el('div', { className: 'ed-n', ariaHidden: 'true' }), colors = el('pre', { ariaHidden: 'true' });
    const ta = el('textarea', { spellcheck: false, autocapitalize: 'off', autocomplete: 'off', wrap: 'soft', ariaLabel: label });
    ta.setAttribute('autocorrect', 'off');
    parent.replaceChildren(lines, el('div', { className: 'ed-t' }, colors, ta));
    let n = 0, escaped = false, hold = false;
    const scrolled = () => { colors.scrollTop = lines.scrollTop = ta.scrollTop; };
    /** The colors wrap where the textarea does, and each number is as tall as its line. */
    function fit() {
      colors.style.width = `${ta.clientWidth}px`;
      const tall = Array.from(colors.children, (d) => d.offsetHeight);
      [...lines.children].forEach((s, i) => { s.style.height = `${tall[i]}px`; });
      scrolled();
    }
    function draw() {
      colors.innerHTML = paint(ta.value);
      const count = ta.value.split('\n').length;
      if (count !== n) { n = count; lines.replaceChildren(...Array.from({ length: n }, (_, i) => el('span', { textContent: i + 1 }))); }
      [...lines.children].forEach((s, i) => { s.classList.toggle('bad', bad.some((p) => p.line === i + 1)); s.classList.toggle('mark', marked.includes(i + 1)); s.classList.toggle('new', added.includes(i + 1)); });
      fit();
    }
    /** Typed text goes in through the browser, so that undo still works. */
    const type = (text) => { if (!document.execCommand('insertText', false, text)) { ta.setRangeText(text, ta.selectionStart, ta.selectionEnd, 'end'); ta.dispatchEvent(new Event('input')); } };
    ta.addEventListener('input', () => { bad = []; draw(); onChange(); });
    ta.addEventListener('scroll', scrolled); new ResizeObserver(() => { if (ta.isConnected) fit(); }).observe(ta);
    ta.addEventListener('paste', (e) => { if (onPaste(e.clipboardData?.getData('text/plain') ?? '')) e.preventDefault(); });
    ta.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); onRun(); }
      else if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
        const before = ta.value.slice(0, ta.selectionStart), pad = /(?:^|\n)([ \t]*)[^\n]*$/.exec(before)[1];
        e.preventDefault(); type(`\n${pad}${/[{(]\s*$/.test(before) ? '  ' : ''}`);
      } else if (e.key === 'Tab' && !e.shiftKey && !e.altKey && !escaped) { e.preventDefault(); type('  '); }
      escaped = e.key === 'Escape';   // Escape, then Tab, leaves the editor by keyboard
    });
    // Not while a letter is being composed or text is being selected; and on a phone not while its keyboard is up.
    const wait = (on, off) => { ta.addEventListener(on, () => { hold = true; }); ta.ownerDocument.addEventListener(off, () => { if (hold) { hold = false; setTimeout(grow); } }); };
    wait('compositionstart', 'compositionend'); wait('pointerdown', 'pointerup'); ta.ownerDocument.addEventListener('pointercancel', () => { hold = false; });
    ta.addEventListener('blur', () => setTimeout(grow));
    return {
      get text() { return ta.value; }, set(code) { ta.value = code; ta.scrollTop = 0; draw(); }, replace(code) { ta.value = code; ta.scrollTop = 0; draw(); }, draw, focus: () => ta.focus(),
      get busy() { return hold || (touch && document.activeElement === ta); },
      get state() { return { from: ta.selectionStart, to: ta.selectionEnd, back: ta.selectionDirection === 'backward', top: ta.scrollTop, focused: document.activeElement === ta }; },
      get line() { return ta.value.slice(0, ta.selectionStart).split('\n').length; },
      show(n) { ta.scrollTop = Math.max(0, (colors.children[n - 1]?.offsetTop ?? 0) - 4 * parseFloat(getComputedStyle(ta).lineHeight)); },
      goLine(n) {
        const all = ta.value.split('\n'), at = all.slice(0, n - 1).join('\n').length + (n > 1 ? 1 : 0);
        ta.focus(); ta.setSelectionRange(at, at + (all[n - 1]?.length ?? 0));
        ta.scrollTop = Math.max(0, (colors.children[n - 1]?.offsetTop ?? 0) - 5 * parseFloat(getComputedStyle(ta).lineHeight));
      },
    };
  }

  let load = null;   // CodeMirror and the names, once both are here
  function grow() {
    if (!load || big || now.busy) return;
    const text = now.text, was = now.state;
    big = true;
    now = full(parent, load.cm, load.names, { label, touch, onChange, onRun, onPaste, first, text, was, bad: () => bad, marked: () => marked, added: () => added });
    now.draw();
  }
  Promise.all([import('/workshop/editor/codemirror.js'), names]).then(([cm, data]) => { load = { cm, names: makeNames(data) }; grow(); }).catch(() => {});   // the textarea stays

  return {
    get value() { return now.text; },
    set value(code) { first = code; bad = []; marked = added = []; now.set(code); },
    replace(code) { bad = []; marked = added = []; now.replace(code); },
    problems(list) { bad = list.filter((p) => p.line); now.draw(); },
    mark(lines, fresh = []) { marked = lines; added = fresh; now.draw(); },
    show(n) { now.show(n); }, goLine(n) { now.goLine(n); }, focus() { now.focus(); },
    get line() { return now.line; }, get full() { return big; },
  };
}

/** CodeMirror, in the textarea's place. */
function full(parent, cm, N, { label, touch, onChange, onRun, onPaste, first, text, was, bad, marked, added }) {
  const { EditorState, EditorView, ViewPlugin, StateField, StateEffect, RangeSet, Decoration, GutterMarker, keymap, tags } = cm;
  const redraw = StateEffect.define(), badLine = new (class extends GutterMarker { elementClass = 'bad'; })(), markLine = new (class extends GutterMarker { elementClass = 'mark'; })(), newLine = new (class extends GutterMarker { elementClass = 'new'; })();
  const lineOf = (doc, n) => doc.line(Math.min(Math.max(1, n), doc.lines));
  // Which line numbers stand out, and which lines; both move along with the text.
  const numbers = StateField.define({ create: () => RangeSet.empty, provide: (f) => cm.gutterLineClass.from(f),
    update: (v, tr) => (tr.effects.some((e) => e.is(redraw)) ? RangeSet.of([...bad().map((p) => badLine.range(lineOf(tr.state.doc, p.line).from)), ...marked().map((n) => markLine.range(lineOf(tr.state.doc, n).from)), ...added().map((n) => newLine.range(lineOf(tr.state.doc, n).from))], true) : v.map(tr.changes)) });
  const marks = StateField.define({ create: () => Decoration.none, provide: (f) => EditorView.decorations.from(f),
    update: (v, tr) => (tr.effects.some((e) => e.is(redraw)) ? Decoration.set([...marked().map((n) => [n, 'ed-mark']), ...added().map((n) => [n, 'ed-new'])].map(([n, c]) => Decoration.line({ class: c }).range(lineOf(tr.state.doc, n).from)), true) : v.map(tr.changes)) });

  // A long line goes on below, as far in as it starts (--pad, in workshop.html).
  const pads = (view) => { const out = []; for (const { from, to } of view.visibleRanges) for (let at = from; at <= to;) {
    const l = view.state.doc.lineAt(at), pad = Math.min(16, /^\s*/.exec(l.text)[0].replace(/\t/g, '  ').length);
    if (pad) out.push(Decoration.line({ attributes: { style: `--pad: ${pad}ch` } }).range(l.from)); at = l.to + 1;
  } return Decoration.set(out); };
  const hang = ViewPlugin.fromClass(class { constructor(v) { this.set = pads(v); } update(u) { if (u.docChanged || u.viewportChanged) this.set = pads(u.view); } }, { decorations: (p) => p.set });

  const apply = (o) => (view, _, from, to) => {
    const call = o.args != null && view.state.sliceDoc(to, to + 1) !== '(', insert = call && !o.args ? `${o.label}()` : o.label;
    view.dispatch({ changes: { from, to, insert }, selection: { anchor: from + insert.length }, userEvent: 'input.complete', annotations: cm.pickedCompletion.of(o) });
    if (!call || !o.args) return;
    const open = cm.insertBracket(view.state, '('); if (open) view.dispatch(open);
    if (o.label === 'count') cm.startCompletion(view);   // it takes one of the units
  };
  const source = (c) => {
    const r = N.complete(c.state.doc.toString(), c.pos, c.explicit), word = r && c.state.sliceDoc(r.from, c.pos), whole = (w) => r.options.some((o) => o.label === w);
    if (!r || (!c.explicit && whole(word))) return null;   // a name that's finished: Enter is a new line again
    return { from: r.from, options: r.options.map((o) => ({ ...o, info: o.info ?? undefined, apply: apply(o) })), validFor: (w) => /^[\w$]*$/.test(w) && !whole(w) };
  };
  const hover = cm.hoverTooltip((view, pos) => {
    const x = N.explain(view.state.doc.toString(), pos);
    return x && { pos: x.from, end: x.to, above: true, create: () => ({ dom: el('div', { className: 'ed-help' }, el('code', { textContent: x.sign }), ...(x.help ? [el('p', { textContent: x.help })] : [])) }) };
  });
  const indent = (view) => cm.acceptCompletion(view) || (view.state.selection.main.empty ? (view.dispatch(view.state.replaceSelection('  '), { scrollIntoView: true, userEvent: 'input' }), true) : cm.indentMore(view));

  let quiet = false;
  const extensions = [
    cm.Prec.highest(keymap.of([{ key: 'Mod-Enter', run: () => { onRun(); return true; } }, { key: 'Tab', run: indent, shift: cm.indentLess }])),
    cm.lineNumbers(), cm.history(), cm.indentUnit.of('  '), EditorState.tabSize.of(2), cm.indentOnInput(), cm.bracketMatching(), cm.closeBrackets(), cm.search({ top: true }),
    ...(touch ? [] : [cm.drawSelection()]),   // a phone's own cursor and handles stay
    new cm.LanguageSupport(cm.typescriptLanguage),
    cm.syntaxHighlighting(cm.tagHighlighter([{ tag: tags.comment, class: 'c' }, { tag: [tags.keyword, tags.bool, tags.null, tags.self], class: 'k' }, { tag: tags.number, class: 'n' }, { tag: [tags.string, tags.special(tags.string)], class: 's' }])),
    cm.autocompletion({ override: [source], icons: false, maxRenderedOptions: 60, ...(innerWidth < 700 ? { positionInfo: () => ({ style: 'position: static', class: 'ed-below' }) } : {}) }),
    EditorView.lineWrapping, hang, hover, numbers, marks, keymap.of([...cm.closeBracketsKeymap, ...cm.defaultKeymap, ...cm.searchKeymap, ...cm.historyKeymap, ...cm.completionKeymap]),
    EditorView.domEventHandlers({ paste: (e) => onPaste(e.clipboardData?.getData('text/plain') ?? '') }),
    EditorView.contentAttributes.of({ 'aria-label': label }),
    EditorView.updateListener.of((u) => { if (u.docChanged && !quiet) onChange(); }),
  ];
  const state = (doc) => EditorState.create({ doc, extensions }), view = new EditorView({ state: state(first) });
  const silently = (f) => { quiet = true; try { f(); } finally { quiet = false; } };
  const swap = (insert, more) => silently(() => view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert }, ...more }));
  if (text !== first) swap(text);   // so that undo goes back to what was there
  parent.replaceChildren(view.dom);
  view.dispatch({ selection: was.back ? { anchor: was.to, head: was.from } : { anchor: was.from, head: was.to } });
  if (was.focused) view.focus();
  view.scrollDOM.scrollTop = was.top;

  return {
    get text() { return view.state.doc.toString(); }, busy: false,
    set(code) { view.setState(state(code)); view.scrollDOM.scrollTop = 0; },
    replace(code) { if (code !== view.state.doc.toString()) swap(code, { selection: { anchor: 0 }, annotations: cm.isolateHistory.of('full') }); view.scrollDOM.scrollTop = 0; this.draw(); },
    draw() {
      const doc = view.state.doc, found = bad().filter((p) => p.line <= doc.lines).map((p) => {
        const l = doc.line(p.line), pad = /^\s*/.exec(l.text)[0].length, from = Math.min(l.from + (p.column ? p.column - 1 : pad), l.to), to = p.column ? Math.min(from + Math.max(1, p.length), l.to) : l.to;
        return { from: from === to ? Math.max(l.from, from - 1) : from, to, severity: 'error', message: p.text };
      });
      view.dispatch({ effects: redraw.of(null) }); view.dispatch(cm.setDiagnostics(view.state, found));
    },
    focus() { view.focus(); },
    get line() { return view.state.doc.lineAt(view.state.selection.main.from).number; },
    show(n) { view.dispatch({ effects: EditorView.scrollIntoView(lineOf(view.state.doc, n).from, { y: 'start', yMargin: 80 }) }); },
    goLine(n) { const l = lineOf(view.state.doc, n); view.dispatch({ selection: { anchor: l.from, head: l.to }, effects: EditorView.scrollIntoView(l.from, { y: 'center' }) }); view.focus(); },
  };
}

/** What score() can use, as short rows of names; picking one says what it is. */
export function listNames(parent, data) {
  const rows = [], grouped = (list) => { const m = new Map(); for (const x of list) { const g = m.get(x.group) ?? []; g.push(x); m.set(x.group, g); } return [...m]; };
  const C = data.classes, head = (text, code) => rows.push(el('h4', {}, text, ...(code ? [' ', el('code', { textContent: code })] : [])));
  let open = null;
  const row = (name, every) => {
    const list = every.filter((x) => !x.old); if (!list.length) return;
    const help = el('p', { className: 'names-help', hidden: true }), box = el('div', { className: 'names-row' }, ...(name ? [el('span', { textContent: name })] : []));
    box.append(el('div', {}, ...list.map((x) => {
      const b = el('button', { type: 'button', textContent: x.args != null ? `${x.name}(${x.args.includes('=>') ? '…' : x.args})` : x.name, ariaExpanded: 'false', onclick: () => {
        const was = open; open?.close(); if (was?.b === b) return;
        help.replaceChildren(el('code', { textContent: x.type ? `${b.textContent}: ${x.type}` : b.textContent }), ` ${x.help}`); help.hidden = false; b.ariaExpanded = 'true';
        open = { b, close() { help.hidden = true; b.ariaExpanded = 'false'; open = null; } };
      } });
      return b;
    })));
    help.setAttribute('role', 'status'); rows.push(box, help);
  };
  head('The action', 'a.'); for (const [g, list] of grouped(C.Action.members)) row(g, list);
  head('A unit', 'a.unit. a.target.'); row('', C.Unit.members);
  head('Functions'); for (const [g, list] of grouped(data.functions)) row(g, list); row('Numbers', data.builtins);
  head('A building', 'buildings()[0].'); row('', C.Building.members);
  head('A list', 'units().'); row('', data.list);
  head('Types of unit'); row('', data.units.map(({ type, ...u }) => u));
  parent.replaceChildren(...rows);
}
