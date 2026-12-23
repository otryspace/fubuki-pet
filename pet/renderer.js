/* renderer.js — 吹雪桌宠交互逻辑 */
(() => {
  // 浏览器预览垫片 (无 Electron 时也能看形象)
  if (!window.pet) {
    window.pet = {
      send() {}, panelToggle() {}, panelOpen() {}, hide() {}, quit() {},
      autostartGet: () => Promise.resolve(false),
      autostartSet: () => Promise.resolve(false),
      onBridge() {}, onMenu() {}, onPanel() {}, trayRefresh() {}, setMusic() {},
    };
  }
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => [...document.querySelectorAll(s)];

  const petwrap = $('#petwrap');
  const bubble = $('#bubble');
  const bubbleText = $('#bubble-text');
  const glowc = $('#glowc');
  const statusLine = $('#status-line');

  // ---------- 状态 ----------
  const state = {
    fx: 'static',
    color: [127, 208, 255],
    speed: 1.0,
    bright: 1.0,
    music: false,
    panel: false,
    sleeping: false,
    lastInteract: Date.now(),
    level: 0,
  };

  const hexToRgb = (h) => [
    parseInt(h.slice(1, 3), 16),
    parseInt(h.slice(3, 5), 16),
    parseInt(h.slice(5, 7), 16),
  ];
  const rgbToHex = (c) =>
    '#' + c.map((v) => Math.max(0, Math.min(255, v | 0)).toString(16).padStart(2, '0')).join('');

  // ---------- 气泡 ----------
  let bubbleTimer = null;
  function say(text, ms = 2600) {
    bubbleText.textContent = text;
    bubble.classList.remove('hidden');
    clearTimeout(bubbleTimer);
    bubbleTimer = setTimeout(() => bubble.classList.add('hidden'), ms);
  }

  // ---------- 表情 ----------
  let happyTimer = null;
  function happy() {
    petwrap.classList.remove('sleep');
    state.sleeping = false;
    petwrap.classList.add('happy');
    clearTimeout(happyTimer);
    happyTimer = setTimeout(() => petwrap.classList.remove('happy'), 650);
  }

  // 发呆睡觉
  setInterval(() => {
    if (!state.sleeping && Date.now() - state.lastInteract > 90_000) {
      state.sleeping = true;
      petwrap.classList.add('sleep');
    }
  }, 5000);
  function wake() {
    state.lastInteract = Date.now();
    if (state.sleeping) {
      state.sleeping = false;
      petwrap.classList.remove('sleep');
      happy();
    }
  }

  // ---------- 光环 ----------
  function setGlow(rgb, opacity = 0.3) {
    glowc.setAttribute('fill', rgbToHex(rgb));
    glowc.setAttribute('opacity', opacity);
  }

  // ---------- 发命令 ----------
  function pushSoft() {
    window.pet.send({
      cmd: 'soft',
      effect: state.fx === 'off' ? 'static' : state.fx,
      colors: [state.color],
      speed: state.speed,
      brightness: state.bright,
      zones: zoneCounts(),
    });
  }
  function zoneCounts() {
    const z = {};
    $$('.zone-n').forEach((el) => { z[el.dataset.z] = parseInt(el.value) || 30; });
    return z;
  }

  // ---------- 灯效 chips ----------
  $$('.chip').forEach((chip) => {
    chip.addEventListener('click', () => {
      wake();
      const fx = chip.dataset.fx;
      $$('.chip').forEach((c) => c.classList.remove('on'));
      chip.classList.add('on');
      if (fx === 'off') {
        state.fx = 'off';
        window.pet.send({ cmd: 'stop' });
        window.pet.send({ cmd: 'effect', mode: 'off' });
        setGlow([90, 100, 130], 0.15);
        say('晚安，灯灯睡觉觉 💤');
      } else {
        state.fx = fx;
        pushSoft();
        const names = { static: '纯色', breathing: '呼吸', rainbow: '彩虹', spectrum: '光谱', marquee: '跑马灯' };
        say(`灯效 · ${names[fx]} ✨`);
        happy();
        setGlow(state.color);
      }
    });
  });

  // ---------- 色板 ----------
  $$('.sw[data-c]').forEach((sw) => {
    sw.addEventListener('click', () => {
      wake();
      $$('.sw').forEach((s) => s.classList.remove('on'));
      sw.classList.add('on');
      state.color = hexToRgb(sw.dataset.c);
      $('#custom-color').value = rgbToHex(state.color);
      if (state.fx === 'off') { state.fx = 'static'; $$('.chip').forEach((c) => c.classList.toggle('on', c.dataset.fx === 'static')); }
      pushSoft();
      setGlow(state.color);
      happy();
    });
  });
  $('#custom-color').addEventListener('input', (e) => {
    state.color = hexToRgb(e.target.value);
    $$('.sw[data-c]').forEach((s) => s.classList.remove('on'));
    if (state.fx === 'off') { state.fx = 'static'; $$('.chip').forEach((c) => c.classList.toggle('on', c.dataset.fx === 'static')); }
    pushSoft();
    setGlow(state.color);
  });

  // ---------- 滑条 ----------
  $('#speed').addEventListener('input', (e) => {
    state.speed = parseFloat(e.target.value);
    $('#speed-val').textContent = state.speed.toFixed(1) + '×';
    pushSoft();
  });
  $('#bright').addEventListener('input', (e) => {
    state.bright = parseFloat(e.target.value);
    $('#bright-val').textContent = Math.round(state.bright * 100) + '%';
    pushSoft();
  });

  // ---------- 音乐 ----------
  $('#music-tgl').addEventListener('change', (e) => {
    state.music = e.target.checked;
    window.pet.send({ cmd: 'music', on: state.music, gain: 1.4 });
    window.pet.setMusic(state.music);
    window.pet.trayRefresh();
    say(state.music ? '音乐律动开始 🎵' : '音乐律动暂停');
    wake();
  });

  // ---------- 开机自启 ----------
  window.pet.autostartGet().then((v) => { $('#auto-tgl').checked = v; });
  $('#auto-tgl').addEventListener('change', (e) => {
    window.pet.autostartSet(e.target.checked).then((v) => {
      $('#auto-tgl').checked = v;
      say(v ? '开机自启已开启 🚀' : '开机自启已关闭');
    });
  });

  // ---------- 灯珠数 ----------
  $$('.zone-n').forEach((el) => {
    el.addEventListener('change', () => { wake(); pushSoft(); });
  });

  // ---------- 面板 ----------
  function applyPanelUI(open) {
    state.panel = open;
    $('#panel').classList.toggle('hidden', !open);
    document.body.style.height = open ? '560px' : '250px';
  }
  function openPanel(open) {
    applyPanelUI(open);
    window.pet.panelOpen(open);
    window.pet.trayRefresh();
    if (open) wake();
  }
  window.pet.onPanel((open) => applyPanelUI(open));
  $('#panel-close').addEventListener('click', () => openPanel(false));
  $('#btn-hide').addEventListener('click', () => window.pet.hide());
  $('#btn-quit').addEventListener('click', () => window.pet.quit());

  // 双击宠物开面板
  petwrap.addEventListener('dblclick', (e) => {
    e.preventDefault();
    openPanel(!state.panel);
  });

  // 摸宠物 + 手动拖窗 (app-region no-drag, 事件不被吞)
  let downAt = 0;
  let dragging = false;
  let lastPos = null;
  petwrap.addEventListener('mousedown', (e) => {
    if (e.button !== 0) return;
    downAt = Date.now();
    dragging = true;
    lastPos = { x: e.screenX, y: e.screenY };
    wake();
  });
  window.addEventListener('mousemove', (e) => {
    if (!dragging || !lastPos) return;
    const dx = e.screenX - lastPos.x;
    const dy = e.screenY - lastPos.y;
    if (dx || dy) {
      lastPos = { x: e.screenX, y: e.screenY };
      window.pet.moveWin(dx, dy);
    }
  });
  window.addEventListener('mouseup', () => {
    if (!dragging) return;
    dragging = false;
    lastPos = null;
    if (Date.now() - downAt < 300) {
      happy();
      window.pet.send({ cmd: 'pet', color: state.color, glow: 0.45, flash: 0.9 });
      const lines = ['摸到了！嘿嘿 ♡', '吹雪今天也亮晶晶 ✨', '灯灯和我是一体的～', '再摸一下？', '❄ 雪花印记发烫了'];
      say(lines[Math.floor(Math.random() * lines.length)]);
    }
  });

  // 右键菜单 (窗口级)
  document.addEventListener('contextmenu', (e) => {
    // Electron 默认无菜单; 用 tray 风格: 直接 toggle 面板 + 快捷
    e.preventDefault();
    wake();
    openPanel(!state.panel);
  });

  // ---------- 桥消息 ----------
  window.pet.onBridge((msg) => {
    if (msg.ev === 'ready') {
      statusLine.textContent = '桥接就绪';
      say('吹雪，前来报道！❄ 双击我打开灯控', 3600);
    } else if (msg.ev === 'level') {
      state.level = msg.v;
      // 音乐律动: 宠物弹跳 + 光环脉动
      const s = 1 + msg.v * 0.09;
      petwrap.style.transform = `translateY(${-msg.v * 7}px) scale(${s})`;
      if (state.music) setGlow(state.color, 0.22 + msg.v * 0.5);
    } else if (msg.ev === 'log') {
      statusLine.textContent = msg.msg;
    } else if (msg.ev === 'err') {
      statusLine.textContent = '⚠ ' + msg.msg;
    } else if (msg.ok && msg.info) {
      statusLine.textContent =
        `固件 ${msg.info.firmware || '?'} · ARGB×${msg.info.argb}` +
        (msg.info.audio ? '' : ' · 无麦克风');
    }
  });

  // 托盘菜单事件
  window.pet.onMenu((kind, data) => {
    if (kind === 'panel') openPanel(!state.panel);
    else if (kind === 'music') { state.music = data; $('#music-tgl').checked = data; }
    else if (kind === 'fx') { say('灯效 · ' + data); happy(); wake(); }
  });

  // ---------- 初始化 ----------
  window.pet.send({ cmd: 'ping' });
  $$('.chip[data-fx="static"]').forEach((c) => c.classList.add('on'));
  setGlow(state.color);
  console.log('[pet] renderer booted');
})();