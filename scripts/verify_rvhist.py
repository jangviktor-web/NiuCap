"""复盘历史页重做验收：统计条/热力图/趋势/筛选/卡片/详情 + 三主题 + 手机。

用法：python3 scripts/verify_rvhist.py [--batch 2|3|4]
产出：shots/rvh/*.png + stdout JSON
"""
import asyncio
import json
import os
import sys

from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8899"
OUT = "shots/rvh"

BATCH = 2
for i, a in enumerate(sys.argv):
    if a == "--batch" and i + 1 < len(sys.argv):
        BATCH = int(sys.argv[i + 1])

PROBE = r"""() => {
  const q = s => document.querySelector(s);
  const n = s => document.querySelectorAll(s).length;
  const txt = s => { const e = q(s); return e ? e.innerText.replace(/\s+/g, ' ').trim() : null; };
  const cells = [...document.querySelectorAll('.rvh-cell')].map(e => ({
    d: e.dataset.date, ext: e.dataset.ext, t: e.className, txt: e.innerText.replace(/\s+/g, ' ')
  }));
  const cards = [...document.querySelectorAll('.rvh-card')].map(e => ({
    d: e.dataset.date, txt: e.innerText.replace(/\s+/g, ' ').slice(0, 160)
  }));
  return {
    kpiN: n('.rvh-kpi'),
    kpi: [...document.querySelectorAll('.rvh-kpi')].map(e => e.innerText.replace(/\s+/g, ' ')),
    cellN: cells.length,
    cells: cells,
    cardN: cards.length,
    cards: cards,
    hasChart: !!q('#rvhChart canvas'),
    chartH: q('#rvhChart') ? Math.round(q('#rvhChart').getBoundingClientRect().height) : 0,
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    drawerOpen: !!q('.rvh-drawer.open'),
    drawerText: q('.rvh-drawer.open') ? q('.rvh-drawer.open').innerText.replace(/\s+/g, ' ').slice(0, 400) : null,
    meta: txt('#rvhMeta'),
  };
}"""


async def main():
    os.makedirs(OUT, exist_ok=True)
    res = {"batch": BATCH}
    errs = []

    async with async_playwright() as p:
        b = await p.chromium.launch()

        # ---------- 桌面 · 白天 ----------
        ctx = await b.new_context(viewport={"width": 1440, "height": 900})
        await ctx.add_init_script(
            "try{localStorage.setItem('npTheme','light');localStorage.setItem('npSide','full')}catch(e){}")
        pg = await ctx.new_page()
        pg.on("pageerror", lambda e: errs.append("PAGE " + str(e)[:200]))
        pg.on("console", lambda m: errs.append("CONSOLE " + m.text[:200]) if m.type == "error" else None)
        await pg.goto(BASE + "/#rvhist", wait_until="domcontentloaded")
        await pg.wait_for_timeout(4500)
        d = await pg.evaluate(PROBE)
        res["desktop"] = {k: v for k, v in d.items() if k not in ("cells", "cards")}
        res["desktop"]["cells_ext"] = [c["d"] for c in d["cells"] if c["ext"] == "1"]
        res["desktop"]["cell_sample"] = d["cells"][:3] + d["cells"][-3:]
        res["desktop"]["card_sample"] = d["cards"][:2]
        await pg.screenshot(path=f"{OUT}/d1-overview.png", full_page=(BATCH >= 3))

        # 热力图点格子 11-27
        if BATCH >= 2:
            cell = pg.locator('.rvh-cell[data-date="2026-11-27"]')
            if await cell.count():
                await pg.evaluate("""()=>{const e=document.querySelector('.rvh-cell[data-date=\"2026-11-27\"]');if(e)e.click();}""")
                await pg.wait_for_timeout(1200)
                res["click_cell"] = await pg.evaluate(PROBE)
                res["click_cell"].pop("cells", None)
                res["click_cell"].pop("cards", None)
                await pg.screenshot(path=f"{OUT}/d2-after-cell-click.png")

        if BATCH >= 3:
            # 抽屉可能还开着（上一步点格子打开的），先关掉再做筛选
            if await pg.evaluate("()=>!!document.querySelector('.rvh-drawer.open')"):
                await pg.evaluate("()=>{const x=document.getElementById('rvhDClose');if(x)x.click();}")
                await pg.wait_for_timeout(500)
            # 筛选：只看极端日
            await pg.check("#rvhExt")
            await pg.wait_for_timeout(400)
            r = await pg.evaluate("()=>[...document.querySelectorAll('.rvh-card')].map(e=>e.dataset.date)")
            res["filter_extreme"] = r
            await pg.screenshot(path=f"{OUT}/d3-filter-extreme.png")
            await pg.uncheck("#rvhExt")
            # 搜索「消费」
            await pg.fill("#rvhQ", "消费")
            await pg.wait_for_timeout(500)
            res["filter_q"] = await pg.evaluate("()=>[...document.querySelectorAll('.rvh-card')].map(e=>e.dataset.date)")
            await pg.fill("#rvhQ", "")
            # 排序：涨停数
            await pg.select_option("#rvhSort", "ul")
            await pg.wait_for_timeout(400)
            res["sort_ul_top3"] = await pg.evaluate(
                "()=>[...document.querySelectorAll('.rvh-card .dt')].slice(0,3).map(e=>e.innerText.split('\\n')[0])")
            await pg.select_option("#rvhSort", "date")
            await pg.wait_for_timeout(300)

        if BATCH >= 4:
            await pg.evaluate("""()=>{const e=document.querySelector('.rvh-card[data-date=\"2026-12-11\"]');if(e)e.scrollIntoView({block:'center'});if(e)e.click();}""")
            await pg.wait_for_timeout(1500)
            res["drawer"] = await pg.evaluate(PROBE)
            res["drawer"].pop("cells", None)
            res["drawer"].pop("cards", None)
            await pg.screenshot(path=f"{OUT}/d4-drawer.png")
            # 抽屉内切换日期
            # 日期列表是横向/纵向滚动容器，直接用 JS 触发 click（等同用户点击该项）
            await pg.evaluate("""()=>{const e=document.querySelector('.rvh-dlist-item[data-date="2026-11-27"]');if(e)e.click();}""")
            if True:
                await pg.wait_for_timeout(1600)
                res["drawer_switch"] = await pg.evaluate(
                    "()=>({txt:document.querySelector('.rvh-drawer.open').innerText.replace(/\\s+/g,' ').slice(0,200),scroll:window.scrollY})")
                await pg.screenshot(path=f"{OUT}/d5-drawer-1127.png")

        # ---------- 三主题 ----------
        # 走真实的切主题路径（toggleTheme 三态循环 light→dark→glass→light），
        # 这样才会触发 redrawChartsForTheme —— 直接改 attribute 测不到重绘问题
        for th in ("dark", "glass"):
            # 最多点 2 次（light→dark→glass），且每次点完必须回读确认，避免循环过头
            for _ in range(2):
                cur = await pg.evaluate("()=>document.documentElement.dataset.theme")
                if cur == th:
                    break
                await pg.evaluate("()=>toggleTheme()")
                await pg.wait_for_timeout(800)
            got = await pg.evaluate("()=>document.documentElement.dataset.theme")
            if got != th:
                raise RuntimeError(f"切主题失败：期望 {th} 实得 {got}")
            await pg.wait_for_timeout(900)
            res.setdefault("theme_probe", {})[th] = await pg.evaluate(
                "()=>({theme:document.documentElement.dataset.theme,"
                "hasCanvas:!!document.querySelector('#rvhChart canvas'),"
                "cells:[...document.querySelectorAll('.rvh-cell')].filter(e=>e.className.indexOf('nc')>=0).length})")
            await pg.screenshot(path=f"{OUT}/t-{th}.png")
        for _ in range(2):
            cur = await pg.evaluate("()=>document.documentElement.dataset.theme")
            if cur == "light":
                break
            await pg.evaluate("()=>toggleTheme()")
            await pg.wait_for_timeout(700)
        await ctx.close()

        # ---------- 手机 ----------
        m = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                device_scale_factor=2)
        await m.add_init_script("try{localStorage.setItem('npTheme','light')}catch(e){}")
        mp = await m.new_page()
        mp.on("pageerror", lambda e: errs.append("M-PAGE " + str(e)[:200]))
        mp.on("console", lambda e: errs.append("M-CONSOLE " + e.text[:200]) if e.type == "error" else None)
        await mp.goto(BASE + "/#rvhist", wait_until="domcontentloaded")
        await mp.wait_for_timeout(4500)
        md = await mp.evaluate(PROBE)
        res["mobile"] = {k: v for k, v in md.items() if k not in ("cells", "cards")}
        res["mobile"]["cols"] = await mp.evaluate(
            "()=>getComputedStyle(document.querySelector('.rvh-cal-grid')).gridTemplateColumns.split(' ').length")
        res["mobile"]["tap_ok"] = await mp.evaluate("""()=>{
          const bad=[];
          document.querySelectorAll('.rvh-cell, .rvh-card, .rvh-filter button, .rvh-filter select').forEach(e=>{
            const r=e.getBoundingClientRect(); if(r.width<44||r.height<44) bad.push(e.className.slice(0,24)+':'+Math.round(r.width)+'x'+Math.round(r.height));
          });
          return bad.slice(0,8);
        }""")
        await mp.screenshot(path=f"{OUT}/m1-overview.png", full_page=(BATCH >= 3))
        if BATCH >= 4:
            await mp.evaluate("()=>{const e=document.querySelector('.rvh-card');if(e)e.click();}")
            await mp.wait_for_timeout(1500)
            res["m_drawer"] = await mp.evaluate(PROBE)
            res["m_drawer"].pop("cells", None)
            res["m_drawer"].pop("cards", None)
            await mp.screenshot(path=f"{OUT}/m2-drawer.png")
        await m.close()
        await b.close()

    res["errors"] = errs
    print(json.dumps(res, ensure_ascii=False, indent=1))


asyncio.run(main())
