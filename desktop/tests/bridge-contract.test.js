const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..', '..');
const main = fs.readFileSync(path.join(root, 'desktop/src/main.js'), 'utf8');
const preload = fs.readFileSync(path.join(root, 'desktop/src/preload.js'), 'utf8');
const renderer = fs.readFileSync(path.join(root, 'desktop/src/renderer.js'), 'utf8');
const html = fs.readFileSync(path.join(root, 'desktop/src/index.html'), 'utf8');

test('Electron bridge binds only to loopback and keeps bearer token in main process', () => {
  assert.match(main, /127\.0\.0\.1/);
  assert.match(main, /randomBytes\(32\)/);
  assert.match(main, /Authorization: `Bearer \$\{bridgeToken\}`/);
  assert.doesNotMatch(preload, /bridgeToken|Authorization/);
  assert.doesNotMatch(renderer, /bridgeToken|Authorization/);
});

test('preload and main enforce the same narrow route allowlist', () => {
  assert.match(preload, /GET \/v1\/status/);
  assert.match(preload, /POST \/v1\/stop/);
  assert.match(main, /GET \/v1\/status/);
  assert.match(main, /POST \/v1\/stop/);
  assert.match(main, /Bridge route denied/);
});

test('renderer has no direct network capability and CSP disables connect-src', () => {
  assert.match(html, /connect-src 'none'/);
  assert.doesNotMatch(renderer, /\bfetch\s*\(/);
  assert.doesNotMatch(renderer, /XMLHttpRequest/);
});

test('STOP UI calls only the approved stop route', () => {
  assert.match(renderer, /path: '\/v1\/stop'/);
});

test('Developer Studio lists embedded UI languages and labels Python dependencies accurately', () => {
  assert.match(html, /HTML<\\/b> 12 screens/);
  assert.match(html, /CSS<\\/b> embedded/);
  assert.match(html, /JS<\\/b> embedded/);
  assert.match(html, /PY<\\/b> dependencies only/);
  assert.match(html, /MD<\\/b> README/);
});

test('Editor line numbers are rendered as text rather than parsed HTML', () => {
  assert.match(renderer, /\\$\\('#line-numbers'\\)\\.textContent/);
  assert.doesNotMatch(renderer, /\\$\\('#line-numbers'\\)\\.innerHTML/);
});
