#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0 批次 D 自测：手机头部 / 宽表横滚 / URL hash / 玻璃 / 错误格式化"""
import time, os, re, json
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8899/"
OUT = "/workspace/tick-stock-panel/shots/p0"
os.makedirs(OUT, exist_ok=True)
results=[]
def rec(n, ok, d=""):
    results.append((n,ok,d)); print(("✅" if ok else "❌"), n, d)

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width":390,"height":844}, is_mobile=True, has_touch=True,
                        timezone_id="UTC")
    page = ctx.new_page()
    errs=[]
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(BASE, wait_until="load")
    time.sleep(2)

    hh = page.evaluate("Math.round(document.querySelector('header').getBoundingClientRect().height)")
    rec("手机粘性头 ≤96px", hh <= 96, f"{hh}px")
    page.screenshot(path=f"{OUT}/mobile-header.png")

    # hash 深链
    page.goto(BASE + "#natteam", wait_until="load")
    time.sleep(4)
    on = page.evaluate("document.querySelector('.tabs button.on')?.dataset.tab")
    rec("深链 #natteam 直达国家队", on == "natteam", f"active={on}")
    rec("hash 保持不变", page.evaluate("location.hash") == "#natteam", page.evaluate("location.hash"))
    page.screenshot(path=f"{OUT}/mobile-natteam-hash.png")

    # 切 tab 改 hash
    page.evaluate("switchTab('bullbear')")
    time.sleep(1)
    rec("切 tab 同步 hash", page.evaluate("location.hash") == "#bullbear", page.evaluate("location.hash"))

    # 宽表横滚：牛熊速查
    time.sleep(6)
    wide = page.evaluate("""() => {
      var bad=[], ok=0, tbls=document.querySelectorAll('#tab-bullbear table');
      tbls.forEach(function(t){
        var w=t.closest('.tblw');
        if(!w) { bad.push(t.className||'no-class'); return; }
        if(t.scrollWidth>w.clientWidth+4){ ok++; if(!w._hint) bad.push('hint-missing'); }
      });
      return {tables:tbls.length, wrapped:ok, bad:bad.slice(0,5)};
    }""")
    rec("牛熊速查宽表有横滚容器", wide["tables"]>0 and not wide["bad"], str(wide))
    hints = page.locator("#tab-bullbear .swipe-hint.on").count()
    rec("溢出表有「左右滑动」提示", hints > 0, f"hints={hints}")
    page.screenshot(path=f"{OUT}/mobile-bullbear-table.png")

    # 错误格式化：直接调用 api() 触发 422
    msg = page.evaluate("""async () => {
      try{ await api('/api/grid/backtest', {method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({code:'sh600519', days:30, step:-5})}); return 'no-error'; }
      catch(e){ return e.message; }
    }""")
    rec("422 错误为中文可读（无 [object Object]）",
        ("[object" not in msg) and (msg != "no-error"), str(msg)[:100])

    # 玻璃主题（手机）
    page.evaluate("try{localStorage.setItem('npTheme','glass')}catch(e){}")
    page.reload(wait_until="load"); time.sleep(2)
    th = page.evaluate("document.documentElement.dataset.theme")
    rec("手机玻璃主题可用", th == "glass", th)
    page.screenshot(path=f"{OUT}/mobile-glass.png")

    # 页面 JS 错误
    rec("无未捕获 JS 异常", len(errs) == 0, str(errs[:2]))

    ctx.close(); b.close()

print("\n===== 汇总 =====")
fails=[r for r in results if not r[1]]
print(f"{len(results)-len(fails)}/{len(results)} 通过")
