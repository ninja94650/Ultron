const { contextBridge, ipcRenderer } = require('electron');

const allowedRequests = new Set(['GET /v1/status', 'POST /v1/stop']);

function subscribe(channel, callback) {
  if (typeof callback !== 'function') throw new TypeError('Callback required');
  const listener = (_event, payload) => callback(payload);
  ipcRenderer.on(channel, listener);
  return () => ipcRenderer.removeListener(channel, listener);
}

contextBridge.exposeInMainWorld('ultronDesktop', Object.freeze({
  getStatus: () => ipcRenderer.invoke('ultron:status'),
  restartEngine: () => ipcRenderer.invoke('ultron:restart'),
  request: (request) => {
    if (!request || typeof request !== 'object') return Promise.reject(new TypeError('Request object required'));
    const method = String(request.method || '').toUpperCase();
    const path = String(request.path || '');
    if (!allowedRequests.has(`${method} ${path}`)) return Promise.reject(new Error('Bridge route denied by preload'));
    return ipcRenderer.invoke('ultron:bridge-request', { method, path });
  },
  checkUpdates: () => ipcRenderer.invoke('updates:check'),
  onUpdateStatus: (callback) => subscribe('updates:status', callback),
  onEngineStatus: (callback) => subscribe('engine:status', callback),
}));
