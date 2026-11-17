#!/usr/bin/env python3.11
"""视觉打磨回归：数字层级 / 主题令牌行悬停 / sticky 焦点不被遮。

运行: python3.11 tests/check_visual_polish.py
"""
import sys
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8899/"
fails = []


def ok(cond, msg):
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        fails.append(msg)


with sync_playwright() as p:
    br = p.chromium.launch(headless=True, executable_path="/usr/bin/chromium",
                           args=["--no-sandbox"])
    pg = br.new_page(viewport={"width": 1280, "height": 900})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL, wait_until="domcontentloaded", timeout=30000)
    pg.wait_for_selector("tbody tr", timeout=60000)

    m = pg.evaluate("""() => ({
      pv: parseFloat(getComputedStyle(document.querySelector('.idx .pv')).fontSize),
      h2: parseFloat(getComputedStyle(document.querySelector('.card-h h2')).fontSize),
      scrollPad: parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop)
    })""")
    ok(m["pv"] >= 18, f"指数主读数放大到 >=18px（实际 {m['pv']}px）")
    ok(m["h2"] >= 16, f"卡片标题放大到 >=16px（实际 {m['h2']}px）")
    ok(m["scrollPad"] >= 80, f"sticky 顶栏留出滚动偏移（实际 {m['scrollPad']}px）")

    # 行悬停两种主题都必须解析到 --line2，不能出现白天硬编码色在暗底上闪白
    for theme in ("light", "dark"):
        pg.evaluate("t => { document.documentElement.dataset.theme=t; localStorage.setItem('npTheme',t); }", theme)
        pg.wait_for_timeout(200)
        pg.hover("tbody tr")
        pg.wait_for_timeout(150)
        got = pg.evaluate("""() => {
          const tr=document.querySelector('tbody tr');
          const s=document.createElement('span');
          s.style.background='var(--line2)'; document.body.appendChild(s);
          const exp=getComputedStyle(s).backgroundColor; s.remove();
          return [getComputedStyle(tr).backgroundColor, exp];
        }""")
        ok(got[0] == got[1], f"{theme} 行悬停走 --line2（实际 {got[0]} / 期望 {got[1]}）")

    ok(not errs, f"无 JS 报错（{len(errs)}）")
    br.close()

print(f"\n{len(fails)} 项失败" if fails else "\n全部通过")
sys.exit(1 if fails else 0)
