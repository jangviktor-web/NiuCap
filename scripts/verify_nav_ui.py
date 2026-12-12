"""导航重构回归：三处导航同源、深链、数据一致、三主题、手机端。

用法：python3 scripts/verify_nav_ui.py
产出：shots/nav/*.png + stdout JSON 摘要
"""
import asyncio
import json
import os

from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8899"
OUT = "shots/nav"

CHECK_JS = r"""() => {
  const g = id => { const e = document.getElementById(id); return e ? e.innerText.trim() : null; };
  const sideItems = [...document.querySelectorAll('.snav-items .snav-item')];
  const groups = [...document.querySelectorAll('.snav-g')].map(g => ({
    id: g.dataset.g, n: g.querySelectorAll('.snav-items .snav-item').length
  }));
  const fg = [...document.querySelectorAll('[data-fgk]')].map(e => e.innerText.trim().replace(/\s+/g, ' '));
  return {
    groups, sideCount: sideItems.length,
    active: document.querySelector('.snav-item.on')?.dataset.tab || null,
    tabOn: document.querySelector('.tabs button.on')?.dataset.tab || null,
    up: g('tempUpVal'), down: g('tempDownVal'), flat: g('tempFlatTxt'),
    limup: g('tempLimUpVal'), limdown: g('tempLimDownVal'),
    dist: (document.getElementById('distUp') || {}).textContent + '/' +
          (document.getElementById('distFlat') || {}).textContent + '/' +
          (document.getElementById('distDown') || {}).textContent,
    feargreed: fg,
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    topH: Math.round(document.getElementById('topbar').getBoundingClientRect().height),
    bodyPad: getComputedStyle(document.body).paddingLeft,
    sideW: Math.round((document.getElementById('side') || {getBoundingClientRect: () => ({width: 0})}).getBoundingClientRect().width),
    mnav: getComputedStyle(document.getElementById('mnav')).display,
  };
}"""


async def shot(page, name):
    await page.screenshot(path=os.path.join(OUT, name))


async def main():
    os.makedirs(OUT, exist_ok=True)
    res = {}
    async with async_playwright() as p:
        b = await p.chromium.launch()

        # ---------- 桌面展开态 ----------
        ctx = await b.new_context(viewport={"width": 1440, "height": 900})
        await ctx.add_init_script("try{localStorage.setItem('npTheme','light');localStorage.setItem('npSide','full')}catch(e){}")
        pg = await ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append("PAGE " + str(e)[:160]))
        pg.on("console", lambda m: errs.append("CONSOLE " + m.text[:160]) if m.type == "error" else None)
        await pg.goto(BASE + "/", wait_until="networkidle")
        await pg.wait_for_timeout(3000)
        d = await pg.evaluate(CHECK_JS)
        res["desktop"] = d
        await shot(pg, "final-desktop-expanded.png")

        # 折叠态 + 飞出
        await pg.click("#sideToggle")
        await pg.wait_for_timeout(600)
        res["mini"] = await pg.evaluate("()=>({w:Math.round(document.getElementById('side').getBoundingClientRect().width),pad:getComputedStyle(document.body).paddingLeft,mini:document.body.classList.contains('side-mini')})")
        await pg.locator('.snav-g[data-g="pick"] .snav-ghead').hover()
        await pg.wait_for_timeout(400)
        res["fly"] = await pg.evaluate("""()=>{const f=document.querySelector('.snav-g[data-g="pick"] .snav-fly');
          const r=f.getBoundingClientRect();return {disp:getComputedStyle(f).display,w:Math.round(r.width),n:f.querySelectorAll('.snav-item').length}}""")
        await shot(pg, "final-desktop-mini-fly.png")

        # 命令面板
        await pg.mouse.move(700, 600)
        await pg.keyboard.press("Control+k")
        await pg.wait_for_timeout(500)
        res["palette"] = await pg.evaluate("""()=>({open:!document.getElementById('cmdPalette').hidden,
          items:document.querySelectorAll('.cmdp-item').length,
          groups:[...document.querySelectorAll('.cmdp-group')].map(x=>x.textContent)})""")
        await shot(pg, "final-command-palette.png")
        await pg.keyboard.press("Escape")
        await ctx.close()

        # ---------- 深链 ----------
        links = {}
        for h in ("#natteam", "#stock/600519", "#tab-natteam"):
            ctx = await b.new_context(viewport={"width": 1440, "height": 900})
            pg = await ctx.new_page()
            await pg.goto(BASE + "/" + h, wait_until="domcontentloaded")
            await pg.wait_for_timeout(3500)
            links[h] = await pg.evaluate("""()=>({tab:document.querySelector('.tab.on')?.id,
              side:document.querySelector('.snav-item.on')?.dataset.tab,
              modal:document.getElementById('authModal').classList.contains('on')})""")
            await ctx.close()
        res["links"] = links

        # ---------- 三主题 ----------
        themes = {}
        for th in ("light", "dark", "glass"):
            ctx = await b.new_context(viewport={"width": 1280, "height": 860})
            await ctx.add_init_script(f"try{{localStorage.setItem('npTheme','{th}');localStorage.setItem('npSide','full')}}catch(e){{}}")
            pg = await ctx.new_page()
            e2 = []
            pg.on("pageerror", lambda x: e2.append(str(x)[:120]))
            await pg.goto(BASE + "/#limitup", wait_until="networkidle")
            await pg.wait_for_timeout(2800)
            themes[th] = await pg.evaluate("()=>({theme:document.documentElement.dataset.theme,bg:getComputedStyle(document.body).backgroundColor,side:getComputedStyle(document.getElementById('side')).backgroundColor})")
            await shot(pg, f"final-theme-{th}.png")
            themes[th]["errors"] = e2[:2]
            await ctx.close()
        res["themes"] = themes

        # ---------- 手机端 ----------
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        await ctx.add_init_script("try{localStorage.setItem('npTheme','light');localStorage.removeItem('npSide')}catch(e){}")
        pg = await ctx.new_page()
        e3 = []
        pg.on("pageerror", lambda x: e3.append(str(x)[:160]))
        await pg.goto(BASE + "/", wait_until="networkidle")
        await pg.wait_for_timeout(2600)
        mob = await pg.evaluate(CHECK_JS)
        mob["tap"] = await pg.evaluate("""()=>({
          mnav:Math.round(document.querySelector('.mnav-item').getBoundingClientRect().height),
          search:Math.round(document.getElementById('mobSearchBtn').getBoundingClientRect().height),
          theme:Math.round(document.getElementById('themeBtn').getBoundingClientRect().height)})""")
        res["mobile"] = mob
        await shot(pg, "final-mobile-home.png")

        await pg.click('.mnav-item[data-mnav="more"]')
        await pg.wait_for_timeout(600)
        res["more"] = await pg.evaluate("""()=>({on:document.querySelector('.mgrid-item.on')?.dataset.tab,
          n:document.querySelectorAll('.mgrid-item').length,
          itemH:Math.round(document.querySelector('.mgrid-item').getBoundingClientRect().height),
          note:document.querySelector('.sheet-note').innerText,
          cols:getComputedStyle(document.querySelector('.mgrid')).gridTemplateColumns.split(' ').length})""")
        await shot(pg, "final-mobile-more.png")
        await pg.click("#moreClose")
        await pg.wait_for_timeout(300)

        await pg.click("#mobSearchBtn")
        await pg.wait_for_timeout(600)
        res["mobile_palette"] = await pg.evaluate("""()=>{const r=document.querySelector('.cmdp-box').getBoundingClientRect();
          return {w:Math.round(r.width),h:Math.round(r.height),items:document.querySelectorAll('.cmdp-item').length}}""")
        await shot(pg, "final-mobile-palette.png")
        await pg.click("#cmdCancel")
        res["mobile"]["errors"] = e3[:3]
        await ctx.close()

        res["desktop_errors"] = errs[:5]
        await b.close()
    print(json.dumps(res, ensure_ascii=False, indent=2))


asyncio.run(main())
