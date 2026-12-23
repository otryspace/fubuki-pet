# -*- coding: utf-8 -*-
"""
aura.py — 华硕 Aura USB HID 灯控核心
主板: ROG STRIX B850-G GAMING WIFI S (小吹雪 S)
设备: VID_0B05 PID_19AF (AURA LED Controller, 复合设备, HID 接口 MI_02)

协议来源(逆向, 开源验证):
  - frugalRGB (emaspa/frugalRGB) crates/frugalrgb-core/src/controllers/aura.rs
  - liquidctl aura_led.py / aura-led-guide
  - AuraLite PROTOKOLL.md / COMPATIBILITY.md
  - Hypercolor docs/specs/24-asus-aura-protocol-driver.md

帧格式: 65 字节, 首字节 Report ID = 0xEC, 其余 64 字节
  固件查询   EC 82          -> EC 02 + 16B 固件字段(offset 2 起)
  配置查询   EC B0          -> EC 30 + 60B(offset 4 起), ARGB通道数@绝对offset 6
  直接模式   EC 35 <ch> 00 00 FF
  写灯       EC 40 <起+旗> <off> <n> <RGB...>  每帧最多20组RGB, 末帧旗标 bit7 (0x80)
  硬件效果   EC 35 <ch> 00 00 <04|05>
主板固定灯区(通道0): 效果通道0 + 直出4, LED数@config offset 0x1B (1~16)
  静态: EC 35 00 00 00 FF 然后 EC 40 84 00 <count> <RGB...>
ARGB 接针通道 ID: 1~4
"""
import sys
import time

import hid

VID = 0x0B05
PID = 0x19AF
REPORT_ID = 0xEC
FRAME_LEN = 65  # report id + 64


class AuraError(Exception):
    pass


class AuraController:
    def __init__(self, verbose=False):
        self.verbose = verbose
        self.dev = None
        self.path = None
        self.firmware = None
        self.config = None
        self.argb_count = 0     # ARGB 接针通道数
        self.onboard_leds = 0   # 主板固定灯区 LED 数
        self._open()

    # ---------- 连接 ----------
    def _open(self):
        infos = hid.enumerate(VID, PID)
        if not infos:
            raise AuraError("未找到 AURA LED Controller (VID_0B05 PID_19AF)")
        # 优先 MI_02 (HID 接口); 按 usage 匹配 FF72/00A1 更佳
        chosen = None
        for info in infos:
            if info.get("usage_page") == 0xFF72 and info.get("usage") == 0x00A1:
                chosen = info
                break
        if chosen is None:
            for info in infos:
                if "mi_02" in info["path"].lower():
                    chosen = info
                    break
        if chosen is None:
            # 挑一个能读写的
            for info in infos:
                if info.get("interface_number") is not None:
                    chosen = info
                    break
        if chosen is None:
            chosen = infos[0]
        self.path = chosen["path"]
        self.dev = hid.device()
        self.dev.open_path(self.path)
        if self.verbose:
            print(f"[aura] 打开 {chosen.get('path')!r} "
                  f"usage={chosen.get('usage_page')}:{chosen.get('usage')} "
                  f"serial={chosen.get('serial_number')}", file=sys.stderr)

    def close(self):
        if self.dev:
            try:
                self.dev.close()
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    # ---------- 底层收发 ----------
    def _frame(self, *payload):
        """64字节负载 -> 65字节带report id的帧"""
        buf = bytearray(FRAME_LEN)
        buf[0] = REPORT_ID
        n = min(len(payload), 64)
        buf[1:1 + n] = payload[:n]
        return bytes(buf)

    def send(self, *payload):
        self.dev.write(self._frame(*payload))

    def recv(self, timeout_ms=300):
        self.dev.set_nonblocking(True)
        end = time.time() + timeout_ms / 1000.0
        while time.time() < end:
            data = self.dev.read(FRAME_LEN, 100)
            if data:
                return bytes(data)
            time.sleep(0.005)
        self.dev.set_nonblocking(False)
        return None

    def query(self, *payload, timeout_ms=300):
        self.send(*payload)
        return self.recv(timeout_ms)

    # ---------- 查询 ----------
    def read_firmware(self):
        resp = self.query(0x82)
        if resp and len(resp) >= 3 and resp[1] == 0x02:
            self.firmware = resp[2:2 + 16]
        return self.firmware

    def read_config(self):
        resp = self.query(0xB0)
        if resp and len(resp) >= 65 and resp[1] == 0x30:
            self.config = resp
            self.argb_count = resp[6]
            # LED 数在绝对 offset 0x1B (27), 有效范围 1~16
            n = resp[0x1B]
            self.onboard_leds = n if 1 <= n <= 16 else 0
        return self.config

    # ---------- 灯效 ----------
    def direct_mode(self, channel=0):
        """切到软件直控"""
        self.send(0x35, channel, 0x00, 0x00, 0xFF)

    def hw_mode(self, channel=0, mode=4):
        """恢复硬件效果 (04/05)"""
        self.send(0x35, channel, 0x00, 0x00, mode)

    # ---- liquidctl 完整协议 (aura_led.py, GPL-3.0-or-later) ----
    # 通道: name -> (channel_id, direct_channel_id, channel_type, rgb_offset)
    #   type 0 = RGB 4针总线, type 1 = ARGB 接针
    CHANNELS = {
        "led1": (0x01, 0x00, 0x00, 0x00),  # RGB 4针
        "led2": (0x02, 0x00, 0x01, 0x01),  # ARGB
        "led3": (0x04, 0x01, 0x01, 0x02),  # ARGB
        "led4": (0x08, 0x02, 0x01, 0x03),  # ARGB
    }
    # 硬件效果模式 (fire-and-forget), True=带颜色
    EFFECT_MODES = {
        "off": (0x00, False), "static": (0x01, True), "breathing": (0x02, True),
        "flashing": (0x03, True), "spectrum_cycle": (0x04, False),
        "rainbow": (0x05, False), "spectrum_breathing": (0x06, False),
        "chase_fade": (0x07, True), "spectrum_chase_fade": (0x08, False),
        "chase": (0x09, True), "spectrum_chase": (0x0A, False),
        "spectrum_wave": (0x0B, False), "chase_rainbow_pulse": (0x0C, False),
        "rainbow_flicker": (0x0D, False), "gentle_transition": (0x10, False),
        "wave_propagation": (0x11, False), "wave_propagation_pause": (0x12, False),
        "red_pulse": (0x13, False),
    }

    def _apply_effect(self, ch_name, mode_name, color=(0, 0, 0)):
        """单通道硬件效果序列 (liquidctl)"""
        ch_id, _dch, ch_type, rgb_off = self.CHANNELS[ch_name]
        mode_val, takes = self.EFFECT_MODES[mode_name]
        r, g, b = color if takes else (0, 0, 0)
        d1 = [0x35, ch_type, 0x00, 0x00, mode_val]
        d2 = [0x36, 0x00, ch_id, 0x00] + [0, 0, 0] * rgb_off + [r, g, b]
        self.send(*d1)
        self.send(*d2)
        self.send(0x3F, 0x55, 0x00, 0x00)          # end_seq2
        self.send(0x35, 0x00, 0x00, 0x01, 0x05)    # end_seq1
        self.send(0x3F, 0x55, 0x00, 0x00)

    def set_effect(self, mode_name, color=(0, 0, 0), channel="sync"):
        """硬件效果: channel = led1..led4 或 sync(全部)"""
        if channel == "sync":
            for ch in self.CHANNELS:
                self._apply_effect(ch, mode_name, color)
        else:
            self._apply_effect(channel, mode_name, color)

    def reset_channels(self):
        for _ in range(5):
            self.send(0x38, 0x01, 0x01)
            self.send(0x38, 0x00, 0x01)

    def enter_direct_full(self):
        """完整进入直接模式 (liquidctl channel_off 序列)"""
        self.send(0x35, 0x00, 0x00, 0x00, 0xFF)   # end_effect
        for _ in range(5):
            self.send(0x38, 0x01, 0x00)
            self.send(0x38, 0x00, 0x00)
        self.send(0x35, 0x01, 0x00, 0x00, 0xFF)   # channel_off_prefix

    def direct_write(self, ch_name, rgb_list):
        """
        直接模式逐灯写. ch_name = led1..led4
        帧: EC 40 <direct_ch|0x80末帧> <offset> <n> <RGB...>, offset 步进 20
        """
        dch = self.CHANNELS[ch_name][1]
        n = len(rgb_list)
        if n == 0:
            return
        pos = 0
        while pos < n:
            chunk = rgb_list[pos:pos + 20]
            last = 1 if pos + 20 >= n else 0
            payload = [0x40, dch | (0x80 if last else 0), pos, len(chunk)]
            for r, g, b in chunk:
                payload += [r & 0xFF, g & 0xFF, b & 0xFF]
            self.send(*payload)
            pos += 20

    def set_leds_onboard(self, rgb_list):
        """
        写主板固定灯区. rgb_list: [(r,g,b), ...]
        帧: EC 40 84 00 <count> <RGB...>  每帧最多20组
        """
        n = len(rgb_list)
        if n == 0:
            return
        if self.onboard_leds and n > self.onboard_leds:
            rgb_list = rgb_list[:self.onboard_leds]
            n = len(rgb_list)
        chunks = [rgb_list[i:i + 20] for i in range(0, n, 20)]
        for ci, chunk in enumerate(chunks):
            last = 1 if ci == len(chunks) - 1 else 0
            payload = [0x40, 0x04 | (0x80 if last else 0), 0x00, len(chunk)]
            for r, g, b in chunk:
                payload += [r & 0xFF, g & 0xFF, b & 0xFF]
            self.send(*payload)

    def set_color(self, r, g, b, channel=0):
        self.direct_mode(channel)
        n = self.onboard_leds if channel == 0 else 1
        if n == 0:
            n = 1
        self.set_leds_onboard([(r, g, b)] * n)

    def all_off(self):
        """
        全通道熄灭 (liquidctl channel_off 完整序列, 实机验证有效):
        end_effect -> EC38×5 -> channel_off_prefix -> 直写120灯零 -> end_direct
        """
        for ch in self.CHANNELS:
            self.send(0x35, 0x00, 0x00, 0x00, 0xFF)
            for _ in range(5):
                self.send(0x38, 0x01, 0x00)
                self.send(0x38, 0x00, 0x00)
            self.send(0x35, 0x01, 0x00, 0x00, 0xFF)
            dch = self.CHANNELS[ch][1]
            for i in (0, 20, 40, 60, 80, 100):
                self.send(0x40, dch | (0x80 if i == 100 else 0), i, 20)
            self.send(0x35, 0x00, 0x00, 0x00, 0x00)


# ---------- CLI ----------
def _hexdump(data, base=0):
    for i in range(0, len(data), 16):
        row = data[i:i + 16]
        hexs = " ".join(f"{b:02X}" for b in row)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
        print(f"  {base+i:04X}  {hexs:<47}  {asc}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "info"
    with AuraController(verbose=True) as a:
        print("[aura] 设备已连接")

        if cmd == "info":
            fw = a.read_firmware()
            print("固件:", fw.hex(" ") if fw else "(无应答)")
            cfg = a.read_config()
            if cfg:
                print(f"ARGB 通道数: {a.argb_count}   主板灯区 LED 数: {a.onboard_leds}")
                _hexdump(cfg)
            else:
                print("配置: 无应答")

        elif cmd == "color":
            r = int(sys.argv[2], 16) if len(sys.argv) > 2 else 255
            g = int(sys.argv[3], 16) if len(sys.argv) > 3 else 255
            b = int(sys.argv[4], 16) if len(sys.argv) > 4 else 255
            a.read_config()
            a.set_color(r, g, b)
            print(f"[aura] 设为 #{r:02X}{g:02X}{b:02X} x{a.onboard_leds or 1}")

        elif cmd == "fx":
            # fx <mode> [r,g,b] [ch=sync]
            mode = sys.argv[2]
            color = (255, 255, 255)
            ch = "sync"
            if len(sys.argv) > 3:
                parts = [int(x) for x in sys.argv[3].split(",")]
                color = tuple(parts[:3])
            if len(sys.argv) > 4:
                ch = sys.argv[4]
            a.set_effect(mode, color, ch)
            print(f"[aura] 效果 {mode} color={color} ch={ch}")

        elif cmd == "off":
            a.all_off()
            print("[aura] 全灭 (liquidctl channel_off 序列)")

        elif cmd == "offall":
            # 分阶段熄灭, 每阶段停 2.5 秒观察
            print("== 阶段1: end_direct (退出直接模式 EC 35 00 00 00 00) ==")
            a.send(0x35, 0x00, 0x00, 0x00, 0x00)
            time.sleep(2.5)

            print("== 阶段2: liquidctl channel_off 全序列 (EC38×5 + 前缀 + 直写120灯零) ==")
            for ch in ["led1", "led2", "led3", "led4"]:
                a.send(0x35, 0x00, 0x00, 0x00, 0xFF)      # end_effect
                for _ in range(5):
                    a.send(0x38, 0x01, 0x00)
                    a.send(0x38, 0x00, 0x00)
                a.send(0x35, 0x01, 0x00, 0x00, 0xFF)      # channel_off_prefix
                dch = a.CHANNELS[ch][1]
                for i in (0, 20, 40, 60, 80, 100):
                    a.send(0x40, dch | (0x80 if i == 100 else 0), i, 20)
                a.send(0x35, 0x00, 0x00, 0x00, 0x00)      # end_direct
            time.sleep(2.5)

            print("== 阶段3: 简单效果模式 off (EC35/36 序列) ==")
            a.set_effect("off")
            time.sleep(2.5)

            print("== 阶段4: 裸直接写零 (无 EC38 前奏) ==")
            for ch in ["led1", "led2", "led3", "led4"]:
                a.direct_write(ch, [(0, 0, 0)] * 120)
            time.sleep(2.5)
            print("== 完成, 哪一步灭的? ==")

        elif cmd == "ftest":
            print("== 硬件效果巡演 (看灯!) ==")
            seq = [
                ("static",  (255, 255, 255), 3.0, "静态白"),
                ("breathing", (255, 60, 60), 5.0, "呼吸红"),
                ("rainbow", (0, 0, 0), 5.0, "彩虹"),
                ("spectrum_cycle", (0, 0, 0), 5.0, "光谱循环"),
                ("chase",   (80, 160, 255), 5.0, "追色蓝"),
                ("static",  (255, 150, 200), 3.0, "静态吹雪粉"),
            ]
            for mode, color, hold, name in seq:
                a.set_effect(mode, color)
                print(f"  -> {name}")
                time.sleep(hold)
            print("巡演结束")

        elif cmd == "dtest":
            print("== 直接模式测试: led2红 led3绿 led4蓝, 各30灯 ==")
            a.read_config()
            a.enter_direct_full()
            for ch, color in [("led2", (255, 0, 0)), ("led3", (0, 255, 0)), ("led4", (0, 0, 255))]:
                a.direct_write(ch, [color] * 30)
            print("  已写入, 保持 6 秒...")
            time.sleep(6)
            a.set_effect("static", (255, 255, 255))
            print("  恢复静态白 (退出直接模式)")


if __name__ == "__main__":
    main()