#!/usr/bin/env python3
"""NiuCap 桌面启动器 —— PyInstaller 入口。

把 Web 服务包装成"双击即用"的桌面程序：
  1. 读 exe 同目录 config.json 的 data_dir，设 TICK_DATA_DIR（SQLite 等落用户可写位置）
  2. 选一个空闲端口，起 uvicorn（仅绑 127.0.0.1）
  3. 用系统内嵌 WebView 开原生窗口直接显示面板（不打开外部浏览器）
  4. 关窗即停服务；单实例锁避免重复启动

pywebview 用各平台系统自带的 WebView：Windows=Edge WebView2 / macOS=WKWebView / Linux=WebKitGTK。
前端资源与后端同进程，窗口关闭即退出，不依赖外部浏览器。
源码态也能直接跑：python desktop_entry.py。
"""
import json
import os
import socket
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PORT = 8899


def resource_root() -> str:
    """冻结态资源在 sys._MEIPASS，源码态就是脚本所在目录。"""
    return getattr(sys, "_MEIPASS", None) or HERE


def config_root() -> str:
    """config.json 随 exe 放在安装目录，不在 _MEIPASS 里。"""
    return os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else HERE


def load_data_dir() -> str:
    """优先级：环境变量 > config.json > 平台默认目录。"""
    if os.environ.get("TICK_DATA_DIR"):
        return os.environ["TICK_DATA_DIR"]
    cfg = os.path.join(config_root(), "config.json")
    if os.path.isfile(cfg):
        try:
            with open(cfg, "r", encoding="utf-8") as f:
                d = json.load(f).get("data_dir")
            if d:
                return os.path.abspath(os.path.expanduser(d))
        except (OSError, ValueError):
            pass
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "NiuCap")


def free_port(preferred: int = DEFAULT_PORT) -> int:
    """优先用首选端口，被占用则让系统分配空闲端口。"""
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]


def single_instance_lock():
    """进程级文件锁：第二实例启动时直接退出，避免抢端口。"""
    import atexit
    lock_path = os.path.join(load_data_dir(), ".niucap.lock")
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    try:
        if sys.platform == "win32":
            import msvcrt
            f = open(lock_path, "w")
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            f = open(lock_path, "w")
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("[桌面] 已有实例在运行，退出。")
        sys.exit(0)
    atexit.register(lambda: f.close())
    return f


def wait_ready(port: int, timeout: float = 30.0) -> bool:
    """轮询 /api/health，等后端起来再显示窗口。"""
    import urllib.request
    url = f"http://127.0.0.1:{port}/api/health"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.3)
    return False


def main():
    data_dir = load_data_dir()
    os.makedirs(data_dir, exist_ok=True)
    os.environ["TICK_DATA_DIR"] = data_dir
    os.environ.setdefault("TICK_AUTH_REQ_SCREEN", "0")  # 桌面本机自用，默认免登录

    # ponytail: 冻结态 console=False 时 stdout/stderr 是 None，uvicorn 的
    # 默认 formatter 调 .isatty() 会崩（截图里的 AttributeError）。
    # 在起服务前指向用户数据目录的真实文件，顺带留下排障日志。
    if sys.stdout is None or sys.stderr is None:
        log = open(os.path.join(data_dir, "desktop.log"), "a", encoding="utf-8")
        sys.stdout = sys.stderr = log

    single_instance_lock()
    port = free_port()
    url = f"http://127.0.0.1:{port}"

    # 后端模块按裸名导入（app.py 用 `import datasource as ds` 等），
    # 需把模块所在目录放进 sys.path。源码态在 <root>/server，
    # 冻结态 PyInstaller 把 server/*.py 平铺到 _MEIPASS 根。
    root = resource_root()
    server_dir = os.path.join(root, "server")
    sys.path.insert(0, server_dir if os.path.isdir(server_dir) else root)
    os.chdir(sys.path[0])  # 部分模块用相对路径读内置数据，cwd 对齐模块目录

    import uvicorn
    from app import app

    print(f"[桌面] 数据目录：{data_dir}")
    print(f"[桌面] 服务地址：{url}")

    # uvicorn 放后台线程；webview 必须在主线程启动（macOS Cocoa 硬性要求）
    config = uvicorn.Config(app, host="127.0.0.1", port=port,
                            log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()

    wait_ready(port)  # 最多等 30s；超时也开窗，页面会显示连接失败

    import webview
    # ponytail: 纯 ASCII 标题，Windows WebView2 传中文 title 会编码错乱
    webview.create_window("NiuCap", url,
                          width=1360, height=860, min_size=(980, 640))
    webview.start()   # 阻塞直到窗口关闭
    server.should_exit = True
    print("[桌面] 已停止。")


if __name__ == "__main__":
    main()
