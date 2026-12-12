#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复核：温度卡 / 宽度卡 / 分布条 / 恐贪子项 四处涨跌家数是否同源；抽屉顺序"""
import asyncio, json, os
from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8899"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shots", "p2")
JS = r"""() => {
  const txt = e => e ? e.innerText.replace(/\s+/g,' ').trim() : null;
  const cards = Array.from(document.querySelectorAll('.card'));
  const find = t => cards.find(c => (c.querySelector('.card-h h2')||{}).textContent?.includes(t));
  const temp = find('市场温度'), width = find('市场宽度');
  const dist = document.querySelector('#distBar') || document.querySelector('[id*="dist"]');
  return {
    truth: window.BREADTH_TRUTH || null,
    temp: txt(temp),
    width: txt(width),
    distBar: txt(dist),
    feargreedWidth: txt(document.querySelector('[data-fgk="width"]')),
    feargreedLimit: txt(document.querySelector('[data-fgk="limit"]')),
    cards: cards.length
  };
}"""


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 1440, "height": 1400})
        page = await ctx.new_page()
        await page.goto(BASE + "/", wait_until="networkidle")
        await page.wait_for_timeout(7000)
        res = await page.evaluate(JS)
        print(json.dumps(res, ensure_ascii=False, indent=2)[:3000])
        await page.screenshot(path=os.path.join(OUT, "temp-consistent.png"), clip={"x": 0, "y": 0, "width": 1440, "height": 1000})
        # 恐贪区域
        el = await page.query_selector('[data-fgk="width"]')
        if el:
            await el.scroll_into_view_if_needed()
            await page.wait_for_timeout(1200)
            await page.screenshot(path=os.path.join(OUT, "feargreed-consistent.png"), clip={"x": 0, "y": 0, "width": 1440, "height": 900})
        # 抽屉顺序（桌面 hamburger）
        await page.evaluate("() => window.scrollTo(0,0)")
        await page.click("#navToggle")
        await page.wait_for_timeout(500)
        order = await page.evaluate("""() => Array.from(document.querySelectorAll('#navList .nd-group-h')).map(h=>{
            let out=[h.innerText.trim()]; let n=h.nextElementSibling;
            while(n && !n.classList.contains('nd-group-h')){ if(n.classList.contains('nd-item')) out.push(n.innerText.trim()); n=n.nextElementSibling; }
            return out.join(' | ');
        })""")
        print("DRAWER:", json.dumps(order, ensure_ascii=False, indent=2))
        await page.screenshot(path=os.path.join(OUT, "drawer-desktop.png"))
        await ctx.close(); await b.close()


asyncio.run(main())
