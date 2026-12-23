const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('pet', {
  send: (msg) => ipcRenderer.send('send', msg),
  panelToggle: () => ipcRenderer.send('panel:toggle'),
  panelOpen: (open) => ipcRenderer.send('panel:open', open),
  hide: () => ipcRenderer.send('win:hide'),
  quit: () => ipcRenderer.send('win:quit'),
  moveWin: (dx, dy) => ipcRenderer.send('win:move', dx, dy),
  autostartGet: () => ipcRenderer.invoke('autostart:get'),
  autostartSet: (v) => ipcRenderer.invoke('autostart:set', v),
  onBridge: (cb) => ipcRenderer.on('bridge', (_e, msg) => cb(msg)),
  onMenu: (cb) => ipcRenderer.on('menu', (_e, kind, data) => cb(kind, data)),
  onPanel: (cb) => ipcRenderer.on('panel', (_e, open) => cb(open)),
  trayRefresh: () => ipcRenderer.send('tray:refresh'),
  setMusic: (v) => ipcRenderer.send('music:set', v),
});