// The shell that keeps the music playing (web/nav.js): a page opened in it, its history, and its links.
import test from 'node:test';
import assert from 'node:assert/strict';
import { site, skip } from './playtest-browser.mjs';

const page = (body, script = '') => `<!doctype html><title>t</title><header></header><main>${body}</main><script src="/nav.js"></script><script>${script}</script>`;
const PAGES = {
  '/league': page('<a id="go" href="/replay?game=1">watch</a>', 'window.__sound = { enabled: true, track: { paused: false } };'),
  // as a replay's board does: its place goes into the address once it is up
  '/replay': page('<a id="on" href="/stats">on</a>', "addEventListener('load', () => setTimeout(() => history.replaceState(null, '', '/replay?game=1&turn=1'), 50));"),
  '/stats': page('stats'),
};

test('in the shell a page writes its own address without being loaded again, and its links still open there', { skip }, () => site(async (b, at) => {
  const p = await b.newPage(), loads = [];
  await p.route('**/*', (r) => {
    const { pathname, search } = new URL(r.request().url());
    if (!PAGES[pathname]) return pathname === '/nav.js' ? r.continue() : r.fulfill({ status: 404, body: '' });
    loads.push(pathname + search);
    return r.fulfill({ contentType: 'text/html', body: PAGES[pathname] });
  });
  await p.goto(`${at}/league`);
  await p.click('#go');
  await p.waitForURL('**/replay?game=1&turn=1');
  await p.waitForTimeout(600);
  assert.deepEqual(loads, ['/league', '/replay?game=1']);
  await p.frameLocator('iframe.lab-page').locator('#on').click();
  await p.waitForURL('**/stats');
  assert.deepEqual(loads, ['/league', '/replay?game=1', '/stats']);
  await p.goBack();
  await p.waitForURL('**/replay?game=1&turn=1');
}));
