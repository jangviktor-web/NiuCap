#!/usr/bin/env python3
"""NiuCap 一键点亮：云项目首次搭建时一条命令激活全部模块。

用法（项目根目录）：
    python3 scripts/one_click_activate.py            # 全流程（日线约15-25分钟）
    python3 scripts/one_click_activate.py --dry-run  # 只看计划不执行
    python3 scripts/one_click_activate.py --skip-bars
    python3 scripts/one_click_activate.py --base-url http://127.0.0.1:8899

流程（幂等，可重复跑；单步失败不中断，最后汇总）：
  1 补种子股票池 data/index_pools.json（仓库 desktop/shared/seed 自带）
  2 灌全市场日线（腾讯源，eltdx 不可达的云环境可用；库已够新自动跳过）
  3 国家队 ETF 份额/净值补齐（docs/fill_national_team.py）
  4 复盘历史恢复（docs/fill_review_history.py）
  5 生成当日温度/复盘缓存（westock 本地13维 + bullbear.save_daily + review.capture）
  6 自动更新中心自检（server/schedule_center.py，12 任务）
  7 全模块验收（本地库检查 + 可选 HTTP 接口巡检）
代码层点亮补丁（本地兜底/腾讯回落/调度中心）已合并进仓库，无需再打 patch。
"""
import argparse, json, os, shutil, sqlite3, subprocess, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []

def log(step, msg): print(f"[{step}] {msg}", flush=True)
def record(step, ok, detail=""):
    RESULTS.append((step, ok, detail)); log(step, ("PASS " if ok else "FAIL ") + detail)

def run(step, cmd, timeout=None):
    log(step, " ".join(cmd))
    try:
        r = subprocess.run(cmd, cwd=ROOT, timeout=timeout)
        return r.returncode == 0
    except Exception as e:
        log(step, f"异常: {e}"); return False

def bars_rows():
    db = os.path.join(ROOT, "data/tick.db")
    if not os.path.exists(db): return 0, 0
    try:
        c = sqlite3.connect(db)
        rows = c.execute("select count(*) from daily_bars").fetchone()[0]
        codes = c.execute("select count(distinct code) from daily_bars").fetchone()[0]
        return rows, codes
    except Exception:
        return 0, 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-bars", action="store_true")
    ap.add_argument("--force-bars", action="store_true")
    ap.add_argument("--base-url", default="http://127.0.0.1:8899")
    ap.add_argument("--no-http", action="store_true")
    a = ap.parse_args()
    py = sys.executable or "python3"
    if a.dry_run:
        print(__doc__); print("计划: 种子池 -> 日线(腾讯) -> 国家队 -> 复盘历史 -> 温度/复盘缓存 -> 调度自检 -> 验收")
        return 0
    os.chdir(ROOT); os.makedirs("data", exist_ok=True)
    t0 = time.time()

    # 1 种子股票池
    dst = "data/index_pools.json"
    if not os.path.exists(dst):
        src = "desktop/shared/seed/index_pools.json"
        if os.path.exists(src): shutil.copy(src, dst)
    record("1-种子池", os.path.exists(dst), dst)

    # 2 全市场日线（空库先建表，否则 sync_bars 覆盖率检查报 no such table）
    try:
        sys.path.insert(0, os.path.join(ROOT, "server"))
        import store; store.initialize()
    except Exception as e:
        log("2-日线", f"建表初始化跳过: {e}")
    rows, codes = bars_rows()
    if a.skip_bars:
        record("2-日线", True, f"按 --skip-bars 跳过（现有 rows={rows} codes={codes}，数据不全后续重跑补齐）")
    elif rows > 500000 and codes > 3000 and not a.force_bars:
        record("2-日线", True, f"库已充足 rows={rows} codes={codes}，跳过（--force-bars 可重拉）")
    else:
        ok = run("2-日线", [py, "scripts/sync_bars.py", "--scope", "all", "--count", "250",
                            "--source", "tencent", "--workers", "4"] + (["--force"] if a.force_bars else []))
        rows, codes = bars_rows()
        record("2-日线", ok and codes > 1000, f"rows={rows} codes={codes}")

    # 3 国家队 / 4 复盘历史
    record("3-国家队", run("3-国家队", [py, "-u", "docs/fill_national_team.py"], timeout=900))
    record("4-复盘历史", run("4-复盘历史", [py, "-u", "docs/fill_review_history.py"], timeout=900))

    # 5 温度/复盘缓存
    try:
        sys.path.insert(0, os.path.join(ROOT, "server"))
        import westock, bullbear, review
        ov = westock.market_overview()
        dims = len(ov.get("dims") or [])
        saved = bullbear.save_daily(ov)
        rec = review.capture(force=True)
        record("5-温度复盘", dims > 0, f"dims={dims} save_daily={saved} capture={bool(rec)} date={(rec or {}).get('date')}")
    except Exception as e:
        record("5-温度复盘", False, repr(e))

    # 6 调度中心自检
    record("6-自动更新", run("6-自动更新", [py, "server/schedule_center.py"], timeout=120))

    # 7 验收
    rows, codes = bars_rows()
    record("7-本地库", codes > 1000 or a.skip_bars, f"daily_bars rows={rows} codes={codes}")
    if not a.no_http:
        for name, path in [("health", "/api/health"), ("review-history", "/api/review/history?n=5")]:
            try:
                d = json.loads(urllib.request.urlopen(a.base_url + path, timeout=20).read())
                ok = (d.get("ok") is True and (d.get("market_count") or 0) > 0) if name == "health" else (isinstance(d, (dict, list)) and not (isinstance(d, dict) and "detail" in d))
                record(f"7-{name}", ok, str(d)[:120])
            except Exception as e:
                record(f"7-{name}", False, f"{path} {e}（服务未启动时可忽略，启动后重跑验收）")

    print("\n==== 一键点亮汇总（%.1f 分钟）====" % ((time.time() - t0) / 60))
    for s, ok, d in RESULTS: print(("PASS " if ok else "FAIL ") + s + " " + d)
    print("启动服务: python3 server/run.py  后台: 管理 -> 系统配置 -> 自动更新（12任务默认全开）")
    return 0 if all(ok for _, ok, _ in RESULTS) else 1

if __name__ == "__main__":
    sys.exit(main())
