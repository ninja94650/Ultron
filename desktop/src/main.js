const { app, BrowserWindow, dialog, ipcMain } = require('electron');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { autoUpdater } = require('electron-updater');
const { createUpdater } = require('./updater');

let mainWindow = null;
let engineProc = null;
let engineState = 'starting';
let updater = null;

function resolveRepoRoot() {
  if (app.isPackaged) {
    return path.resolve(process.resourcesPath, '..');
  }
  return path.resolve(__dirname, '..', '..');
}

function resolvePython(repoRoot) {
  const venvPy = path.join(repoRoot, '.venv', 'Scripts', 'python.exe');
  if (fs.existsSync(venvPy)) return venvPy;
  return 'python';
}

function publishEngine(state) {
  engineState = state;
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('engine:status', { state: engineState });
  }
}

function startEngine() {
  if (engineProc) return;
  const repoRoot = resolveRepoRoot();
  const mainPy = path.join(repoRoot, 'main.py');
  if (!fs.existsSync(mainPy)) {
    publishEngine('missing-main');
    return;
  }
  const py = resolvePython(repoRoot);
  publishEngine('running');
  engineProc = spawn(py, [mainPy, '--remote', '--show-hud', '--no-greeting'], {
    cwd: repoRoot,
    stdio: 'ignore',
    windowsHide: true,
  });
  engineProc.on('exit', () => {
    engineProc = null;
    publishEngine('stopped');
  });
}

function stopEngine() {
  if (engineProc) {
    try {
      engineProc.kill();
    } catch {}
    engineProc = null;
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 520,
    height: 360,
    resizable: false,
    title: 'ULTRON Desktop',
    backgroundColor: '#040914',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  mainWindow.loadFile(path.join(__dirname, 'index.html'));
}

app.whenReady().then(() => {
  createWindow();
  startEngine();
  updater = createUpdater({
    app,
    autoUpdater,
    dialog,
    getWindow: () => mainWindow,
  });
  void updater.initialize();

  ipcMain.handle('ultron:status', () => ({
    engine: engineState,
    updater: updater ? updater.getStatus() : null,
  }));
  ipcMain.handle('ultron:restart', () => {
    stopEngine();
    startEngine();
    return { ok: true };
  });
  ipcMain.handle('updates:check', () => (updater ? updater.checkNow() : null));
});

app.on('before-quit', () => {
  if (updater) updater.dispose();
  stopEngine();
});

app.on('window-all-closed', () => {
  app.quit();
});
