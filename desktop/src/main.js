const { app, BrowserWindow, dialog, ipcMain, Menu, Tray } = require('electron');
const { spawn } = require('node:child_process');
const crypto = require('node:crypto');
const net = require('node:net');
const fs = require('node:fs');
const path = require('node:path');
const { autoUpdater } = require('electron-updater');
const { createUpdater } = require('./updater');

const API_HOST = '127.0.0.1';
let API_PORT = 0;
const API_TOKEN = crypto.randomBytes(32).toString('hex');

let mainWindow = null;
let engineProc = null;
let engineState = 'starting';
let updater = null;
let tray = null;
let isQuitting = false;

function reserveLoopbackPort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once('error', reject);
    server.listen(0, API_HOST, () => {
      const address = server.address();
      if (!address || typeof address === 'string') {
        server.close();
        reject(new Error('Could not reserve a loopback API port.'));
        return;
      }
      const port = address.port;
      server.close((error) => error ? reject(error) : resolve(port));
    });
  });
}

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
    mainWindow.webContents.send('engine:status', { state, detail });
  }
}

function startEngine() {
  if (engineProc) return;
  const resolved = resolveEngine();
  if (!resolved || (!app.isPackaged && !fs.existsSync(resolved.args[0]))) {
    publishEngine('missing-engine', 'The ULTRON engine is not installed. Reinstall the application.');
    return;
  }
  publishEngine('starting');
  try {
    engineProc = spawn(resolved.command, [
      ...resolved.args,
      '--mission-control-api',
      '--api-host', API_HOST,
      '--api-port', String(API_PORT),
    ], {
      cwd: resolved.cwd,
      stdio: 'ignore',
      windowsHide: true,
      env: {
        ...process.env,
        ULTRON_MISSION_TOKEN: API_TOKEN,
        ULTRON_MAX_SPEND: '0',
        ASSISTANT_PROVIDER: 'cloud',
        ULTRON_ALLOW_PROVIDER_FAILOVER: 'false',
        ULTRON_REMOTE_ENABLED: 'false',
        VOICE_ENABLED: 'false',
        TTS_ENABLED: 'false',
      },
    });
    engineProc.once('spawn', () => publishEngine('running'));
    engineProc.once('error', (error) => {
      engineProc = null;
      publishEngine('error', String(error.message || error).slice(0, 180));
    });
    engineProc.once('exit', (code) => {
      engineProc = null;
      publishEngine(code === 0 ? 'stopped' : 'error', 'Mission Control engine exited with code ' + code);
    });
  } catch (error) {
    engineProc = null;
    publishEngine('error', String(error.message || error).slice(0, 180));
  }
}

function stopEngine() {
  if (engineProc) {
    try { engineProc.kill(); } catch {}
    engineProc = null;
  }
}


async function sendGlobalStop() {
  try {
    const response = await fetch(`http://${API_HOST}:${API_PORT}/api/stop`, {
      method: 'POST',
      headers: { 'X-ULTRON-Token': API_TOKEN },
      signal: AbortSignal.timeout(1500),
    });
    return response.ok;
  } catch {
    return false;
  }
}

async function createTray() {
  try {
    const icon = await app.getFileIcon(process.execPath, { size: 'small' });
    tray = new Tray(icon);
    tray.setToolTip('ULTRON — Mission Control');
    tray.setContextMenu(Menu.buildFromTemplate([
      { label: 'Show Mission Control', click: () => {
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.show();
          mainWindow.focus();
        }
      }},
      { type: 'separator' },
      { label: 'GLOBAL STOP — cancel active work', click: async () => {
        const stopped = await sendGlobalStop();
        if (!stopped) {
          await dialog.showMessageBox({ type: 'warning', message: 'ULTRON could not reach Mission Control. No STOP acknowledgement was received.' });
        }
      }},
      { type: 'separator' },
      { label: 'Quit ULTRON', click: () => { isQuitting = true; app.quit(); }},
    ]));
    tray.on('double-click', () => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.show();
        mainWindow.focus();
      }
    });
  } catch {
    tray = null;
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1600,
    height: 1000,
    minWidth: 1180,
    minHeight: 720,
    show: false,
    title: 'ULTRON — Mission Control',
    backgroundColor: '#040914',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  mainWindow.once('ready-to-show', () => mainWindow.show());
  mainWindow.loadFile(path.join(__dirname, 'index.html'));
  mainWindow.on('close', (event) => {
    if (!isQuitting && tray) {
      event.preventDefault();
      mainWindow.hide();
    } else {
      isQuitting = true;
    }
  });
}

app.whenReady().then(async () => {
  try {
    API_PORT = await reserveLoopbackPort();
  } catch (error) {
    dialog.showErrorBox('ULTRON startup failed', 'Could not reserve a local Mission Control port: ' + error.message);
    app.quit();
    return;
  }
  createWindow();
  await createTray();
  startEngine();
  updater = createUpdater({ app, autoUpdater, dialog, getWindow: () => mainWindow });
  void updater.initialize();

  ipcMain.handle('ultron:status', () => ({
    engine: engineState,
    updater: updater ? updater.getStatus() : null,
  }));
  ipcMain.handle('mission:api-config', (event) => {
    if (!mainWindow || event.senderFrame !== mainWindow.webContents.mainFrame) {
      throw new Error('Mission Control API configuration is only available to the main application frame.');
    }
    return { baseUrl: `http://${API_HOST}:${API_PORT}`, token: API_TOKEN };
  });
  ipcMain.handle('ultron:restart', () => {
    stopEngine();
    startEngine();
    return { ok: true };
  });
  ipcMain.handle('updates:check', () => (updater ? updater.checkNow() : null));
});

app.on('before-quit', () => {
  isQuitting = true;
  if (updater) updater.dispose();
  stopEngine();
});
app.on('window-all-closed', () => {});
