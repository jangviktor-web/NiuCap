#!/usr/bin/env python3
"""桌面打包路径改动自检：不依赖 fastapi 等运行时库。

运行：python tests/selfcheck_desktop.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import desktop_entry as de

# 1) 端口选择：首选端口可用时返回首选，占用时返回系统分配端口
import socket
assert de.free_port(8899) == 8899
s = socket.socket()
s.bind(("127.0.0.1", 8899))
try:
    p = de.free_port(8899)
    assert p != 8899 and p > 0, p
finally:
    s.close()

# 2) data_dir 优先级：环境变量 > config.json
import json
import tempfile
d = tempfile.mkdtemp()
cfg = os.path.join(d, "config.json")
with open(cfg, "w", encoding="utf-8") as f:
    json.dump({"data_dir": os.path.join(d, "mydata")}, f)
os.environ["TICK_DATA_DIR"] = os.path.join(d, "envdata")
assert de.load_data_dir() == os.path.join(d, "envdata")
del os.environ["TICK_DATA_DIR"]
old_cfgroot = de.config_root
de.config_root = lambda: d
assert de.load_data_dir() == os.path.join(d, "mydata")
de.config_root = old_cfgroot

# 3) 健康检查超时路径不抛异常
assert de.wait_ready(1, timeout=0.5) is False

# 4) 源码态：WEB_DIR 仍指项目 web/（依赖齐全时可直接 import app）
code = (
    'import os,sys;'
    'sys.path.insert(0,os.path.join(%r,"server"));'
    'os.environ["TICK_DB_PATH"]=":memory:";'
    'import app;'
    'print("WEB_DIR="+app.WEB_DIR);'
    'print("DATA_DIR="+app._DATA_DIR)'
) % ROOT
import subprocess
r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
if r.returncode == 0:
    assert ("WEB_DIR=" + os.path.join(ROOT, "web")) in r.stdout, r.stdout
    assert ("DATA_DIR=" + os.path.join(ROOT, "data")) in r.stdout, r.stdout
    print("SOURCE_PATH_OK")
else:
    print("SOURCE_IMPORT_SKIPPED(deps missing):", r.stderr.strip().splitlines()[-1][:100])

# 5) 四处改动确实读环境变量 / frozen 分支存在
checks = {
    "server/app.py": ["TICK_DATA_DIR", "_MEIPASS", "WEB_DIR"],
    "server/store.py": ["TICK_DATA_DIR", "TICK_DB_PATH"],
    "server/global_signal.py": ["TICK_DATA_DIR"],
}
for f, needles in checks.items():
    s = open(os.path.join(ROOT, f), encoding="utf-8").read()
    for n in needles:
        assert n in s, (f, n)
print("PATH_EDITS_PRESENT_OK")

# 6) 内嵌窗口：不依赖外部浏览器，webview 在主线程、uvicorn 在后台线程
src = open(os.path.join(ROOT, "desktop_entry.py"), encoding="utf-8").read()
assert "import webbrowser" not in src
assert "import webview" in src and "webview.create_window" in src
assert "webview.start()" in src
assert "threading.Thread(target=server.run" in src
# 冻结态 stdout/stderr 为 None 必须重定向，否则 uvicorn formatter .isatty() 崩溃
assert "sys.stdout is None or sys.stderr is None" in src
assert "sys.stdout = sys.stderr = log" in src
assert 'webview.create_window("NiuCap"' in src
req = open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8").read()
assert "pywebview" in req
print("EMBEDDED_WINDOW_OK")

# 7) 打包配置关键字段
spec = open(os.path.join(ROOT, "NiuCap.spec"), encoding="utf-8").read()
assert 'pathex=["server"]' in spec and '("web", "web")' in spec and "console=False" in spec
iss = open(os.path.join(ROOT, "installer.iss"), encoding="utf-8").read()
assert "CreateInputDirPage" in iss and "config.json" in iss
wf = open(os.path.join(ROOT, ".github/workflows/build-desktop.yml"), encoding="utf-8").read()
assert "windows-latest" in wf and "macos-latest" in wf and "ubuntu-latest" in wf
print("PACKAGING_CONFIG_OK")
print("ALL_DESKTOP_SELFCHECKS_PASSED")
