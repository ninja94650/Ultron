const test = require('node:test');
const assert = require('node:assert/strict');
const os = require('node:os');
const path = require('node:path');
const fs = require('node:fs/promises');
const { EventEmitter } = require('node:events');
const { createUpdater } = require('../src/updater');

test('createUpdater reports development mode when unpackaged', async () => {
  const tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'ultron-upd-'));
  const autoUpdater = new EventEmitter();
  autoUpdater.checkForUpdates = async () => {};
  const updater = createUpdater({
    app: { isPackaged: false, getVersion: () => '0.1.0', getPath: () => tmp },
    autoUpdater,
    dialog: { showMessageBox: async () => ({ response: 1 }) },
  });
  const status = await updater.initialize();
  assert.equal(status.state, 'development');
  assert.equal(status.currentVersion, '0.1.0');
  updater.dispose();
});
