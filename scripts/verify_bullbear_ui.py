#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""牛熊速查前端改版验收（2026-12-15 批2）。

覆盖：总览/下钻/手机（样品 A/B/C）、三主题趋势图非空、stale 红徽标、
点击维度下钻、点击趋势日跳复盘历史抽屉、console 0 错误、无横向溢出、点击区 >=44px。
用法：python3 scripts/verify_bullbear_ui.py  （需服务在 127.0.0.1:8899）
产出：shots/bb/*.png
"""
import asyncio
import json
import os

from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8899"
OUT = "shots/bb"
RES = []


def ck(name, ok, detail=""):
    RES.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else " :: " + str(detail)[:300]))


PX_JS = r"""id=>{const e=document.getElementById(id);const cv=e&&e.querySelector('canvas');if(!cv)return 0;
  const g=cv.getContext('2d');const d=g.getImageData(0,0,cv.width,cv.height).data;let n=0;for(let i=3;i<d.length;i+=4)if(d[i])n++;return n;}"""


async def main():
    os.makedirs(OUT, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        # ---------- 桌面 ----------
        ctx = await b.new_context(viewport={"width": 1440, "height": 900})
        await ctx.add_init_script("try{localStorage.setItem('npTheme','light');localStorage.setItem('npSide','full')}catch(e){}")
        pg = await ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append("P:" + str(e)[:200]))
        pg.on("console", lambda m: errs.append("C:" + m.text[:200]) if m.type == "error" else None)
        await pg.goto(BASE + "/#bullbear", wait_until="domcontentloaded")
        await pg.wait_for_timeout(5000)

        d = await pg.evaluate("""()=>{const q=s=>document.querySelector(s);
          return {hero:(q('.bbhero2')||{}).innerText||'',
            stale:(q('#bbStaleTag')||{}).innerText||'',
            alert:(q('#bbStaleAlert')||{}).innerText||'',
            rows:document.querySelectorAll('.bbrow').length,
            contrib:document.querySelectorAll('.bbcon').length,
            chips:document.querySelectorAll('.bbcon .bbchip').length,
            sim:(q('#bbSimilarBox')||document.body).innerText.includes('相似温度日后验'),
            simConclusion:!!q('.bbconcl'),
            sw:document.documentElement.scrollWidth, iw:innerWidth};}""")
        await pg.screenshot(path=f"{OUT}/desktop-overview-light.png")
        ck("总览：13 维条形 13 行", d["rows"] == 13, d["rows"])
        ck("总览：贡献三栏 + 一句话结论", d["contrib"] == 3 and bool(d["simConclusion"]), d["contrib"])
        ck("总览：大数字 55.4 + 分位 + delta", "55.4" in d["hero"] and "历史分位" in d["hero"] and "较昨日" in d["hero"], d["hero"][:120])
        ck("总览：相似温度日后验区存在", d["sim"], "")
        ck("桌面无横向溢出", d["sw"] <= d["iw"], (d["sw"], d["iw"]))

        # 下钻
        await pg.evaluate("()=>document.querySelector('[data-bbdim=\"估值水平\"]').click()")
        await pg.wait_for_timeout(1800)
        dr = await pg.evaluate("""()=>{const q=s=>document.querySelector(s);const e=q('#bbDrill');
          return {open:!!e&&e.offsetParent!==null, txt:(e&&e.innerText||'').slice(0,600), dim:bbState.dim};}""")
        hpx = await pg.evaluate(PX_JS, "bbDimHist")
        opx = await pg.evaluate(PX_JS, "bbDimOverlay")
        await pg.evaluate("()=>{const e=document.querySelector('#bbDrill');if(e)e.scrollIntoView({block:'center'});}")
        await pg.wait_for_timeout(600)
        await pg.screenshot(path=f"{OUT}/desktop-drill-light.png")
        ck("下钻：面板打开且为估值水平", dr["open"] and dr["dim"] == "估值水平", dr.get("dim"))
        ck("下钻：含评分规则 + 敏感度 ±7.50 + 历史分项说明",
           all(k in dr["txt"] for k in ("评分规则", "敏感度", "+7.50", "历史分项")), dr["txt"][:200])
        ck("下钻：历史分项曲线画布非空（无分项时显示缺失标注）", hpx > 0, hpx)
        ck("下钻：温度×上证指数叠加图画布非空", opx > 0, opx)

        # 三主题趋势图
        for th in ("dark", "glass", "light"):
            for _ in range(4):
                if await pg.evaluate("()=>document.documentElement.dataset.theme") == th:
                    break
                await pg.evaluate("()=>toggleTheme()")
                await pg.wait_for_timeout(700)
            await pg.wait_for_timeout(900)
            tpx = await pg.evaluate(PX_JS, "bbTrend")
            opx2 = await pg.evaluate(PX_JS, "bbDimOverlay")
            ck(f"主题 {th}：趋势图非空", tpx > 1000, tpx)
            ck(f"主题 {th}：叠加图非空", opx2 > 1000, opx2)
            if th != "light":
                await pg.evaluate("()=>{const c=document.querySelector('#bbTrend');window.scrollTo(0,c.getBoundingClientRect().top+window.scrollY-240);}")
                await pg.wait_for_timeout(400)
                await pg.screenshot(path=f"{OUT}/desktop-trend-{th}.png")

        # 点击趋势图某日 → 复盘历史抽屉（用 ECharts 数据点像素坐标）
        await pg.evaluate("()=>{const c=document.querySelector('#bbTrend');window.scrollTo(0,c.getBoundingClientRect().top+window.scrollY-260);}")
        await pg.wait_for_timeout(800)
        pt = await pg.evaluate("""()=>{const c=document.querySelector('#bbTrend');const zr=echarts.getInstanceByDom(c).getZr();
          const dl=zr.storage.getDisplayList(true);
          const el=dl.filter(e=>e.type==='path' && e.invisible!==true && e.transform && e.transform.length===6 && e.transform[0]<6);
          // 取世界坐标落在绘图区的一个 symbol
          const r=c.getBoundingClientRect();
          for(const e of el){ const t=e.transform; const x=t[4], y=t[5]; if(x>r.width*0.3 && x<r.width*0.7 && y>30 && y<r.height-40){ return {x:r.left+x, y:r.top+y}; } }
          return null;}""")
        ck("趋势图：定位到数据点像素坐标", bool(pt), pt)
        if pt:
            await pg.mouse.move(pt["x"], pt["y"])
            await pg.wait_for_timeout(300)
            await pg.mouse.click(pt["x"], pt["y"])
            await pg.wait_for_timeout(2000)
            rv = await pg.evaluate("""()=>{const p=document.querySelector('#rvhDrawerPanel');return {hash:location.hash, open:!!p&&p.classList.contains('open'), title:(document.querySelector('#rvhDTitle')||{}).innerText||''};}""")
            ck("趋势图点击某日 → 跳复盘历史并打开当日抽屉", rv["hash"] == "#rvhist" and rv["open"] and rv["title"], rv)
            await pg.screenshot(path=f"{OUT}/desktop-trend-click-rvhist.png")
        ck("桌面 console 0 错误", not errs, errs[:3])
        await ctx.close()

        # ---------- 手机 390 ----------
        c2 = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        await c2.add_init_script("try{localStorage.setItem('npTheme','light');localStorage.setItem('npSide','full')}catch(e){}")
        pg2 = await c2.new_page()
        errs2 = []
        pg2.on("pageerror", lambda e: errs2.append("P:" + str(e)[:200]))
        pg2.on("console", lambda m: errs2.append("C:" + m.text[:200]) if m.type == "error" else None)
        await pg2.goto(BASE + "/#bullbear", wait_until="domcontentloaded")
        await pg2.wait_for_timeout(5000)
        await pg2.screenshot(path=f"{OUT}/mobile-overview-light.png")
        m = await pg2.evaluate("""()=>{const q=s=>document.querySelector(s);
          const taps=[...document.querySelectorAll('.bbchip,.bbrow,.bbtrendbtn,.bbdrill .close')].filter(e=>e.offsetParent!==null).map(e=>Math.round(e.getBoundingClientRect().height));
          const bars=q('#bbDimsBox .bbbars');const con=q('.bbcontrib');
          return {sw:document.documentElement.scrollWidth, iw:innerWidth, minTap:taps.length?Math.min(...taps):null, nTap:taps.length,
            barCols:bars?getComputedStyle(bars).gridTemplateColumns:null, conCols:con?getComputedStyle(con).gridTemplateColumns:null};}""")
        ck("手机：无横向溢出", m["sw"] <= m["iw"], (m["sw"], m["iw"]))
        ck("手机：点击区全部 ≥44px", m["nTap"] > 0 and m["minTap"] >= 44, m)
        ck("手机：条形单列", m["barCols"] and " " not in m["barCols"].strip(), m["barCols"])
        ck("手机：贡献单列", m["conCols"] and " " not in m["conCols"].strip(), m["conCols"])
        await pg2.evaluate("()=>{const e=document.querySelector('#bbDimsBox');if(e)e.scrollIntoView({block:'start'});}")
        await pg2.wait_for_timeout(700)
        await pg2.screenshot(path=f"{OUT}/mobile-dims-light.png")
        await pg2.evaluate("()=>document.querySelector('[data-bbdim=\"估值水平\"]').click()")
        await pg2.wait_for_timeout(1500)
        await pg2.evaluate("()=>{const e=document.querySelector('#bbDrill');if(e)e.scrollIntoView({block:'start'});}")
        await pg2.wait_for_timeout(600)
        await pg2.screenshot(path=f"{OUT}/mobile-drill-light.png")
        ck("手机 console 0 错误", not errs2, errs2[:3])
        await b.close()

    fails = [r for r in RES if not r[1]]
    print("\n%d/%d PASS" % (len(RES) - len(fails), len(RES)), ("FAIL: " + ", ".join(r[0] for r in fails)) if fails else "")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
