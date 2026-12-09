const { app, BrowserWindow, dialog, ipcMain } = require('electron');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');
const crypto = require('node:crypto');
const { autoUpdater } = require('electron-updater');
const { createUpdater } = require('./updater');

let mainWindow = null;
let engineProc = null;
let engineState = 'starting';
let updater = null;
let bridgePort = null;
let bridgeToken = null;
let bridgeReady = false;
let stopping = false;

function resolveEngine() {
  if (app.isPackaged) {
    const executable = path.join(process.resourcesPath, 'engine', 'ultron-engine', 'ultron-engine.exe');
    return fs.existsSync(executable) ? { command: executable, args: [], cwd: path.dirname(executable) } : null;
  }
  const repoRoot = path.resolve(__dirname, '..', '..');
  const venvPy = path.join(repoRoot, '.venv', 'Scripts', 'python.exe');
  return {
    command: fs.existsSync(venvPy) ? venvPy : 'python',
    args: [path.join(repoRoot, 'main.py')],
    cwd: repoRoot,
  };
}

function publishEngine(state, detail = '') {
  engineState = state;
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('engine:status', { state, detail, bridgeReady });
  }
}

function allocateLoopbackPort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once('error', reject);
    server.listen({ host: '127.0.0.1', port: 0, exclusive: true }, () => {
      const address = server.address();
      const port = address && typeof address === 'object' ? address.port : 0;
      server.close((error) => error ? reject(error) : resolve(port));
    });
  });
}

function safeChildEnvironment(port, token) {
  const allowed = ['PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE',
    'APPDATA', 'LOCALAPPDATA', 'PROGRAMDATA', 'HOMEDRIVE', 'HOMEPATH'];
  const env = {};
  for (const key of allowed) if (process.env[key]) env[key] = process.env[key];
  Object.assign(env, {
    ULTRON_BRIDGE_PORT: String(port),
    ULTRON_BRIDGE_TOKEN: token,
    ULTRON_MAX_SPEND: '0',
    ASSISTANT_PROVIDER: 'cloud',
    ULTRON_ALLOW_PROVIDER_FAILOVER: 'false',
    ULTRON_REMOTE_ENABLED: 'false',
  });
  return env;
}

async function bridgeFetch(pathname, method = 'GET') {
  if (!bridgePort || !bridgeToken) throw new Error('Bridge is not initialized');
  const response = await fetch(`http://127.0.0.1:${bridgePort}${pathname}`, {
    method,
    headers: { Authorization: `Bearer ${bridgeToken}`, Accept: 'application/json' },
    signal: AbortSignal.timeout(2500),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || `Bridge HTTP ${response.status}`);
  return payload;
}

async function waitForBridge(child) {
  const deadline = Date.now() + 25000;
  while (Date.now() < deadline && engineProc === child && !stopping) {
    try {
      await bridgeFetch('/v1/health');
      const status = await bridgeFetch('/v1/status');
      bridgeReady = true;
      publishEngine('running');
      return status.status || {};
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
  }
  if (engineProc === child && !stopping) publishEngine('bridge-unavailable', 'Python started but the authenticated loopback bridge did not become ready.');
  return null;
}

async function startEngine() {
  if (engineProc) return;
  const resolved = resolveEngine();
  if (!resolved || (!app.isPackaged && !fs.existsSync(resolved.args[0]))) {
    publishEngine('missing-engine', 'The ULTRON engine is not installed. Reinstall the application.');
    return;
  }
  stopping = false;
  bridgeReady = false;
  bridgePort = await allocateLoopbackPort();
  bridgeToken = crypto.randomBytes(32).toString('hex');
  publishEngine('starting', 'Starting the engine and authenticated loopback bridge.');
  try {
    const child = spawn(resolved.command, [...resolved.args, '--show-hud', '--no-greeting'], {
      cwd: resolved.cwd,
      stdio: 'ignore',
      windowsHide: true,
      shell: false,
      env: safeChildEnvironment(bridgePort, bridgeToken),
    });
    engineProc = child;
    child.once('spawn', () => {
      if (engineProc === child) void waitForBridge(child);
    });
    child.once('error', (error) => {
      if (engineProc !== child) return;
      engineProc = null;
      bridgeReady = false;
      bridgeToken = null;
      bridgePort = null;
      publishEngine('error', String(error.message || error).slice(0, 180));
    });
    child.once('exit', (code) => {
      // Ignore late events from a process already replaced by a restart.
      if (engineProc !== child) return;
      engineProc = null;
      bridgeReady = false;
      bridgeToken = null;
      bridgePort = null;
      publishEngine(code === 0 ? 'stopped' : 'error', 'Engine exited with code ' + code);
    });
  } catch (error) {
    engineProc = null;
    bridgeReady = false;
    bridgeToken = null;
    bridgePort = null;
    publishEngine('error', String(error.message || error).slice(0, 180));
  }
}

function stopEngine() {
  stopping = true;
  bridgeReady = false;
  bridgeToken = null;
  bridgePort = null;
  if (engineProc) {
    try { engineProc.kill(); } catch {}
    engineProc = null;
  }
}

function isTrustedRenderer(event) {
  return Boolean(mainWindow && !mainWindow.isDestroyed() && event.sender === mainWindow.webContents);
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 520, height: 360, resizable: false,
    title: 'ULTRON Desktop', backgroundColor: '#040914',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true, nodeIntegration: false, sandbox: true,
      webSecurity: true,
    },
  });
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.webContents.on('will-navigate', (event, target) => {
    if (!target.startsWith('file://')) event.preventDefault();
  });
  mainWindow.loadFile(path.join(__dirname, 'index.html'));
}

app.whenReady().then(async () => {
  createWindow();
  await startEngine();
  updater = createUpdater({ app, autoUpdater, dialog, getWindow: () => mainWindow });
  void updater.initialize();

  ipcMain.handle('ultron:status', (event) => {
    if (!isTrustedRenderer(event)) throw new Error('Untrusted IPC sender');
    return { engine: engineState, bridgeReady, updater: updater ? updater.getStatus() : null };
  });
  ipcMain.handle('ultron:restart', async (event) => {
    if (!isTrustedRenderer(event)) throw new Error('Untrusted IPC sender');
    stopEngine();
    await startEngine();
    return { ok: true };
  });
  ipcMain.handle('ultron:bridge-request', async (event, request) => {
    if (!isTrustedRenderer(event)) throw new Error('Untrusted IPC sender');
    if (!bridgeReady || !request || typeof request !== 'object') throw new Error('Bridge unavailable');
    const routes = {
      'GET /v1/status': true,
      'POST /v1/stop': true,
    };
    const method = String(request.method || '').toUpperCase();
    const pathname = String(request.path || '');
    if (!routes[`${method} ${pathname}`]) throw new Error('Bridge route denied');
    if (request.body !== undefined && request.body !== null) throw new Error('Request body is not supported');
    return bridgeFetch(pathname, method);
  });
  ipcMain.handle('updates:check', (event) => {
    if (!isTrustedRenderer(event)) throw new Error('Untrusted IPC sender');
    return updater ? updater.checkNow() : null;
  });
});

app.on('before-quit', () => {
  if (updater) updater.dispose();
  if (bridgeReady) void bridgeFetch('/v1/stop', 'POST').catch(() => {});
  stopEngine();
});
app.on('window-all-closed', () => app.quit());
