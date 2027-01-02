// "Copy for AI" and what comes back (docs/workshop.md): the prompt to take to any AI, the whole file found in what's pasted, and the box
// that compares it with the code before. It calls no AI. Where new code comes from is no concern of the box or of workshop-compare.js.
import { changed } from './workshop-compare.js';

const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };

/** guide: the fixed part (workshop/ai/prompt.mjs). report: workshop-report.js's text. */
export const promptFor = ({ guide, code, report, opponent, map }) => `${guide.trim()}

# My bot.ts
\`\`\`ts
${code.trim()}
\`\`\`

# Its last games
${report}

# What I want
Make one small change so that it wins more games against ${opponent} on ${map}, and tell me in a sentence what it does. Look at how it loses, but read “Changing a bot so that it wins more” first. Answer with the whole changed bot.ts in one code block.
`;

const SCORE = /export\s+function\s+score\s*\(/;
/** The whole bot in an AI's answer (its code block, or the text itself), or null when there isn't one. */
export function botIn(text) {
  const t = text.replace(/\r\n?/g, '\n'), blocks = [...t.matchAll(/^```[^\n]*\n([\s\S]*?)^```/gm)].map((m) => m[1]).filter((b) => SCORE.test(b));
  const code = blocks.at(-1) ?? (SCORE.test(t) && !/^```/m.test(t) ? t : null);
  return code && `${code.trim()}\n`;
}

/** The next prompt after a change that did worse. guide: the fixed part, again, because the AI may not have it any more. */
export const retryFor = ({ guide, was, now, r, report, opponent, map }) => `${guide.trim()}

# My bot.ts
\`\`\`ts
${was.trim()}
\`\`\`

# The change that made it worse
It won ${r.new.won} of ${r.new.games.length} games against ${opponent} on ${map} with the code below, and ${r.old.won} with the code above.
\`\`\`ts
${now.trim()}
\`\`\`

# The games with that change
${report}

# What I want
Say in one sentence which part of the change lost those games. Then start again from my bot.ts, not from the change, and make a smaller change that wins more. Answer with the whole changed bot.ts.
`;

/** r: compareBots' answer, or null while the games are played. text: shown instead of numbers. */
export function showCompare(at, r, { where = '', text = '', onKeep, onBack, onRetry }) {
  let worse = false;
  const say = el('p', { className: 'say' }), more = el('p', { className: 'muted' });
  if (text) say.textContent = text;
  else if (!r) say.textContent = 'Old and new code are playing the same games.';
  else {
    const { up, down } = changed(r), n = r.new.games.length;
    say.textContent = `Won ${r.new.won} of ${n}, and ${r.old.won} before`; worse = down > up; say.className += up > down ? ' win' : down > up ? ' loss' : '';
    more.textContent = `${where} ${up} of the games went better, ${down} worse, and ${n - up - down} the same.`;
  }
  const main = (yes) => `btn${yes ? ' go' : ''}`, end = (f) => () => { at.replaceChildren(); at.hidden = true; f(); };
  at.hidden = false;
  at.replaceChildren(say, ...(more.textContent ? [more] : []), el('div', { className: 'bar' },
    ...(worse ? [el('button', { type: 'button', className: main(true), id: 'back', textContent: 'Go back', onclick: end(onBack) })] : []),
    ...(worse && onRetry ? [el('button', { type: 'button', className: 'btn', id: 'retry', textContent: 'Copy the result for AI', onclick: onRetry })] : []),
    ...(onKeep ? [el('button', { type: 'button', className: main(!worse), id: 'keep', textContent: worse ? 'Keep it anyway' : 'Keep', onclick: end(onKeep) })] : []),
    ...(worse ? [] : [el('button', { type: 'button', className: 'btn', id: 'back', textContent: 'Go back', onclick: end(onBack) })])));
}
