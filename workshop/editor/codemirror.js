// What web/workshop-editor.js uses of CodeMirror. tools/vendor_workshop.sh bundles it into vendor/workshop/editor/codemirror.js.
export { EditorState, StateField, StateEffect, Prec, RangeSet } from '@codemirror/state';
export { EditorView, ViewPlugin, Decoration, GutterMarker, keymap, lineNumbers, gutterLineClass, drawSelection, hoverTooltip } from '@codemirror/view';
export { history, isolateHistory, historyKeymap, defaultKeymap, indentLess, indentMore } from '@codemirror/commands';
export { search, searchKeymap } from '@codemirror/search';
export { autocompletion, completionKeymap, acceptCompletion, startCompletion, insertBracket, pickedCompletion, closeBrackets, closeBracketsKeymap } from '@codemirror/autocomplete';
export { setDiagnostics } from '@codemirror/lint';
export { typescriptLanguage } from '@codemirror/lang-javascript';
export { LanguageSupport, indentUnit, indentOnInput, bracketMatching, syntaxHighlighting } from '@codemirror/language';
export { tagHighlighter, tags } from '@lezer/highlight';
