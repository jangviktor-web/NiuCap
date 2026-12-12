#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0 批次 A 自测：未登录门控 + 选股锁标 + 无 401 预请求"""
import json, sys, time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8899/"
OUT = "/workspace/tick-stock-panel/shots/p0"
import os
os.makedirs(OUT, exist_ok=True)

results = []
def rec(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("✅" if ok else "❌"), name, detail)

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width":1440,"height":900})
    page = ctx.new_page()
    console_401 = []
    reqs = []
    page.on("console", lambda m: console_401.append(m.text) if ("401" in m.text or "Failed to load" in m.text) else None)
    page.on("request", lambda r: reqs.append(r.url))
    bad_resp=[]
    page.on("response", lambda r: bad_resp.append((r.status, r.url)) if r.status>=400 else None)
    page.goto(BASE, wait_until="networkidle")
    time.sleep(1.5)

    # 1. 自选页
    page.evaluate("switchTab('watch')")
    time.sleep(1.0)
    gate_watch = page.locator("#gate-watch .ppg h3").inner_text() if page.locator("#gate-watch .ppg h3").count() else ""
    rec("自选：整页登录提示", "需要登录" in gate_watch, gate_watch)
    rec("自选：无加入自选按钮可见", not page.locator("#wtAdd").is_visible())
    rec("自选：无分组数据可见", not page.locator("#wtFolders").is_visible())
    page.screenshot(path=f"{OUT}/widget-watch-gate.png")

    # 2. 监控
    page.evaluate("switchTab('alerts')")
    time.sleep(0.8)
    gate_alt = page.locator("#gate-alerts .ppg h3").inner_text() if page.locator("#gate-alerts .ppg h3").count() else ""
    rec("监控：整页登录提示", "需要登录" in gate_alt, gate_alt)
    rec("监控：无新建规则按钮可见", not page.locator("text=+ 新建规则").first.is_visible())
    page.screenshot(path=f"{OUT}/widget-alerts-gate.png")

    # 3. 历史选股
    page.evaluate("switchTab('history')")
    time.sleep(0.8)
    gate_hist = page.locator("#gate-history .ppg h3").inner_text() if page.locator("#gate-history .ppg h3").count() else ""
    rec("历史选股：整页登录提示", "需要登录" in gate_hist, gate_hist)
    rec("历史选股：无筛选/记录可见", not page.locator("#histFilter").is_visible())
    page.screenshot(path=f"{OUT}/widget-history-gate.png")

    # 4. 选股锁标
    page.evaluate("switchTab('screen')")
    time.sleep(1.0)
    badge = page.locator('.tabs button[data-tab="screen"] .lockbadge').count()
    hint = page.locator("#tab-screen .lockhint").count()
    disabled = page.locator("#f_pe_min").is_disabled()
    rec("条件选股：tab 🔒 徽标", badge == 1, f"badge={badge}")
    rec("条件选股：置顶说明", hint == 1)
    rec("条件选股：表单 disabled", disabled)
    page.screenshot(path=f"{OUT}/widget-screen-lock.png")

    # 5. 控制台 401 / fields 预请求
    fields_req = [u for u in reqs if "/api/screen/fields" in u]
    rec("首页未预请求 /api/screen/fields", len(fields_req) == 0, f"count={len(fields_req)}")
    bad = [t for t in console_401 if "401" in t]
    rec("无 401 控制台报错", len(bad) == 0, f"{bad[:3]}")
    rec("无 4xx 请求", all(x[0]!=401 for x in bad_resp), str([x for x in bad_resp if x[0]==401][:5]))

    # 6. 国家队回归
    page.evaluate("switchTab('natteam')")
    time.sleep(2.0)
    body = page.locator("#tab-natteam").inner_text()
    rec("国家队页可打开", "国家队" in body)
    page.screenshot(path=f"{OUT}/widget-natteam.png", full_page=False)

    ctx.close()

    # 手机
    ctx2 = b.new_context(viewport={"width":390,"height":844}, is_mobile=True, has_touch=True)
    pg = ctx2.new_page()
    pg.goto(BASE, wait_until="networkidle")
    time.sleep(1.0)
    pg.evaluate("switchTab('watch')")
    time.sleep(0.4)
    pg.screenshot(path=f"{OUT}/mobile-home.png")
    ctx2.close()
    b.close()

print("\n===== 汇总 =====")
fails = [r for r in results if not r[1]]
print(f"{len(results)-len(fails)}/{len(results)} 通过")
sys.exit(1 if fails else 0)
