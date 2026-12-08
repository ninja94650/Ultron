const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('ultronDesktop', {
  getStatus: () => ipcRenderer.invoke('ultron:status'),
  restartEngine: () => ipcRenderer.invoke('ultron:restart'),
  checkUpdates: () => ipcRenderer.invoke('updates:check'),
  onUpdateStatus: (cb) => ipcRenderer.on('updates:status', (_e, data) => cb(data)),
  onEngineStatus: (cb) => ipcRenderer.on('engine:status', (_e, data) => cb(data)),
});
