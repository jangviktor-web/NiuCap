#!/usr/bin/env python3
"""NiuCap 部署引导程序 —— 小白一步一步装完。

用法（项目根目录）：
    python3 scripts/deploy_wizard.py            # 交互引导，每步按回车继续
    python3 scripts/deploy_wizard.py --yes      # 全自动（云项目/无人值守）
    python3 scripts/deploy_wizard.py --yes --skip-bars   # 跳过日线灌库（先看界面）
    python3 scripts/deploy_wizard.py --port 8899

共 7 步：环境检查 → 装依赖 → 种子股票池 → 一键点亮数据 → 启动服务 → 健康验收 → 完成指引。
每步失败都会给出大白话原因和下一步怎么办，不会静默退出。
"""
import argparse, json, os, shutil, subprocess, sys, time, urllib.request, webbrowser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE_DEPS = ["fastapi>=0.100", "uvicorn>=0.23", "requests>=2.28", "numpy>=1.24", "pandas>=1.5", "pymysql>=1.1.0", "akshare>=1.18"]

def banner(n, title):
    print(f"\n{'='*56}\n  第 {n}/7 步：{title}\n{'='*56}", flush=True)

def ask(auto, prompt="按回车继续（Ctrl+C 退出）"):
    if auto: return
    try: input(f"  {prompt} > ")
    except EOFError: pass

def run(cmd, timeout=None):
    print("  $", " ".join(cmd), flush=True)
    try:
        return subprocess.run(cmd, cwd=ROOT, timeout=timeout).returncode == 0
    except subprocess.TimeoutExpired:
        print(f"  ⏱ 超时（{timeout}s），重跑本步即可"); return False
    except Exception as e:
        print(f"  ⚠️ 执行异常：{e}"); return False

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="全自动，不等待回车")
    ap.add_argument("--skip-bars", action="store_true", help="跳过全市场日线灌库")
    ap.add_argument("--skip-deps", action="store_true")
    ap.add_argument("--skip-activate", action="store_true")
    ap.add_argument("--no-start", action="store_true", help="不启动服务（只装好）")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8899")))
    a = ap.parse_args()
    os.chdir(ROOT)
    print("🐂 NiuCap 牛来选股面板 · 部署引导\n   跟着走完 7 步，全部模块自动点亮。")

    banner(1, "检查运行环境")
    v = sys.version_info
    print(f"  Python {v.major}.{v.minor}.{v.micro}  项目目录 {ROOT}")
    if v < (3, 10):
        print("  ❌ 需要 Python 3.10 以上。请先装新版 Python：https://www.python.org/downloads/"); return 1
    print("  ✅ 环境合格"); ask(a.yes)

    banner(2, "安装依赖（只装必需的，约1-3分钟）")
    if a.skip_deps:
        print("  跳过（--skip-deps）")
    else:
        ok = run([sys.executable, "-m", "pip", "install", "--quiet"] + CORE_DEPS, timeout=900)
        if not ok:
            print("  可能是新系统 pip 保护（PEP 668），自动加 --break-system-packages 重试…")
            ok = run([sys.executable, "-m", "pip", "install", "--quiet", "--break-system-packages"] + CORE_DEPS, timeout=900)
        print("  ✅ 依赖装好" if ok else "  ⚠️ 依赖安装有失败，检查网络后重跑本引导即可（已装的不会重装）")
        print("  说明：eltdx/quantalib/pywebview 是可选增强，云环境装不上也不影响运行，已自动跳过。")
    ask(a.yes)

    banner(3, "准备种子股票池")
    os.makedirs("data", exist_ok=True)
    dst = "data/index_pools.json"
    if not os.path.exists(dst) and os.path.exists("desktop/shared/seed/index_pools.json"):
        shutil.copy("desktop/shared/seed/index_pools.json", dst)
    print("  ✅ 股票池就绪" if os.path.exists(dst) else "  ⚠️ 种子文件缺失，后续模块可能为空")
    ask(a.yes)

    banner(4, "一键点亮全部模块数据" + ("（跳过日线，约2-5分钟）" if a.skip_bars else "（含全市场日线，约15-30分钟，请耐心）"))
    if a.skip_activate:
        print("  跳过（--skip-activate）")
    else:
        cmd = [sys.executable, "scripts/one_click_activate.py", "--no-http"]
        if a.skip_bars: cmd.append("--skip-bars")
        ok = run(cmd)
        print("  ✅ 点亮完成" if ok else "  ⚠️ 有子项未通过，看上面汇总；修好网络后重跑本步即可（幂等）")
    ask(a.yes)

    banner(5, f"启动服务（端口 {a.port}）")
    proc = None
    if a.no_start:
        print(f"  跳过启动。手动启动：python3 server/run.py  然后打开 http://127.0.0.1:{a.port}")
    else:
        env = dict(os.environ, PORT=str(a.port))
        proc = subprocess.Popen([sys.executable, "server/run.py"], cwd=ROOT, env=env)
        print(f"  服务启动中（pid {proc.pid}）…")

    banner(6, "健康验收")
    healthy = False
    if not a.no_start:
        for i in range(40):
            if proc and proc.poll() is not None:
                print("  ❌ 服务启动失败（端口可能被占），换 --port 8900 重跑"); break
            try:
                d = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{a.port}/api/health", timeout=5).read())
                print(f"  health: ok={d.get('ok')} market_count={d.get('market_count')} loading={d.get('loading')}")
                if d.get("ok") and (d.get("market_count") or 0) > 0: healthy = True; break
            except Exception:
                pass
            time.sleep(3)
        print("  ✅ 服务正常" if healthy else "  ⚠️ 还没探活成功，可能在预热；等1分钟刷新页面看看")
    else:
        print("  未启动服务，跳过探活")

    banner(7, "完成！接下来")
    url = f"http://127.0.0.1:{a.port}"
    print(f"""  🌐 打开面板：{url}（云项目用平台给的分享链接）
  🔐 首次登录：admin / 123456，登录后立刻在后台改掉，默认密码不要留在公网。
  ⏰ 自动更新：后台管理 → 系统配置 → 自动更新，12 个任务默认全开（交易日自动跑）。
  📖 详细说明/故障排查：docs/DEPLOY_GUIDE.md 与 docs/workbuddy-first-deploy-activation.md
  🔁 以后更新代码后，重跑：python3 scripts/deploy_wizard.py --yes --skip-bars""")
    if healthy and not a.yes:
        try: webbrowser.open(url)
        except Exception: pass
    if proc and a.yes:
        print(f"\n  服务已后台启动（pid {proc.pid}），引导结束。停止：kill {proc.pid}")
    elif proc:
        print("\n  服务运行中，按 Ctrl+C 停止。")
        try: proc.wait()
        except KeyboardInterrupt: proc.terminate()
    return 0

if __name__ == "__main__":
    sys.exit(main())
