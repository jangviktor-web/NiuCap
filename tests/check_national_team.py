# -*- coding: utf-8 -*-
"""国家队 ETF 申赎追踪回归：后端算法 + 端点 + 前端渲染 + 主题切换。"""
import sys, os, json, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

BASE = "http://127.0.0.1:8899"
RESULT = []

def ok(cond, msg, extra=""):
    RESULT.append((bool(cond), msg, extra))
    print(("  OK  " if cond else " FAIL ") + msg + ((" | " + str(extra)[:120]) if extra and not cond else ""))

def get(path):
    with urllib.request.urlopen(BASE + path, timeout=60) as r:
        return json.load(r)

# ---------- 后端 ----------
import national_team as nt
sh = nt._load(nt.SHARES_PATH, {"shares": {}}).get("shares") or {}
ok(len(sh) > 200, f"B1 份额种子缓存 {len(sh)} 交易日")
nav = nt._load(nt.NAV_PATH, {})
ok(len(nav) >= 30, f"B2 净值覆盖 {len(nav)} 只")
ok(len(nt.TARGETS) == 35 and len(nt.BASE23) == 23, "B3 篮子 35 只 / 汇金基础 23 只")
ok(len({c for c, _, _, _ in nt.TARGETS}) == 35, "B4 标的代码无重复")

# 刷新守卫回归（2026-12-11 死锁 bug：meta.last_date>=have 永远跳过）
from datetime import datetime as _dt
ok(nt._expected_date({}, _dt(2026, 12, 11)) == "20261210", "B4.1 周五应有数据日=周四")
ok(nt._expected_date({}, _dt(2026, 12, 14)) == "20261211", "B4.2 周一应有数据日=上周五")
ok(nt._expected_date({"trade_days": {"days": ["20261209", "20261210", "20261211"]}},
                     _dt(2026, 12, 11)) == "20261210", "B4.3 交易日历口径应有数据日")
ok(nt.in_window(_dt(2026, 12, 11, 8, 30)), "B4.4 早盘窗口内")
ok(nt.in_window(_dt(2026, 12, 11, 16, 37)), "B4.5 16 点兜底区间内（非精确分钟）")
ok(nt.in_window(_dt(2026, 12, 11, 23, 5)), "B4.6 23 点兜底区间内")
ok(not nt.in_window(_dt(2026, 12, 11, 12, 0)), "B4.7 窗口外不刷")

d = nt.board(force=True)
ok(d.get("ok") is True, "B5 看板计算成功", d.get("error"))
if d.get("ok"):
    ok(len(d["etfs"]) == 35, f"B6 分品种 35 行（{len(d['etfs'])}）")
    ok(len(d["cats"]) >= 10, f"B7 分类归集 {len(d['cats'])} 类")
    ok(len(d["hot_dates"]) == 10, f"B8 明细矩阵 10 列")
    ok(set(d["kpis"]) == {"today", "week", "month", "halfyear", "year", "ytd"}, "B9 六项 KPI 齐全")
    ok(any(abs(v) > 0.01 for v in d["kpis"].values()), "B10 KPI 有真实数值（非全零）",
       d["kpis"])
    ok(all(k in d["kline"] for k in d["kline_names"]), f"B11 K线 {len(d['kline_names'])} 类齐全")
    ok(sum(1 for x in d["kline"]["中证全指"] if x) > 200, "B12 中证全指 K 线有效点 >200")
    ok("篮子≠汇金实际持仓" in d["disclaimer"], "B13 免责口径标注在")
    ok(all(len(r["cells"]) == 10 for r in d["matrix"]), "B14 逐日明细每行 10 格")

# ---------- 端点 ----------
try:
    st = get("/api/national_team/status")
    ok(st.get("ok") and st.get("days") > 200, f"B15 status 端点（{st.get('days')} 日）")
    bd = get("/api/national_team/board")
    ok(bd.get("ok") and bd.get("asof"), f"B16 board 端点（{bd.get('asof')}）")
except Exception as e:
    ok(False, "B15/B16 端点可达", str(e))

# ---------- 前端 ----------
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, executable_path="/usr/bin/chromium",
                               args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1440, "height": 1000})
        jserrs = []
        pg.on("pageerror", lambda e: jserrs.append(str(e)))
        pg.goto(BASE + "/", wait_until="domcontentloaded", timeout=30000)
        pg.wait_for_timeout(2500)
        ok(pg.evaluate("()=>!!document.querySelector('.tabs [data-tab=\"natteam\"]')"),
           "F1 导航按钮在")
        ok(pg.evaluate("()=>!!document.getElementById('tab-natteam')"), "F2 tab 容器在")
        pg.evaluate("()=>{var b=document.querySelector('.tabs [data-tab=\"natteam\"]');if(b)b.click();}")
        pg.wait_for_timeout(22000)
        txt = pg.evaluate("()=>document.getElementById('tab-natteam').innerText")
        ok("净买入" in txt and "沪深300" in txt, "F3 KPI 与分类已渲染")
        ok("篮子 ≠ 汇金实际持仓" in txt or "篮子≠汇金实际持仓" in txt, "F4 页面免责标注在")
        for cid in ("ntBars", "ntMv", "ntKline"):
            ok(pg.evaluate("id=>{var e=document.getElementById(id);return !!(e&&e.querySelector('canvas'));}", cid),
               f"F5 {cid} 图表 canvas 在")
        ok(pg.evaluate("()=>document.querySelectorAll('#tab-natteam tbody tr').length") > 80,
           "F6 四张表格行齐全")
        # ECharts 实色而非 CSS 变量（柱子）
        col = pg.evaluate("""()=>{var c=echarts.getInstanceByDom(document.getElementById('ntBars'));
             var d=c.getOption().series[0].data.find(x=>x.value>0);return d.itemStyle.color;}""")
        ok(str(col).startswith("#"), f"F7 柱状用实色（{col}）")
        # 主题切换自适应
        pg.evaluate("()=>{document.documentElement.dataset.theme='dark';redrawChartsForTheme();}")
        pg.wait_for_timeout(1200)
        dc = pg.evaluate("""()=>{var c=echarts.getInstanceByDom(document.getElementById('ntBars'));
             var d=c.getOption().series[0].data.find(x=>x.value>0);return d.itemStyle.color;}""")
        ok(dc != col, f"F8 夜间模式图表换色（{col}→{dc}）")
        pg.evaluate("()=>{document.documentElement.dataset.theme='light';redrawChartsForTheme();}")
        pg.wait_for_timeout(1000)
        ok(not jserrs, "F9 无 JS 报错", jserrs[:3])
        br.close()
except Exception as e:
    ok(False, "F 前端测试执行", str(e))

n_ok = sum(1 for c, _, _ in RESULT if c)
print(f"\n结果：{n_ok}/{len(RESULT)} PASS")
sys.exit(0 if n_ok == len(RESULT) else 1)
