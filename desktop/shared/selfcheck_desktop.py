#!/usr/bin/env python3
"""桌面打包自检：不依赖 fastapi 等运行时库。

运行：python desktop/shared/selfcheck_desktop.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHARED = os.path.join(ROOT, "desktop", "shared")
WINDOWS = os.path.join(ROOT, "desktop", "windows")
LINUX = os.path.join(ROOT, "desktop", "linux")
MACOS = os.path.join(ROOT, "desktop", "macos")
sys.path.insert(0, SHARED)
sys.path.insert(1, ROOT)

import desktop_entry as de

# 0) 平台分目录：桌面专用文件不落在仓库根 / 在线应用目录
for d in (SHARED, WINDOWS, LINUX, MACOS):
    assert os.path.isdir(d), d
for old in ("desktop_entry.py", "NiuCap.spec", "installer.iss",
            os.path.join("docs", "logo.ico"), os.path.join("docs", "logo.icns")):
    assert not os.path.exists(os.path.join(ROOT, old)), old
assert os.path.isfile(os.path.join(LINUX, ".gitkeep"))
assert de.source_root() == ROOT
assert os.path.isdir(os.path.join(de.source_root(), "server"))
print("PLATFORM_DIRS_OK")

# 1) 端口选择：首选端口可用时返回首选，占用时返回系统分配端口
TEST_PORT = 17899
assert de.free_port(TEST_PORT) == TEST_PORT
s = socket.socket()
s.bind(("127.0.0.1", TEST_PORT))
try:
    p = de.free_port(TEST_PORT)
    assert p != TEST_PORT and p > 0, p
finally:
    s.close()

# 2) 参数解析：--server-only / --port，及环境变量别名
os.environ.pop("NIUCAP_SERVER_ONLY", None)
os.environ.pop("TICK_DATA_DIR", None)
assert de.parse_args([]) == (False, None)
assert de.parse_args(["--server-only", "--port", "9123"]) == (True, 9123)
assert de.parse_args(["--port=9001"]) == (False, 9001)
os.environ["NIUCAP_SERVER_ONLY"] = "1"
assert de.parse_args([])[0] is True
del os.environ["NIUCAP_SERVER_ONLY"]

# 3) data_dir 优先级：环境变量 > 用户 config（%APPDATA%）> exe 同目录旧 config > 默认
base = tempfile.mkdtemp()
user_dir = os.path.join(base, "user")
legacy_dir = os.path.join(base, "legacy")
os.makedirs(user_dir)
os.makedirs(legacy_dir)
orig_ucd, orig_cr = de.user_config_dir, de.config_root
de.user_config_dir = lambda: user_dir
de.config_root = lambda: legacy_dir
try:
    # 3a) 转义后的 Windows 路径 JSON 样例可正常解析
    sample = r'{"data_dir": "D:\\NiuCapData"}'
    assert json.loads(sample)["data_dir"] == r"D:\NiuCapData", json.loads(sample)
    # 3b) 旧 config 兜底
    with open(os.path.join(legacy_dir, "config.json"), "w", encoding="utf-8") as f:
        json.dump({"data_dir": os.path.join(base, "legacy_data")}, f)
    assert de.load_data_dir() == os.path.abspath(os.path.join(base, "legacy_data"))
    # 3c) 用户 config 优先于旧 config（带 UTF-8 BOM 也能读）
    user_data = os.path.join(base, "user_data")
    with open(os.path.join(user_dir, "config.json"), "w", encoding="utf-8-sig") as f:
        f.write('{"data_dir": "' + user_data.replace("\\", "\\\\") + '"}')
    assert de.load_data_dir() == os.path.abspath(user_data)
    # 3d) 环境变量最高优先级
    os.environ["TICK_DATA_DIR"] = os.path.join(base, "env_data")
    assert de.load_data_dir() == os.path.abspath(os.path.join(base, "env_data"))
    del os.environ["TICK_DATA_DIR"]
finally:
    de.user_config_dir, de.config_root = orig_ucd, orig_cr

# 4) 版本比较与当前版本读取
assert de._version_key("v1.2.0") == (1, 2, 0)
assert de._version_key("0.0.0-dev+abc") == (0, 0, 0)
assert de._version_key("1.10.0") > de._version_key("1.9.9")

# 5) 健康检查超时路径不抛异常
assert de.wait_ready(1, timeout=0.5) is False

# 6) 源码态：WEB_DIR 仍指项目 web/（依赖齐全时可直接 import app）
code = (
    'import os,sys;'
    'sys.path.insert(0,os.path.join(%r,"server"));'
    'os.environ["TICK_DB_PATH"]=":memory:";'
    'import app;'
    'print("WEB_DIR="+app.WEB_DIR);'
    'print("DATA_DIR="+app._DATA_DIR)'
) % ROOT
r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
if r.returncode == 0:
    assert ("WEB_DIR=" + os.path.join(ROOT, "web")) in r.stdout, r.stdout
    assert ("DATA_DIR=" + os.path.join(ROOT, "data")) in r.stdout, r.stdout
    print("SOURCE_PATH_OK")
else:
    print("SOURCE_IMPORT_SKIPPED(deps missing):", r.stderr.strip().splitlines()[-1][:100])

# 7) 路径改动确实读环境变量 / frozen 分支存在
checks = {
    "server/app.py": ["TICK_DATA_DIR", "_MEIPASS", "WEB_DIR", 'os.path.join(_root, "scripts")'],
    "server/store.py": ["TICK_DATA_DIR", "TICK_DB_PATH"],
    "server/global_signal.py": ["TICK_DATA_DIR"],
    "server/scheduler.py": ["_MEIPASS", "sync_bars"],
    "scripts/health_check.py": ["TICK_DATA_DIR", "STATE_DIR"],
    "scripts/sync_bars.py": ["TICK_DATA_DIR", "CACHE_PATH"],
}
for f, needles in checks.items():
    s = open(os.path.join(ROOT, f), encoding="utf-8").read()
    for n in needles:
        assert n in s, (f, n)
print("PATH_EDITS_PRESENT_OK")

# 8) 内嵌窗口 + 纯服务模式 + 崩溃修复
src = open(os.path.join(SHARED, "desktop_entry.py"), encoding="utf-8").read()
assert "--server-only" in src and "server_only" in src
assert "import webview" in src and "webview.create_window" in src
assert "webview.start(_post_start" in src
assert "BOOT_HTML" in src and "BootApi" in src and "_boot_watch" in src
assert "html=BOOT_HTML" in src  # 引导页先于主界面加载
assert "NIUCAP_DESKTOP_ADMIN" in src
assert "threading.Thread(target=server.run" in src
assert "sys.stdout is None or sys.stderr is None" in src
assert "sys.stdout = sys.stderr = log" in src
assert "webview.create_window(" in src and '"NiuCap"' in src
assert "webbrowser.open" in src            # 仅更新提示链接，非自动弹浏览器
assert "MUTEX_NAME" in src
assert 'NO_PROXY' in src and 'HTTP_PROXY' in src  # 桌面清代理，防失效代理卡死行情
assert "print(f\"[桌面] 监听地址" in src or "监听地址" in src
req = open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8").read()
assert "pywebview" in req
print("LAUNCHER_CONFIG_OK")

# 9) 打包配置关键字段
spec = open(os.path.join(SHARED, "NiuCap.spec"), encoding="utf-8").read()
for needle in ['pathex=[_repo("server")]', '(_repo("web"), "web")', "console=False",
               "upx=False", "excludes", "health_check.py",
               "sync_bars.py", "version=_VERSION_INFO", "pymysql"]:
    assert needle in spec, needle
iss = open(os.path.join(WINDOWS, "installer.iss"), encoding="utf-8-sig").read()
for needle in ["CreateInputDirPage", "StringChangeEx", "{userappdata}", "config.json",
               "PrepareToInstall", "IsWebView2Installed", "CloseApplications=yes",
               "AppMutex=NiuCap.SingleInstance.Mutex", "chinesesimplified",
               "MB_DEFBUTTON2", "OutputBaseFilename=NiuCap-Setup-{#MyFileVersion}",
               "IconFilename", "ie4uinit.exe", "OutputDir=..\\..\\Output",
               'Source: "..\\..\\dist\\NiuCap\\*"', "SetupIconFile=logo.ico",
               "InfoBeforeFile=DESKTOP-NOTICE.txt"]:
    assert needle in iss, needle
wf = open(os.path.join(ROOT, ".github", "workflows", "build-desktop.yml"), encoding="utf-8").read()
for needle in ["--server-only", "windows-2022", "macos-26", "ubuntu-22.04",
               "timeout-minutes", "concurrency", "requirements-lock.txt",
               "if-no-files-found: error", "SHA256SUMS.txt", "NiuCap-Windows-portable-",
               "DMyAppVersion", "actions/checkout@", "desktop/shared/gen_build_version.py",
               "desktop/shared/NiuCap.spec", "desktop/windows/installer.iss",
               "desktop/macos/logo.icns"]:
    assert needle in wf, needle
lock = open(os.path.join(ROOT, "requirements-lock.txt"), encoding="utf-8").read()
assert "pyinstaller==6." in lock and "pywebview==" in lock
assert os.path.isfile(os.path.join(MACOS, "logo.icns"))
assert os.path.isfile(os.path.join(WINDOWS, "logo.ico"))
assert "BUNDLE(" in spec and "logo.icns" in spec
assert os.path.isfile(os.path.join(WINDOWS, "ChineseSimplified.isl"))
assert os.path.isfile(os.path.join(SHARED, "gen_build_version.py"))
# 10) 桌面默认管理员模式（仅 desktop_entry 设环境变量，网页版默认不启用）
assert "NIUCAP_DESKTOP_ADMIN" in src
assert "ensure_seed_data" in src
app_src = open(os.path.join(ROOT, "server", "app.py"), encoding="utf-8").read()
for needle in ["NIUCAP_DESKTOP_ADMIN", "_desktop_admin_mode", "_desktop_admin_user"]:
    assert needle in app_src, needle
store_src = open(os.path.join(ROOT, "server", "store.py"), encoding="utf-8").read()
assert "def get_user_by_username" in store_src
assert "def upsert_bars_many" in store_src
assert "while self.loading" in app_src  # MARKET.ensure 等待预热完成，避免首页拿到空榜
assert "_bootstrap_bars_if_needed" in app_src and "upsert_bars_many" in app_src
spec_src = open(os.path.join(SHARED, "NiuCap.spec"), encoding="utf-8").read()
for needle in ["collect_all", "eltdx._native", "index_pools.json"]:
    assert needle in spec_src, needle
ds_src = open(os.path.join(ROOT, "server", "datasource.py"), encoding="utf-8").read()
for needle in ["TICK_DATA_DIR", "all_a_shares"]:
    assert needle in ds_src, needle
seed_pool = json.load(open(os.path.join(SHARED, "seed", "index_pools.json"), encoding="utf-8"))
assert set(seed_pool) == {"000300", "000905", "000852", "932000"}
assert sum(len(v["codes"]) for v in seed_pool.values()) == 3800
print("DESKTOP_ADMIN_AND_SEED_OK")
print("PACKAGING_CONFIG_OK")
print("ALL_DESKTOP_SELFCHECKS_PASSED")
