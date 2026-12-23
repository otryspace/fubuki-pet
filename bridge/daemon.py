# -*- coding: utf-8 -*-
"""
daemon.py — 吹雪灯控守护进程
Electron 宠物通过 stdin/stdout 的 JSON 行协议控制它。

命令 (stdin, 每行一个 JSON):
  {"cmd":"ping"}                                    -> {"ok":true,"info":{...}}
  {"cmd":"effect","mode":"rainbow","color":[r,g,b],  硬件效果(fire-and-forget)
   "channel":"sync"}                                  channel: sync|led1..led4
  {"cmd":"soft","effect":"rainbow|breathing|marquee|spectrum|static|music|pet",
   "colors":[[r,g,b],...], "speed":1.0, "brightness":1.0,
   "zones":{"led2":30,"led3":30,"led4":30}}           软件渲染引擎
  {"cmd":"music","on":true,"gain":1.5,"floor":0.05}   麦克风律动(叠加在当前soft上)
  {"cmd":"pet","color":[r,g,b],"glow":0.0-1.0,"flash":0-1}  宠物同步
  {"cmd":"stop"}                                      停止软件引擎(保留硬件态)
  {"cmd":"status"}                                    当前状态

事件 (stdout, 每行一个 JSON):
  {"ev":"log","msg":...}  {"ev":"level","v":0..1}  {"ev":"err","msg":...}
"""
import json
import math
import sys
import threading
import time

from aura import AuraController, AuraError

try:
    import sounddevice as sd
    import numpy as np
    HAS_AUDIO = True
except Exception:
    HAS_AUDIO = False

FPS = 30
ZONE_NAMES = ["led1", "led2", "led3", "led4"]
DEFAULT_ZONES = {"led2": 30, "led3": 30, "led4": 30}


def hsv_to_rgb(h, s=1.0, v=1.0):
    h = h % 1.0
    i = int(h * 6)
    f = h * 6 - i
    p, q, t = v * (1 - s), v * (1 - s * f), v * (1 - s * (1 - f))
    r, g, b = [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)][i % 6]
    return (int(r * 255), int(g * 255), int(b * 255))


class AudioIn:
    """麦克风 RMS 电平 (0~1)"""
    def __init__(self):
        self.level = 0.0
        self.smooth = 0.0
        self._stream = None
        self._buf = []
        self._lock = threading.Lock()

    def start(self):
        if not HAS_AUDIO or self._stream:
            return False
        def cb(indata, frames, t, status):
            with self._lock:
                self._buf.append(float(np.abs(indata).mean()))
        try:
            self._stream = sd.RawInputStream(
                samplerate=16000, blocksize=480, channels=1, dtype="float32",
                callback=cb)
            self._stream.start()
            return True
        except Exception:
            self._stream = None
            return False

    def stop(self):
        if self._stream:
            try:
                self._stream.abort()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def poll(self):
        with self._lock:
            if self._buf:
                self.level = min(1.0, sum(self._buf) / len(self._buf) * 8)
                self._buf.clear()
            self.smooth = self.smooth * 0.7 + self.level * 0.3
            return self.smooth


class Engine:
    """软件渲染: 每帧算出各 zone 的 RGB 列表, 写 USB"""
    def __init__(self, aura, out):
        self.aura = aura
        self.out = out            # emit(ev dict)
        self.audio = AudioIn()
        self.lock = threading.Lock()
        self.running = False
        self.thread = None
        # 状态
        self.effect = "static"
        self.colors = [(255, 255, 255)]
        self.speed = 1.0
        self.brightness = 1.0
        self.zones = dict(DEFAULT_ZONES)
        self.music_on = False
        self.music_gain = 1.5
        self.music_floor = 0.04
        self.pet_color = None
        self.pet_glow = 0.0
        self.pet_flash = 0.0
        self.t = 0.0

    # ---- 控制 ----
    def apply_cmd(self, msg):
        c = msg.get("cmd")
        if c == "soft":
            self.effect = msg.get("effect", "static")
            cols = msg.get("colors")
            if cols:
                self.colors = [tuple(x[:3]) for x in cols]
            self.speed = float(msg.get("speed", 1.0))
            self.brightness = float(msg.get("brightness", 1.0))
            z = msg.get("zones")
            if z:
                self.zones = {k: max(1, min(120, int(v))) for k, v in z.items()
                              if k in ZONE_NAMES}
            self._start()
        elif c == "music":
            self.music_on = bool(msg.get("on", True))
            self.music_gain = float(msg.get("gain", 1.5))
            self.music_floor = float(msg.get("floor", 0.04))
            if self.music_on:
                ok = self.audio.start()
                self.emit({"ev": "log", "msg": f"music on ({'mic ok' if ok else 'no audio'})"})
            else:
                self.audio.stop()
                self.emit({"ev": "log", "msg": "music off"})
        elif c == "pet":
            col = msg.get("color")
            self.pet_color = tuple(col[:3]) if col else None
            self.pet_glow = float(msg.get("glow", self.pet_glow))
            fl = msg.get("flash")
            if fl is not None:
                self.pet_flash = float(fl)
        elif c == "stop":
            self._stop()

    def emit(self, ev):
        try:
            sys.stdout.write(json.dumps(ev, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except Exception:
            pass

    def _start(self):
        with self.lock:
            self.running = True
            if not self.thread or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()

    def _stop(self):
        with self.lock:
            self.running = False
        self.audio.stop()
        self.emit({"ev": "log", "msg": "engine stopped"})

    # ---- 渲染循环 ----
    def _loop(self):
        dt = 1.0 / FPS
        last_emit_level = 0.0
        while True:
            with self.lock:
                if not self.running:
                    break
                effect, colors = self.effect, list(self.colors)
                speed, bright = self.speed, self.brightness
                zones = dict(self.zones)
                music_on, m_gain, m_floor = self.music_on, self.music_gain, self.music_floor
                pet_color, pet_glow = self.pet_color, self.pet_glow
            self.t += dt
            t = self.t

            # 音乐电平
            level = 0.0
            if music_on:
                level = self.audio.poll()

            # 宠物闪烁衰减
            if self.pet_flash > 0:
                self.pet_flash = max(0.0, self.pet_flash - dt * 2.5)

            frames = {}
            total = sum(zones.values()) or 1
            gi = 0
            for zname, n in zones.items():
                strip = []
                for i in range(n):
                    rgb = self._pixel(effect, colors, speed, i, n, gi, total, t)
                    # 亮度
                    if bright != 1.0:
                        rgb = tuple(min(255, int(v * bright)) for v in rgb)
                    # 音乐: 整体亮度提升 + 脉冲
                    if level > m_floor:
                        env = min(1.0, (level - m_floor) * m_gain)
                        rgb = tuple(min(255, int(v * (0.35 + 0.65 * env) + 60 * env))
                                    for v in rgb)
                    # 宠物叠加: glow 混色, flash 白闪
                    if pet_color and pet_glow > 0:
                        g = min(1.0, pet_glow)
                        rgb = tuple(int(rgb[k] * (1 - g) + pet_color[k] * g)
                                    for k in range(3))
                    if self.pet_flash > 0:
                        f = min(1.0, self.pet_flash)
                        rgb = tuple(min(255, int(v + (255 - v) * f)) for v in rgb)
                    strip.append(rgb)
                    gi += 1
                frames[zname] = strip

            # 写 USB (每 zone 一次)
            try:
                for zname, strip in frames.items():
                    self.aura.direct_write(zname, strip)
            except Exception as e:
                self.emit({"ev": "err", "msg": f"usb: {e}"})
                break

            # 电平上报 (给宠物做律动动画, ~15Hz)
            if music_on and t - last_emit_level > 0.066:
                self.emit({"ev": "level", "v": round(level, 3)})
                last_emit_level = t

            time.sleep(dt)

    def _pixel(self, effect, colors, speed, i, n, gi, total, t):
        if not colors:
            colors = [(255, 255, 255)]
        if len(colors) == 1:
            base = colors[0]
        else:
            base = colors[int(gp * len(colors)) % len(colors)]
        p = i / max(1, n - 1) if n > 1 else 0.0
        gp = gi / max(1, total)

        if effect == "static":
            return base
        if effect == "breathing":
            w = 0.5 + 0.5 * math.sin(t * speed * 2.0)
            return tuple(int(v * w) for v in base)
        if effect == "rainbow":
            return hsv_to_rgb(gp + t * 0.1 * speed)
        if effect == "spectrum":
            return hsv_to_rgb(gp + t * 0.25 * speed, 1.0, 0.6 + 0.4 * math.sin(t * speed))
        if effect == "marquee":
            head = (t * speed * 0.5) % 1.0
            d = abs(gp - head)
            d = min(d, 1.0 - d)
            w = max(0.0, 1.0 - d * 6)
            return tuple(min(255, int(v * (0.15 + 0.85 * w))) for v in base)
        if effect == "music":
            return base
        if effect == "pet":
            return base
        return base


def main():
    aura = AuraController()
    out = lambda ev: None
    def emit(ev):
        sys.stdout.write(json.dumps(ev, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    engine = Engine(aura, emit)

    def handle(msg):
        c = msg.get("cmd")
        if c == "ping":
            fw = aura.read_firmware()
            cfg = aura.read_config()
            emit({"ok": True, "info": {
                "firmware": fw.decode(errors="replace").strip("\x00 ") if fw else None,
                "argb": aura.argb_count,
                "onboard_leds": aura.onboard_leds,
                "audio": HAS_AUDIO,
                "zones": engine.zones,
            }})
        elif c == "effect":
            mode = msg.get("mode", "static")
            if mode == "off":
                aura.all_off()          # 实机验证的完整熄灭序列
            else:
                color = tuple(msg.get("color", [255, 255, 255])[:3])
                aura.set_effect(mode, color, msg.get("channel", "sync"))
            emit({"ok": True})
        elif c in ("soft", "music", "pet", "stop"):
            engine.apply_cmd(msg)
            emit({"ok": True})
        elif c == "status":
            emit({"ok": True, "status": {
                "effect": engine.effect, "running": engine.running,
                "music": engine.music_on, "zones": engine.zones,
                "colors": [list(x) for x in engine.colors],
            }})
        else:
            emit({"ok": False, "err": f"unknown cmd {c}"})

    emit({"ev": "ready"})
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            handle(json.loads(line))
        except AuraError as e:
            emit({"ev": "err", "msg": str(e)})
        except Exception as e:
            emit({"ev": "err", "msg": f"{type(e).__name__}: {e}"})


if __name__ == "__main__":
    main()