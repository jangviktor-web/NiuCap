#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0 批次 B 自测：连板回退 / 温度宽度一致 / 复盘历史 / 快讯北京时间"""
import time, json, os, re
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8899/"
OUT = "/workspace/tick-stock-panel/shots/p0"
os.makedirs(OUT, exist_ok=True)
results = []
def rec(n, ok, d=""):
    results.append((n, ok, d)); print(("✅" if ok else "❌"), n, d)

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width":1440,"height":900}, timezone_id="UTC")
    page = ctx.new_page()
    page.goto(BASE, wait_until="networkidle")
    time.sleep(3)

    # 1. 温度 vs 宽度 数字一致
    temp_up = page.locator("#tempUpVal").inner_text()
    temp_down = page.locator("#tempDownVal").inner_text()
    temp_flat = page.locator("#tempFlatTxt").inner_text()
    temp_lu = page.locator("#tempLimUpVal").inner_text()
    temp_ld = page.locator("#tempLimDownVal").inner_text()
    breadth_txt = page.locator("#breadthBody").inner_text()
    rec("温度卡 涨跌/涨停读数", True, f"{temp_up}/{temp_down} {temp_flat} 涨停{temp_lu}/跌停{temp_ld}")
    m = re.search(r"涨 (\d+)\s*/\s*跌 (\d+).*?平 (\d+)", breadth_txt)
    m2 = re.search(r"涨停 (\d+)\s*/\s*跌停 (\d+)", breadth_txt)
    if m and m2:
        same = (m.group(1)==temp_up and m.group(2)==temp_down and m.group(3)==temp_flat.split('·')[0].replace('平盘','').strip()
                and m2.group(1)==temp_lu and m2.group(2)==temp_ld)
        rec("温度卡与宽度卡同源同数", same, f"宽度 {m.groups()} / 涨停{m2.groups()}")
    else:
        rec("温度卡与宽度卡同源同数", False, "宽度卡解析失败: " + breadth_txt[:120])
    page.screenshot(path=f"{OUT}/widget-temp-breadth.png")

    # 2. 连板
    page.evaluate("switchTab('limitup')")
    time.sleep(30)
    lu = page.locator("#tab-limitup").inner_text()
    rec("连板：非交易日回退标注", ("最近交易日 2026-12-11" in lu) or ("最近交易日" in lu), lu[:80].replace("\n"," "))
    rec("连板：不再整页空白", len(page.locator(".lu-item").all()) > 10, f"items={len(page.locator('.lu-item').all())}")
    page.screenshot(path=f"{OUT}/widget-limitup-fallback.png")

    # 3. 复盘历史
    page.evaluate("switchTab('rvhist')")
    time.sleep(5)
    rh = page.locator("#tab-rvhist").inner_text()
    rec("复盘历史：无 12-05", "12-05" not in rh)
    rec("复盘历史：无 12-06", "12-06" not in rh)
    page.screenshot(path=f"{OUT}/widget-rvhist.png")

    # 4. 快讯时间
    page.evaluate("switchTab('news')")
    time.sleep(3)
    nm = page.locator("#newsMeta").inner_text()
    rec("快讯页眉标注北京时间", "北京时间" in nm, nm[:60])
    # 与 UTC 对比：页眉小时应 = UTC+8
    m = re.search(r"(\d{2}):(\d{2}) 北京时间", nm)
    if m:
        import datetime
        now_utc = datetime.datetime.utcnow()
        bj_h = (now_utc.hour + 8) % 24
        rec("页眉小时=UTC+8", abs(int(m.group(1)) - bj_h) <= 1, f"页眉{m.group(1)} 期望{bj_h}")
    page.screenshot(path=f"{OUT}/widget-news-time.png")

    # 5. 国家队回归
    page.evaluate("switchTab('natteam')")
    time.sleep(10)
    nt = page.locator("#tab-natteam").inner_text()
    rec("国家队页正常", "国家队" in nt and "2026" in nt, nt[:60].replace("\n"," "))
    page.screenshot(path=f"{OUT}/widget-natteam-b.png")

    ctx.close(); b.close()

print("\n===== 汇总 =====")
fails=[r for r in results if not r[1]]
print(f"{len(results)-len(fails)}/{len(results)} 通过")
