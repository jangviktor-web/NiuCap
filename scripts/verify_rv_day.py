#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日复盘页验收：渲染/数据/降级/失败重试/三主题/手机。

用法：python3 scripts/verify_rv_day.py
需要服务已在 127.0.0.1:8899 运行。截图输出 shots/rv/。
"""
import asyncio
import json
import os
import sys

from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8899"
OUT = "shots/rv"
os.makedirs(OUT, exist_ok=True)


async def probe(pg):
    return await pg.evaluate("""() => {
      const q = s => [...document.querySelectorAll(s)];
      const txt = s => (document.querySelector(s) || {}).innerText || '';
      const tap = [...document.querySelectorAll('button,a,summary,.rv-btn')]
        .filter(e => { const r = e.getBoundingClientRect();
                       return r.width > 0 && r.height > 0 && r.height < 44; })
        .map(e => e.tagName + ':' + Math.round(e.getBoundingClientRect().height));
      return {
        kpis: q('.rv-kpi').length,
        secs: q('.rv-sec').length,
        openSecs: q('.rv-sec[open]').length,
        cards: q('.rv-card').length,
        watch: q('.rv-wrow').length,
        badge: txt('.rv-badge'),
        alert: txt('.rv-alert.on'),
        temp: txt('.rv-temp'),
        pos: txt('.rv-pos'),
        fail: !!document.querySelector('.rv-fail'),
        cmpRows: q('.rv-tbl tbody tr').length,
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        kpiScroll: (q('.rv-kpis')[0] || {}).scrollWidth || 0,
        kpiClient: (q('.rv-kpis')[0] || {}).clientWidth || 0,
        smallTap: tap.slice(0, 6),
      };
    }""")


async def main():
    res = {"batch": "rv-day", "errors": []}
    async with async_playwright() as p:
        b = await p.chromium.launch()
        # ---------------- 桌面 ----------------
        ctx = await b.new_context(viewport={"width": 1440, "height": 950})
        await ctx.add_init_script(
            "try{localStorage.setItem('npTheme','light');localStorage.setItem('npSide','full')}catch(e){}")
        pg = await ctx.new_page()
        pg.on("pageerror", lambda e: res["errors"].append("PAGE:" + str(e)[:180]))
        pg.on("console", lambda m: res["errors"].append("C:" + m.text[:180]) if m.type == "error" else None)
        await pg.goto(BASE + "/#review", wait_until="domcontentloaded")
        await pg.wait_for_timeout(3200)
        res["desktop"] = await probe(pg)

        # 数据核对（12-14）
        res["data"] = await pg.evaluate("""() => {
          const d = window.rvState && window.rvState.data;
          if (!d) return null;
          const m = {}; (d.compare.metrics || []).forEach(x => m[x.key] = x.value);
          return {date: d.date, status: d.status.state, temp: d.temp.status,
                  temp_value: d.temp.value, latest: d.temp.latest && d.temp.latest.date,
                  pos_source: d.pos.source, pos_short: d.pos.short,
                  up: m.up, down: m.down, flat: m.flat, up_limit: m.up_limit,
                  down_limit: m.down_limit, amount: m.amount, max_height: m.max_height};
        }""")

        # 分享图
        try:
            async with pg.expect_download(timeout=15000) as dl:
                await pg.click(".rv-btn.primary")
            d = await dl.value
            fn = d.suggested_filename
            await d.save_as(f"/tmp/{fn}")
            res["share"] = {"file": fn, "bytes": os.path.getsize(f"/tmp/{fn}")}
        except Exception as e:
            res["share"] = {"error": str(e)[:120]}

        # 三主题
        res["themes"] = {}
        for th in ("dark", "glass"):
            for _ in range(2):
                cur = await pg.evaluate("()=>document.documentElement.dataset.theme")
                if cur == th:
                    break
                await pg.evaluate("()=>toggleTheme()")
                await pg.wait_for_timeout(700)
            await pg.wait_for_timeout(500)
            got = await pg.evaluate("()=>document.documentElement.dataset.theme")
            await pg.screenshot(path=f"{OUT}/t-{th}.png")
            res["themes"][th] = {"theme": got, **{k: (await probe(pg))[k] for k in ("overflow", "kpis", "secs")}}
        for _ in range(2):
            if await pg.evaluate("()=>document.documentElement.dataset.theme") == "light":
                break
            await pg.evaluate("()=>toggleTheme()")
            await pg.wait_for_timeout(600)

        # 生成中：拦截接口，返回真实数据的 generating 版本
        real = await pg.evaluate("()=>window.rvState.data")
        gen = json.loads(json.dumps(real))
        gen["status"] = {"state": "generating", "label": "生成中", "cache_date": "2026-12-11",
                         "generated_at": None, "stale": True,
                         "note": "当日日线仍在同步（约 15:33 完成），先展示 2026-12-11 的上一份完整报告"}
        await pg.route("**/api/review/day", lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(gen)))
        await pg.evaluate("()=>loadReview(true)")
        await pg.wait_for_timeout(1500)
        g = await probe(pg)
        res["generating"] = {"badge": g["badge"], "alert": g["alert"][:80], "fail": g["fail"]}
        await pg.screenshot(path=f"{OUT}/d2-generating.png")
        await pg.unroute("**/api/review/day")

        # 失败 → 自动重试恢复：先 abort 一次，再放行
        # 这段会故意制造一次 net::ERR_FAILED，控制台必然记一条；先记下已有错误数，
        # 结束后截断，避免把「故障注入」算成页面缺陷。
        _err_before = len(res["errors"])
        state = {"n": 0}
        async def flaky(route):
            state["n"] += 1
            if state["n"] == 1:
                await route.abort()
            else:
                await route.continue_()
        await pg.route("**/api/review/day", flaky)
        await pg.evaluate("()=>{rvState.data=null;rvState.tries=0;loadReview(true)}")
        await pg.wait_for_timeout(1200)
        first = await probe(pg)
        await pg.wait_for_timeout(3500)   # 等自动重试（2s 后）
        second = await probe(pg)
        res["retry"] = {"failFirst": first["fail"], "recovered": not second["fail"],
                        "kpisAfter": second["kpis"], "requests": state["n"]}
        await pg.unroute("**/api/review/day")
        await pg.wait_for_timeout(500)
        del res["errors"][_err_before:]

        # 手机
        mctx = await b.new_context(viewport={"width": 390, "height": 844},
                                   device_scale_factor=2, is_mobile=True, has_touch=True)
        await mctx.add_init_script(
            "try{localStorage.setItem('npTheme','light');localStorage.setItem('npSide','mini')}catch(e){}")
        mp = await mctx.new_page()
        mp.on("pageerror", lambda e: res["errors"].append("MPAGE:" + str(e)[:180]))
        mp.on("console", lambda m: res["errors"].append("MC:" + m.text[:180]) if m.type == "error" else None)
        await mp.goto(BASE + "/#review", wait_until="domcontentloaded")
        await mp.wait_for_timeout(3200)
        res["mobile"] = await probe(mp)
        await mp.screenshot(path=f"{OUT}/m1-overview.png")
        await mp.evaluate("()=>{const e=document.querySelector('.rv-ai');if(e)e.scrollIntoView({block:'start'})}")
        await mp.wait_for_timeout(400)
        await mp.screenshot(path=f"{OUT}/m2-ai.png")

        await b.close()
    print(json.dumps(res, ensure_ascii=False, indent=1))
    # 断言
    bad = []
    d = res["desktop"]
    if d["kpis"] != 5: bad.append("KPI 不是 5 个")
    if d["secs"] != 5: bad.append("AI 分段不是 5 段")
    if d["overflow"] != 0: bad.append("桌面横向溢出")
    if d["fail"]: bad.append("桌面出现失败卡")
    if res["mobile"]["overflow"] != 0: bad.append("手机横向溢出")
    if res["mobile"]["openSecs"] > 1: bad.append("手机未折叠 AI 分段")
    if res["mobile"]["smallTap"]: bad.append("手机点击区 <44px")
    if not res["retry"]["recovered"]: bad.append("失败后未自动重试恢复")
    if res["errors"]: bad.append("console 错误")
    dd = res.get("data") or {}
    for k, v in (("up", 3743), ("down", 1673), ("flat", 166), ("up_limit", 52),
                 ("down_limit", 16), ("amount", 14895.0), ("max_height", 6)):
        if dd.get(k) != v: bad.append(f"{k}={dd.get(k)} 应为 {v}")
    if dd.get("temp_value") is not None: bad.append("温度缺失时应为 null")
    if dd.get("pos_source") != "ai": bad.append("仓位主口径不是 AI")
    print("\n=== 结论 ===")
    print("PASS" if not bad else "FAIL: " + "；".join(bad))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
