#!/usr/bin/env python3
"""NiuCap 桌面启动器 —— PyInstaller 入口。

用法：
  python desktop_entry.py                 桌面窗口模式（pywebview 内嵌 WebView）
  python desktop_entry.py --server-only   纯后端 HTTP 模式（不开窗口、不 import pywebview）
  --port N                                指定端口，默认 8899（被占用时系统分配空闲端口）

数据目录优先级：TICK_DATA_DIR 环境变量 > %APPDATA%\\NiuCap\\config.json >
exe 同目录 config.json（兼容旧版安装器）> 平台默认目录。
"""
import json
import os
import socket
import sys
import threading
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PORT = 8899
UPDATE_API = "https://api.github.com/repos/jangviktor-web/NiuCap/releases/latest"
MUTEX_NAME = "NiuCap.SingleInstance.Mutex"
_win_mutex_handle = None


def resource_root() -> str:
    """冻结态资源在 sys._MEIPASS，源码态就是脚本所在目录。"""
    return getattr(sys, "_MEIPASS", None) or HERE


def source_root() -> str:
    """源码态仓库根：desktop/shared -> 仓库根。"""
    return os.path.dirname(os.path.dirname(HERE))


def config_root() -> str:
    """旧版安装器把 config.json 放在 exe 同目录；保留兼容读取。"""
    return os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else HERE


def user_base_dir() -> str:
    """各平台用户数据根（Windows 与 Inno Setup 的 {userappdata} 一致）。"""
    if sys.platform == "win32":
        return os.environ.get("APPDATA") or os.path.expanduser("~")
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    return os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")


def user_config_dir() -> str:
    """config.json 所在目录：Windows=%APPDATA%\\NiuCap（新版安装器写入位置）。"""
    if sys.platform.startswith("linux"):
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        return os.path.join(base, "NiuCap")
    return os.path.join(user_base_dir(), "NiuCap")


def config_candidates():
    """按优先级返回 config.json 候选路径。"""
    return [
        os.path.join(user_config_dir(), "config.json"),  # 新版安装器写入位置
        os.path.join(config_root(), "config.json"),      # 旧版安装器：exe 同目录
    ]


def _read_config_data_dir() -> str:
    for path in config_candidates():
        if not os.path.isfile(path):
            continue
        try:
            # utf-8-sig 兼容 Windows 安装器写出的 UTF-8 BOM
            with open(path, "r", encoding="utf-8-sig") as f:
                d = json.load(f).get("data_dir")
            if isinstance(d, str) and d.strip():
                return os.path.abspath(os.path.expanduser(d.strip()))
        except (OSError, ValueError):
            continue
    return ""


def default_data_dir() -> str:
    return os.path.join(user_base_dir(), "NiuCap")


def ensure_seed_data(data_dir: str) -> None:
    """首次运行把随包携带的 index_pools.json 种子复制到数据目录。

    仓库 data/ 不入库；缺少它 pool_rows 返回空，市场列表 / 连板 / 复盘全空。
    """
    dst = os.path.join(data_dir, "index_pools.json")
    if os.path.isfile(dst):
        return
    src = os.path.join(resource_root(), "seed", "index_pools.json")
    if os.path.isfile(src):
        try:
            import shutil
            os.makedirs(data_dir, exist_ok=True)
            shutil.copyfile(src, dst)
            print(f"[桌面] 已写入股票池种子：{dst}", flush=True)
        except OSError as e:
            print(f"[桌面] 写入股票池种子失败：{e}", flush=True)


def load_data_dir() -> str:
    """优先级：环境变量 > %APPDATA%\\NiuCap\\config.json > exe 同目录旧 config > 平台默认。"""
    env = os.environ.get("TICK_DATA_DIR")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return _read_config_data_dir() or default_data_dir()


def parse_args(argv):
    """返回 (server_only, port)；port 为 None 表示自动选择。"""
    server_only = os.environ.get("NIUCAP_SERVER_ONLY", "").strip().lower() in ("1", "true", "yes", "on")
    port = None
    args = list(argv)
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--server-only":
            server_only = True
        elif a == "--port" and i + 1 < len(args):
            port = int(args[i + 1])
            i += 1
        elif a.startswith("--port="):
            port = int(a.split("=", 1)[1])
        i += 1
    return server_only, port


def free_port(preferred: int = DEFAULT_PORT) -> int:
    """优先用首选端口，被占用则让系统分配空闲端口。"""
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]


def acquire_win_mutex() -> bool:
    """Windows 命名互斥体：供安装器 AppMutex 识别运行中的实例，也防多开。"""
    global _win_mutex_handle
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        h = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if not h:
            return True  # 创建失败不阻塞启动，文件锁兜底
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            return False
        _win_mutex_handle = h
        return True
    except Exception:
        return True


def single_instance_lock():
    """文件锁 + Windows 命名互斥体：第二实例直接退出，避免抢端口。"""
    import atexit
    if not acquire_win_mutex():
        print("[桌面] 已有实例在运行，退出。", flush=True)
        sys.exit(0)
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
        print("[桌面] 已有实例在运行，退出。", flush=True)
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


def current_version() -> str:
    """构建时注入的版本（version.txt 随包），源码态回退环境变量/开发标记。"""
    env = (os.environ.get("NIUCAP_VERSION") or "").strip()
    if env:
        return env
    candidates = [os.path.join(resource_root(), "version.txt")]
    if not getattr(sys, "frozen", False):
        candidates.append(os.path.join(source_root(), "build", "version.txt"))
    for path in candidates:
        try:
            with open(path, "r", encoding="utf-8") as f:
                v = f.read().strip()
            if v:
                return v
        except OSError:
            continue
    return "0.0.0-dev"


def _version_key(v: str):
    core = v.strip().lstrip("vV").split("+", 1)[0].split("-", 1)[0]
    parts = []
    for p in core.split(".")[:3]:
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _release_latest(timeout=3.0):
    import urllib.request
    req = urllib.request.Request(
        UPDATE_API,
        headers={"User-Agent": "NiuCap-Desktop", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    tag = (data.get("tag_name") or "").strip()
    url = (data.get("html_url") or "").strip()
    if tag and url:
        return tag, url
    return None


def _update_worker(window):
    """窗口启动后的后台检查：超时 3s，失败静默，不阻塞启动。"""
    try:
        rel = _release_latest(timeout=3.0)
        if not rel:
            return
        tag, release_url = rel
        if _version_key(tag) <= _version_key(current_version()):
            return
        for _ in range(20):
            try:
                if window.evaluate_js("document.readyState === 'complete'"):
                    break
            except Exception:
                pass
            time.sleep(0.5)
        js = (
            "(function(){"
            "if(document.getElementById('niucap-update-banner'))return;"
            "var d=document.createElement('div');d.id='niucap-update-banner';"
            "d.style.cssText='position:fixed;right:16px;bottom:16px;z-index:2147483647;"
            "background:#1f2937;color:#fff;padding:10px 14px;border-radius:8px;"
            "font:13px/1.6 sans-serif;box-shadow:0 4px 12px rgba(0,0,0,.3)';"
            "d.appendChild(document.createTextNode('发现新版本 '));"
            "var b=document.createElement('b');b.textContent=" + json.dumps(tag) + ";d.appendChild(b);"
            "d.appendChild(document.createTextNode(' · '));"
            "var a=document.createElement('a');a.href='#';a.textContent='下载';a.style.color='#93c5fd';"
            "a.addEventListener('click',function(e){e.preventDefault();"
            "var u=" + json.dumps(release_url) + ";"
            "if(window.pywebview&&window.pywebview.api&&window.pywebview.api.open_external){"
            "window.pywebview.api.open_external(u);}else{window.open(u,'_blank');}});"
            "d.appendChild(a);document.body.appendChild(d);"
            "})()"
        )
        window.evaluate_js(js)
    except Exception:
        return


def readiness(port: int) -> dict:
    """轮询后端，返回启动引导页需要的数据就绪状态。"""
    import urllib.request
    out = {"market": 0, "bootstrap": "idle", "done": 0, "total": 0,
           "ready": False, "server": False}
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return out
    out["server"] = True
    out["market"] = int(d.get("market_count") or 0)
    b = d.get("bootstrap") or {}
    out["bootstrap"] = b.get("state") or "idle"
    out["done"] = int(b.get("done") or 0)
    out["total"] = int(b.get("total") or 0)
    # 行情快照就绪 + 日线同步结束（done/failed/idle）即可进主界面；
    # failed 不阻塞——用户可在后台手动重试，面板其余功能照常可用。
    out["ready"] = out["market"] > 0 and out["bootstrap"] != "running"
    return out


class BootApi:
    """引导页桥接：轮询就绪状态；用户可点跳过直接进主界面。"""

    def __init__(self, window, port):
        self.window = window
        self.port = port

    def status(self):
        return readiness(self.port)

    def enter(self):
        target = f"http://127.0.0.1:{self.port}"
        try:
            self.window.load_url(target)
        except Exception:
            pass
        return True

    def open_external(self, url):
        """主界面更新提示的下载链接桥接（沿用 DesktopApi.open_external 语义）。"""
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            try:
                webbrowser.open(url)
                return True
            except Exception:
                return False
        return False


def _boot_watch(window, port):
    """数据就绪后自动切到主界面；同时后台查更新。"""
    deadline = time.time() + 600
    while time.time() < deadline:
        if readiness(port)["ready"]:
            window.load_url(f"http://127.0.0.1:{port}")
            _update_worker(window)
            return
        time.sleep(1)
    # 超时也放行，避免卡在引导页
    window.load_url(f"http://127.0.0.1:{port}")


def _post_start(window, port):
    threading.Thread(target=_boot_watch, args=(window, port), daemon=True).start()


BOOT_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box}body{margin:0;height:100vh;display:flex;align-items:center;
justify-content:center;font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
background:linear-gradient(135deg,#f5f8ff,#eef3fb);color:#1f2937}
.card{width:440px;padding:36px 40px;background:#fff;border-radius:18px;
box-shadow:0 12px 40px rgba(30,64,120,.10)}
h1{margin:0 0 6px;font-size:22px}.sub{color:#6b7280;font-size:13px;margin-bottom:26px}
.step{display:flex;align-items:center;gap:10px;margin:14px 0;font-size:14px}
.dot{width:10px;height:10px;border-radius:50%;background:#d1d5db;flex:none}
.dot.on{background:#16a34a}.dot.wait{background:#f59e0b;animation:pulse 1.2s infinite}
@keyframes pulse{50%{opacity:.4}}
.bar{height:6px;background:#eef2f7;border-radius:6px;overflow:hidden;margin-top:22px}
.bar>i{display:block;height:100%;width:0;background:#2563eb;transition:width .3s}
.msg{margin-top:12px;font-size:12px;color:#6b7280;min-height:18px}
button{margin-top:22px;padding:9px 18px;border:0;border-radius:9px;background:#eef2f7;
color:#374151;font-size:13px;cursor:pointer}button:hover{background:#e2e8f0}
</style></head><body><div class="card">
<h1>牛来选股面板</h1><div class="sub">正在准备本地数据，请稍候…</div>
<div class="step"><span class="dot wait" id="d1"></span>启动本地服务</div>
<div class="step"><span class="dot" id="d2"></span>拉取全市场行情快照（约 25 秒）</div>
<div class="step"><span class="dot" id="d3"></span>首次运行时同步历史日线（约 2 分钟，仅一次）</div>
<div class="bar"><i id="bar"></i></div><div class="msg" id="msg">连接本地服务中…</div>
<button onclick="pywebview.api.enter()">跳过等待，直接进入</button>
</div><script>
function setDot(id,cls){document.getElementById(id).className='dot '+cls}
function tick(){
  pywebview.api.status().then(function(s){
    setDot('d1',s.server?'on':'wait');
    setDot('d2',s.market>0?'on':'wait');
    setDot('d3',s.bootstrap==='running'?'wait':(s.bootstrap==='idle'?'':'on'));
    var pct=s.server?10:0;if(s.market>0)pct+=40;
    if(s.total>0)pct+=Math.round(50*s.done/s.total);else if(s.bootstrap!=='running')pct+=50;
    document.getElementById('bar').style.width=pct+'%';
    var m='';
    if(!s.server)m='连接本地服务中…';
    else if(s.market===0)m='拉取全市场行情快照…';
    else if(s.bootstrap==='running')m='同步历史日线 '+s.done+' / '+s.total+' …';
    else m='数据就绪，正在进入面板…';
    document.getElementById('msg').textContent=m;
    if(!s.ready)setTimeout(tick,1200);
  }).catch(function(){setTimeout(tick,2000)});
}
tick();
</script></body></html>"""


def main():
    server_only, port_arg = parse_args(sys.argv[1:])
    # 桌面端行情走国内公开源直连：若系统环境残留失效代理（如 127.0.0.1:7890），
    # requests 会继承它，导致腾讯批量行情每批等满 12s 超时、预热一直卡在 loading。
    # 仅影响当前进程，不改用户系统设置。
    for _k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(_k, None)
    os.environ["NO_PROXY"] = "*"

    data_dir = load_data_dir()
    os.makedirs(data_dir, exist_ok=True)
    ensure_seed_data(data_dir)
    os.environ["TICK_DATA_DIR"] = data_dir
    # 桌面版本机自用：默认管理员模式（免注册/免登录，自动绑定 admin）。
    # 仅 desktop_entry 设置此变量；网页 / 云端部署不设，鉴权行为完全不变。
    os.environ.setdefault("NIUCAP_DESKTOP_ADMIN", "1")

    # ponytail: 冻结态 console=False 时 stdout/stderr 是 None，uvicorn 的
    # 默认 formatter 调 .isatty() 会崩。在起服务前指向数据目录的真实文件。
    if sys.stdout is None or sys.stderr is None:
        log = open(os.path.join(data_dir, "desktop.log"), "a", encoding="utf-8")
        sys.stdout = sys.stderr = log

    single_instance_lock()
    port = port_arg if port_arg is not None else free_port()
    url = f"http://127.0.0.1:{port}"

    # 后端模块按裸名导入（app.py 用 `import datasource as ds` 等），
    # 需把模块所在目录放进 sys.path。源码态在 <仓库根>/server，
    # 冻结态 PyInstaller 把 server/*.py 平铺到 _MEIPASS 根。
    if getattr(sys, "frozen", False):
        server_dir = resource_root()
    else:
        server_dir = os.path.join(source_root(), "server")
    sys.path.insert(0, server_dir)
    os.chdir(sys.path[0])  # 部分模块用相对路径读内置数据，cwd 对齐模块目录

    import uvicorn
    from app import app

    print(f"[桌面] 数据目录：{data_dir}", flush=True)
    print(f"[桌面] 监听地址：{url}", flush=True)

    config = uvicorn.Config(app, host="127.0.0.1", port=port,
                            log_level="warning", access_log=False)
    server = uvicorn.Server(config)

    if server_only:
        # 纯后端模式：主线程常驻起服务，不 import pywebview、不开窗口
        server.run()
        return

    # uvicorn 放后台线程；webview 必须在主线程启动（macOS Cocoa 硬性要求）
    threading.Thread(target=server.run, daemon=True).start()
    wait_ready(port)  # 最多等 30s；超时也开窗，页面会显示连接失败

    import webview
    # ponytail: 纯 ASCII 标题，Windows WebView2 传中文 title 会编码错乱
    boot = BootApi(None, port)
    window = webview.create_window(
        "NiuCap", html=BOOT_HTML, width=900, height=560, min_size=(760, 480),
        js_api=boot,
    )
    boot.window = window
    webview.start(_post_start, (window, port))  # 阻塞直到窗口关闭
    server.should_exit = True
    print("[桌面] 已停止。", flush=True)


if __name__ == "__main__":
    main()
