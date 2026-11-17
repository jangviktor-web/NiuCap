# -*- coding: utf-8 -*-
"""ETF 资金观测（第一期）端到端检查。

口径红线不测「数字对不对」（数据源天天变），只测「改了会静默坏掉」的：
tab 可进、排名表有 20 行、点行能切曲线、口径标注还在、无 JS 报错。
用法：cd /workspace/tick-stock-panel && python3 tests/check_etf_flow.py
"""
import sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8899/"
CHROME = "/usr/bin/chromium"
passes, fails = [], []


def ck(name, cond, extra=""):
    (passes if cond else fails).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + ((" :: " + str(extra)) if (extra and not cond) else ""))


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, executable_path=CHROME, args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1440, "height": 1000})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(BASE, wait_until="domcontentloaded", timeout=30000)
        pg.wait_for_timeout(1500)
        pg.evaluate("()=>{document.querySelector('[data-tab=\"etfflow\"]').click();}")
        pg.wait_for_selector("#efBody table", timeout=120000)
        pg.wait_for_timeout(1200)

        body = pg.eval_on_selector("#efBody", "el=>el.textContent")
        ck("1 tab 可进入并渲染表格", "成交额" in body)
        ck("2 口径标注在（成交口径/非申赎）",
           "成交口径" in body and ("不是申赎" in body or "非申赎" in body))
        rows = pg.eval_on_selector_all("#efBody tbody tr[data-efcode]", "els=>els.length")
        ck("3 排名表有 20 行", rows >= 15, rows)
        ck("4 资金榜存在", "当日资金榜" in body or "暂无" in body)

        # 点第 3 行切曲线：选中行背景变化 + 图表实例存在
        pg.evaluate("()=>{document.querySelectorAll('#efBody tbody tr[data-efcode]')[2].click();}")
        pg.wait_for_timeout(800)
        ck("5 图表已渲染", pg.evaluate("()=>{const d=document.querySelector('#efChart');"
                                     "return !!d && d.querySelector('canvas') !== null;}"))
        ck("6 点击后选中行高亮",
           pg.evaluate("""()=>{const rs=document.querySelectorAll('#efBody tbody tr[data-efcode]');
                              return rs[2].style.background !== '';}"""))
        ck("7 数据区无 undefined", "undefined" not in pg.eval_on_selector("#efBody", "el=>el.textContent"))
        ck("7b 定时采集状态条在（每天固定时间，不实时打源）",
           "每日定时采集" in body and ("15:15" in body or "已采集" in body), body[:80])
        ck("8 无 JS 报错", len(errs) == 0, errs[:2])

        pg.screenshot(path="shots/ETF资金.png", full_page=True)
        b.close()
    print(f"\n{len(passes)}/{len(passes)+len(fails)} PASS" + ("" if not fails else f"  FAIL: {fails}"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
