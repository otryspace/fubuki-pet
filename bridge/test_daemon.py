# -*- coding: utf-8 -*-
"""test_daemon.py — 无头测试守护进程"""
import json
import subprocess
import sys
import time

p = subprocess.Popen(
    [sys.executable, "daemon.py"],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    text=True, encoding="utf-8")

def send(msg):
    p.stdin.write(json.dumps(msg) + "\n")
    p.stdin.flush()

def drain(label):
    time.sleep(0.4)
    # 非阻塞读 stdout 累积行
    import threading
    lines = []
    def rd():
        while True:
            line = p.stdout.readline()
            if not line:
                break
            lines.append(line.strip())
    # 简单做法: 每次 send 后睡一下再读已有行
    print(f"--- {label} ---")

# 用线程持续收
collected = []
def reader():
    for line in p.stdout:
        collected.append(line.strip())

import threading
th = threading.Thread(target=reader, daemon=True)
th.start()

send({"cmd": "ping"})
time.sleep(1.0)
send({"cmd": "soft", "effect": "rainbow", "zones": {"led2": 30, "led3": 30}})
time.sleep(1.5)
send({"cmd": "pet", "color": [255, 150, 200], "glow": 0.4, "flash": 1.0})
time.sleep(1.0)
send({"cmd": "music", "on": True, "gain": 1.2})
time.sleep(1.5)
send({"cmd": "status"})
time.sleep(0.5)
send({"cmd": "stop"})
time.sleep(0.5)
send({"cmd": "effect", "mode": "static", "color": [255, 255, 255]})
time.sleep(0.8)

p.stdin.close()
try:
    p.wait(timeout=3)
except subprocess.TimeoutExpired:
    p.kill()

for line in collected:
    print(line)
err = p.stderr.read()
if err:
    print("--- stderr ---")
    print(err[-2000:])