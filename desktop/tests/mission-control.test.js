const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const read = (relative) => fs.readFileSync(path.join(__dirname, '..', relative), 'utf8');

test('Mission Control UI exposes Guardian modes, approvals and STOP', () => {
  const html = read('src/index.html');
  const renderer = read('src/renderer.js');
  assert.match(html, /id="mode-select"/);
  assert.match(html, /id="global-stop"/);
  assert.match(html, /id="approval-list"/);
  assert.match(html, /id="agent-flow"/);
  assert.match(html, /id="provider-name"/);
  assert.match(html, /id="activity-audit-list"/);
  assert.match(renderer, /state\.inference/);
  assert.match(renderer, /\/api\/audit/);
  assert.match(renderer, /\/api\/approvals\//);
  assert.match(renderer, /\/api\/stop/);
  assert.match(renderer, /event\.key === 'Escape'/);
});

test('Mission Control renderer only receives its API credentials through preload', () => {
  const main = read('src/main.js');
  const preload = read('src/preload.js');
  assert.match(main, /127\.0\.0\.1/);
  assert.match(main, /randomBytes\(32\)/);
  assert.match(main, /contextIsolation: true/);
  assert.match(main, /nodeIntegration: false/);
  assert.match(preload, /getMissionControlConfig: \(\) => ipcRenderer\.invoke\('mission:api-config'\)/);
  assert.doesNotMatch(read('src/renderer.js'), /ULTRON_MISSION_TOKEN/);
});

test('Electron tray exposes Global STOP and closing the window keeps the app resident', () => {
  const main = read('src/main.js');
  assert.match(main, /GLOBAL STOP — cancel active work/);
  assert.match(main, /mainWindow\.hide\(\)/);
  assert.match(main, /if \(!isQuitting && tray\)/);
});

test('renderer CSP permits only the local Mission Control HTTP and WebSocket endpoints', () => {
  const html = read('src/index.html');
  assert.match(html, /connect-src 'self' http:\/\/127\.0\.0\.1:\* ws:\/\/127\.0\.0\.1:\*/);
  assert.doesNotMatch(html, /connect-src[^;]*https:\/\//);
});
