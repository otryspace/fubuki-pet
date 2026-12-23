# -*- coding: utf-8 -*-
"""make_icon.py — 生成托盘图标 tray.png (64x64 吹雪狐脸, 纯手搓PNG)"""
import zlib
import struct
import os

W = H = 64
WHITE = (250, 251, 254, 255)
EDGE = (190, 200, 222, 255)
PINK = (255, 201, 221, 255)
DARK = (69, 75, 102, 255)
BLUE = (143, 199, 238, 255)

px = [[(0, 0, 0, 0) for _ in range(W)] for _ in range(H)]


def put(x, y, c):
    if 0 <= x < W and 0 <= y < H:
        px[y][x] = c


def circle(cx, cy, r, c, ring=None):
    for y in range(H):
        for x in range(W):
            d2 = (x - cx) ** 2 + (y - cy) ** 2
            if d2 <= r * r:
                put(x, y, c)
            elif ring and d2 <= (r + 1.2) ** 2:
                put(x, y, ring)


def tri(pts, c):
    """简单扫描线填充三角形"""
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    for y in range(min(ys), max(ys) + 1):
        for x in range(min(xs), max(xs) + 1):
            # 重心坐标
            (x1, y1), (x2, y2), (x3, y3) = pts
            d = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
            if d == 0:
                continue
            a = ((y2 - y3) * (x - x3) + (x3 - x2) * (y - y3)) / d
            b = ((y3 - y1) * (x - x3) + (x1 - x3) * (y - y3)) / d
            g = 1 - a - b
            if a >= 0 and b >= 0 and g >= 0:
                put(x, y, c)


# 耳朵 (先画, 被头盖住一部分)
tri([(12, 30), (22, 4), (34, 22)], WHITE)
tri([(16, 26), (22, 9), (29, 21)], PINK)
tri([(52, 30), (42, 4), (30, 22)], WHITE)
tri([(48, 26), (42, 9), (35, 21)], PINK)

# 头
circle(32, 38, 21, WHITE, ring=EDGE)

# 雪花印记
for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, 1), (-1, 1), (1, -1)]:
    put(32 + dx * 3, 26 + dy * 3, BLUE)

# 眼睛
circle(25, 38, 2, DARK)
circle(39, 38, 2, DARK)

# 鼻子
put(31, 45, PINK); put(32, 45, PINK); put(31, 46, PINK); put(32, 46, PINK)

# 腮红
put(21, 44, PINK); put(22, 44, PINK)
put(41, 44, PINK); put(42, 44, PINK)


def chunk(tag, data):
    return (struct.pack('>I', len(data)) + tag + data
            + struct.pack('>I', zlib.crc32(tag + data) & 0xFFFFFFFF))


raw = b''.join(
    b'\x00' + b''.join(struct.pack('4B', *px[y][x]) for x in range(W))
    for y in range(H))

png = (b'\x89PNG\r\n\x1a\n'
       + chunk(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, 6, 0, 0, 0))
       + chunk(b'IDAT', zlib.compress(raw, 9))
       + chunk(b'IEND', b''))

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pet', 'assets')
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, 'tray.png'), 'wb') as f:
    f.write(png)
print('tray.png ->', len(png), 'bytes')

# ---- 同款 ICO (PNG 内嵌, Win Vista+) ----
ico_dir = struct.pack('<HHH', 0, 1, 1)
ico_entry = struct.pack('<BBBBHHII', W % 256, H % 256, 0, 0, 1, 32, len(png), 22)
with open(os.path.join(out, 'icon.ico'), 'wb') as f:
    f.write(ico_dir + ico_entry + png)
print('icon.ico ->', os.path.join(out, 'icon.ico'))