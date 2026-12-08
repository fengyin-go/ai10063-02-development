#!/usr/bin/env python3
"""停止本任务启动的 uvicorn（按 cmdline 精确匹配，排除自身）。"""
import glob
import os
import signal
import time

SELF = os.getpid()
killed = []
for path in glob.glob("/proc/[0-9]*/cmdline"):
    pid = int(path.split("/")[2])
    if pid == SELF:
        continue
    try:
        cmd = open(path, "rb").read().decode("utf-8", "replace").replace("\x00", " ")
    except OSError:
        continue
    if "app.main:app" in cmd and "uvicorn" in cmd and "/workspace/backend" in cmd:
        try:
            os.kill(pid, signal.SIGTERM)
            killed.append((pid, cmd.strip()[:160]))
        except ProcessLookupError:
            pass
print("terminated:", killed)
time.sleep(1.5)
# 若仍在，强杀
for pid, _ in killed:
    try:
        os.kill(pid, 0)
        os.kill(pid, signal.SIGKILL)
        print("SIGKILL", pid)
    except ProcessLookupError:
        pass
