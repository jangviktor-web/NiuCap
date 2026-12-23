#!/usr/bin/env python3
"""牛来选股面板 · 服务守护 + 每日巡检（2026-12-21）

背景：沙箱在活动间隔会被平台回收重启（PID 1 变为新沙箱的 docker-init），
之前 nohup 的 watchdog 与 run.py 会一起消失，需要重新拉起。本脚本：
  1. 把 scripts/service_daemon.sh 注册进沙箱 supervisord（写 conf 到其 include 目录），
     让守护进程由 supervisord 托管（挂了自动重启，沙箱内 init 跑 supervisord reload 即生效）；
  2. 若 supervisord 不可用，退化为直接拉起守护脚本；
  3. 探测当前服务与线上地址，打印状态。

用法：python3 scripts/service_daemon.py [--status]
"""
import os, re, subprocess, sys, json, time, shutil, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SH = os.path.join(ROOT, "scripts", "service_daemon.sh")
SD = os.environ.get("IDE_EDITOR_SERVER_DIR", "/.PlnPyKFp4CRfFtgC1")
SD_CONF = os.path.join(SD, "supervisord-conf", "supervisord.conf")
SD_RUN = SD + "_run"            # 运行中的 supervisord 的 include 目录 = <IDE_EDITOR_SERVER_DIR>_run/supervisord-conf
CONF_DIR = os.path.join(SD_RUN, "supervisord-conf")
CONF_FILE = os.path.join(CONF_DIR, "niucap-daemon.conf")
PROGRAM = "niucap-daemon"

CONF = f"""[program:{PROGRAM}]
command=/bin/bash {SH}
autostart=true
autorestart=true
startsecs=2
stopsignal=TERM
stopwaitsecs=5
stdout_logfile=/tmp/niucap_daemon_supervisor.log
redirect_stderr=true
"""


def _clean(s):
    return re.sub(r"\x1b\[[0-9;]*m", "", s or "")


def supervisorctl(*args):
    try:
        r = subprocess.run([os.path.join(SD, "bin", "supervisord"),
                            "-c", SD_CONF, "ctl", *args],
                           capture_output=True, text=True, timeout=20)
        return r.returncode, _clean((r.stdout + r.stderr).strip())
    except Exception as e:
        return -1, str(e)


def ensure_supervisor():
    """写 conf 到 supervisord include 目录并 reload；返回是否成功。"""
    try:
        if not os.path.isdir(CONF_DIR):
            return False, f"include 目录不存在: {CONF_DIR}"
        if not os.path.isfile(os.path.join(SD, "bin", "supervisord")):
            return False, "找不到 supervisord"
        with open(CONF_FILE, "w") as f:
            f.write(CONF)
        _, st0 = supervisorctl("status", PROGRAM)
        if "running" not in st0.lower():
            rc, out = supervisorctl("reload")      # 该版本 ctl 只有 reload（重新读 conf）
            for _ in range(8):                     # reload 后进程 Starting→Running 有 1~2s 过渡
                time.sleep(0.6)
                _, st0 = supervisorctl("status", PROGRAM)
                if "running" in st0.lower():
                    break
        ok = "running" in st0.lower()
        return ok, f"status={st0.strip()!r}"
    except Exception as e:
        return False, str(e)


def fallback_start():
    """supervisord 不可用时直接起守护脚本（setsid 脱离终端）。"""
    try:
        subprocess.Popen(["/bin/bash", SH], start_new_session=True,
                         stdout=open(os.devnull, "w"), stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, cwd=ROOT)
        return True
    except Exception:
        return False


def probe(url, timeout=40):
    try:
        t0 = time.time()
        with urllib.request.urlopen(url, timeout=timeout) as r:
            body = r.read(4096)
            return {"ok": r.status == 200, "status": r.status,
                    "elapsed": round(time.time() - t0, 2)}
    except Exception as e:
        return {"ok": False, "status": 0, "error": f"{type(e).__name__}: {e}"}


def main():
    status_only = "--status" in sys.argv
    if not status_only:
        ok, detail = ensure_supervisor()
        print(f"[daemon] supervisord 托管: {'OK' if ok else 'FAIL'} · {detail}")
        if not ok:
            started = fallback_start()
            print(f"[daemon] 退化直接拉起守护脚本: {started}")
    # 刚拉起/冷启时服务还没就绪：短暂轮询后再报状态（最多约 45s）
    local = {"ok": False}
    for _ in range(9):
        local = probe("http://127.0.0.1:8899/", timeout=6)
        if local.get("ok"):
            break
        time.sleep(4)
    # 线上地址用轻量 /api/health 探测（首页 1MB 冷启动时可能慢到 9s+）
    site = os.environ.get("TICK_SITE_URL", "https://ab1dde4ffb5e275c5.app.workbuddy.host/").rstrip("/")
    _uf = os.path.join(ROOT, "data", "site_url")
    if "TICK_SITE_URL" not in os.environ and os.path.isfile(_uf):
        try:
            _u = open(_uf, encoding="utf-8").read().strip()
            if _u:
                site = _u.rstrip("/")
        except Exception:
            pass
    from urllib.parse import urlsplit, urlunsplit
    _sp = urlsplit(site)
    health_url = urlunsplit((_sp.scheme, _sp.netloc, _sp.path.rstrip("/") + "/api/health", _sp.query, ""))
    online = probe(health_url, timeout=30)
    logp = os.path.join(ROOT, "data", "service_daemon.log")
    last = ""
    if os.path.exists(logp):
        last = open(logp).read().strip().splitlines()[-1] if open(logp).read().strip() else ""
    print(json.dumps({"local": local, "online": online, "last_log": last}, ensure_ascii=False))


if __name__ == "__main__":
    main()
