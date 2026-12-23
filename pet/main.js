const { app, BrowserWindow, Tray, Menu, ipcMain, nativeImage, screen } = require('electron');
const { spawn } = require('child_process');
const path = require('path');
const fs = require('fs');

// 灯控桥: 开发模式在 ../bridge, 打包后在 resources/bridge
const BRIDGE_DIR = app.isPackaged
  ? path.join(process.resourcesPath, 'bridge')
  : path.join(__dirname, '..', 'bridge');
const TRAY_PNG = path.join(__dirname, 'assets', 'tray.png');

const PET_W = 320;
const PET_H = 250;
const PANEL_H = 560;

let win = null;
let tray = null;
let daemon = null;
let panelOpen = false;
let musicOn = false;

// ---------- 灯控桥进程 ----------
function spawnDaemon() {
  const py = process.platform === 'win32' ? 'python' : 'python3';
  daemon = spawn(py, [path.join(BRIDGE_DIR, 'daemon.py')], {
    cwd: BRIDGE_DIR,
    windowsHide: true,
    env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
  });
  let buf = '';
  daemon.stdout.setEncoding('utf8');
  daemon.stdout.on('data', (d) => {
    buf += d;
    let idx;
    while ((idx = buf.indexOf('\n')) >= 0) {
      const line = buf.slice(0, idx).trim();
      buf = buf.slice(idx + 1);
      if (!line) continue;
      try {
        const msg = JSON.parse(line);
        if (win && !win.isDestroyed()) win.webContents.send('bridge', msg);
      } catch (e) { /* ignore */ }
    }
  });
  daemon.stderr.on('data', (d) => {
    const s = String(d).trim();
    if (s) console.error('[daemon]', s);
  });
  daemon.on('exit', () => {
    daemon = null;
    setTimeout(spawnDaemon, 3000);
  });
}

function toDaemon(msg) {
  if (daemon && daemon.stdin) {
    daemon.stdin.write(JSON.stringify(msg) + '\n');
  }
}

// ---------- 窗口 ----------
function createWindow() {
  const { workArea } = screen.getPrimaryDisplay();
  win = new BrowserWindow({
    width: PET_W,
    height: PET_H,
    x: workArea.x + workArea.width - PET_W - 24,
    y: workArea.y + workArea.height - PET_H - 12,
    transparent: true,
    frame: false,
    resizable: false,
    alwaysOnTop: 'screen-saver',
    skipTaskbar: true,
    hasShadow: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
    },
  });
  win.loadFile('index.html');
  win.on('closed', () => { win = null; });
  // --panel: 启动即展开灯效面板 (调试/演示)
  if (process.argv.includes('--panel')) {
    win.webContents.once('did-finish-load', () => setTimeout(() => setPanel(true), 600));
  }
  // --shot: 自截屏调试 (capturePage 直接取渲染器表面)
  if (process.argv.includes('--shot')) {
    win.webContents.once('did-finish-load', () => setTimeout(async () => {
      try {
        const img = await win.webContents.capturePage();
        fs.writeFileSync(path.join(__dirname, 'capture.png'), img.toPNG());
        console.log('[shot] saved', img.getSize());
      } catch (e) { console.error('[shot]', e); }
      app.exit(0);
    }, 4000));
  }
}

function setPanel(open) {
  if (!win) return;
  const h = open ? PANEL_H : PET_H;
  const [x, y] = win.getPosition();
  const [, curH] = win.getSize();
  // 底边保持不动
  win.setSize(PET_W, h);
  win.setPosition(x, y + curH - h);
  panelOpen = open;
  if (!win.isDestroyed()) win.webContents.send('panel', open);
}

// ---------- 托盘 ----------
function buildMenu() {
  return Menu.buildFromTemplate([
    {
      label: panelOpen ? '收起灯效面板' : '打开灯效面板',
      click: () => { setPanel(!panelOpen); win && win.webContents.send('menu', 'panel'); refreshTray(); },
    },
    { type: 'separator' },
    {
      label: '灯效',
      submenu: [
        { label: '静态白', click: () => { toDaemon({ cmd: 'soft', effect: 'static', colors: [[255, 255, 255]] }); notifyFx('静态白'); } },
        { label: '吹雪粉 呼吸', click: () => { toDaemon({ cmd: 'soft', effect: 'breathing', colors: [[255, 150, 200]] }); notifyFx('吹雪粉呼吸'); } },
        { label: '彩虹循环', click: () => { toDaemon({ cmd: 'soft', effect: 'rainbow' }); notifyFx('彩虹循环'); } },
        { label: '光谱循环', click: () => { toDaemon({ cmd: 'soft', effect: 'spectrum' }); notifyFx('光谱循环'); } },
        { label: '跑马灯', click: () => { toDaemon({ cmd: 'soft', effect: 'marquee', colors: [[120, 200, 255]] }); notifyFx('跑马灯'); } },
        { label: '硬件彩虹', click: () => { toDaemon({ cmd: 'effect', mode: 'rainbow' }); notifyFx('硬件彩虹'); } },
        { label: '熄灭', click: () => { toDaemon({ cmd: 'stop' }); toDaemon({ cmd: 'effect', mode: 'off' }); notifyFx('熄灭'); } },
      ],
    },
    {
      label: musicOn ? '音乐律动 ✓' : '音乐律动',
      click: () => {
        musicOn = !musicOn;
        toDaemon({ cmd: 'music', on: musicOn, gain: 1.4 });
        win && win.webContents.send('menu', 'music', musicOn);
        refreshTray();
      },
    },
    { type: 'separator' },
    {
      label: '开机自启',
      type: 'checkbox',
      checked: app.getLoginItemSettings().openAtLogin,
      click: (mi) => {
        app.setLoginItemSettings({
          openAtLogin: !mi.checked,
          path: process.execPath,
          args: [app.getAppPath()],
        });
      },
    },
    {
      label: win && win.isVisible() ? '隐藏宠物' : '显示宠物',
      click: () => { win && (win.isVisible() ? win.hide() : win.show()); },
    },
    { type: 'separator' },
    { label: '退出', click: () => { app.exit(0); } },
  ]);
}

function refreshTray() {
  if (tray) tray.setContextMenu(buildMenu());
}

function buildTray() {
  let img;
  if (fs.existsSync(TRAY_PNG)) {
    img = nativeImage.createFromPath(TRAY_PNG).resize({ width: 20, height: 20 });
  } else {
    img = nativeImage.createEmpty();
  }
  tray = new Tray(img);
  tray.setToolTip('吹雪桌宠 · Aura 灯控');
  refreshTray();
  tray.on('click', () => { win && win.show(); });
}

function notifyFx(name) {
  win && win.webContents.send('menu', 'fx', name);
}

// ---------- IPC ----------
ipcMain.on('send', (_e, msg) => toDaemon(msg));
ipcMain.on('panel:toggle', () => setPanel(!panelOpen));
ipcMain.on('panel:open', (_e, open) => setPanel(open !== false));
ipcMain.on('win:hide', () => win && win.hide());
ipcMain.on('win:quit', () => app.exit(0));
ipcMain.on('win:move', (_e, dx, dy) => {
  if (!win) return;
  const [x, y] = win.getPosition();
  win.setPosition(Math.round(x + dx), Math.round(y + dy));
});
ipcMain.on('tray:refresh', refreshTray);
ipcMain.on('music:set', (_e, v) => { musicOn = !!v; refreshTray(); });
ipcMain.handle('autostart:get', () => app.getLoginItemSettings().openAtLogin);
ipcMain.handle('autostart:set', (_e, v) => {
  app.setLoginItemSettings({ openAtLogin: !!v, path: process.execPath, args: [app.getAppPath()] });
  return app.getLoginItemSettings().openAtLogin;
});

// ---------- 启动 ----------
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => { win && win.show(); });
  app.whenReady().then(() => {
    spawnDaemon();
    createWindow();
    buildTray();
  });
  app.on('window-all-closed', () => { /* 托盘常驻 */ });
}