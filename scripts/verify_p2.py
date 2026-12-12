#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P2 残留项复测：auth/me 次数 / 玻璃 fps+弹窗 / 手机 390 / 目录 / 抽屉顺序"""
import asyncio, json, os, sys
from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8899"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shots", "p2")

FPS_JS = """() => new Promise(res => {
  let f = 0, t0 = performance.now(), y = 0;
  function step(){
    f++;
    y = (y + 24) % 3200;
    window.scrollTo(0, y);
    const dt = performance.now() - t0;
    if (dt < 3000) requestAnimationFrame(step);
    else res({fps: +(f / (dt / 1000)).toFixed(1), frames: f, ms: Math.round(dt)});
  }
  requestAnimationFrame(step);
})"""


async def main():
    os.makedirs(OUT, exist_ok=True)
    out = {}
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--enable-gpu-rasterization", "--ignore-gpu-blocklist"])

        # ---------- A. 桌面首页：/api/auth/me 请求次数 ----------
        ctx = await b.new_context(viewport={"width": 1280, "height": 900})
        page = await ctx.new_page()
        me = []
        page.on("request", lambda r: me.append(r.url) if "/api/auth/me" in r.url else None)
        await page.goto(BASE + "/", wait_until="networkidle")
        await page.wait_for_timeout(5000)
        out["auth_me_requests"] = len(me)
        out["auth_me_urls"] = me

        # 目录：榜单
        await page.goto(BASE + "/#rank", wait_until="networkidle")
        await page.wait_for_timeout(3500)
        out["toc_rank"] = await page.evaluate(
            "() => { const h=document.querySelector('#toc-rank'); return h? Array.from(h.querySelectorAll('button')).map(b=>b.textContent.trim()) : null }")
        await page.screenshot(path=os.path.join(OUT, "toc-rank.png"), clip={"x": 0, "y": 0, "width": 1280, "height": 700})

        # 抽屉顺序 vs 桌面 tab 顺序
        out["tabs_desktop"] = await page.evaluate(
            "() => Array.from(document.querySelectorAll('nav .tab, nav [data-tab]')).map(e=>e.textContent.trim()).filter(Boolean).slice(0,20)")
        await ctx.close()

        # ---------- B. 玻璃主题 ----------
        ctx = await b.new_context(viewport={"width": 1280, "height": 900})
        page = await ctx.new_page()
        await page.add_init_script("try{localStorage.setItem('npTheme','glass')}catch(e){}")
        await page.goto(BASE + "/", wait_until="networkidle")
        await page.wait_for_timeout(2500)
        out["theme"] = await page.evaluate("() => document.documentElement.dataset.theme")
        out["glass_lite"] = await page.evaluate("() => document.documentElement.classList.contains('glass-lite')")
        # 打开登录弹窗
        await page.click("#uLogin")
        await page.wait_for_timeout(600)
        box = await page.evaluate("""() => {
          const m = document.querySelector('.mbox');
          if(!m) return null;
          const cs = getComputedStyle(m);
          const btn = m.querySelector('.btn.pri');
          const bs = btn ? getComputedStyle(btn) : null;
          return {bg: cs.backgroundColor, opacity: cs.opacity, filter: cs.backdropFilter,
                  btnBg: bs && bs.backgroundColor, btnColor: bs && bs.color};
        }""")
        out["mbox_style"] = box
        await page.screenshot(path=os.path.join(OUT, "glass-login-modal.png"), clip={"x": 240, "y": 120, "width": 800, "height": 640})
        out["fps_modal_open"] = await page.evaluate(FPS_JS)
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(400)
        out["fps_page"] = await page.evaluate(FPS_JS)
        await page.screenshot(path=os.path.join(OUT, "glass-page.png"))
        await ctx.close()

        # ---------- C. 手机 390 ----------
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True,
                                  user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
        page = await ctx.new_page()
        await page.goto(BASE + "/", wait_until="networkidle")
        await page.wait_for_timeout(2500)
        out["mobile"] = await page.evaluate("""() => {
          const de = document.documentElement;
          const hdr = document.querySelector('header');
          const logo = document.querySelector('.logo');
          const r = logo ? logo.getBoundingClientRect() : null;
          const bad = document.querySelector('#hBadge');
          return {scrollWidth: de.scrollWidth, clientWidth: de.clientWidth,
                  bodyScroll: document.body.scrollWidth,
                  logoText: logo ? logo.innerText.replace(/\\s+/g,' ').trim() : null,
                  logoW: r ? Math.round(r.width) : null, logoRight: r ? Math.round(r.right) : null,
                  badgeVisible: bad ? getComputedStyle(bad).display : null,
                  headerH: hdr ? Math.round(hdr.getBoundingClientRect().height) : null};
        }""")
        await page.screenshot(path=os.path.join(OUT, "mobile-header.png"), clip={"x": 0, "y": 0, "width": 390, "height": 120})
        # 抽屉
        try:
            await page.click(".burger, #burger, .menu-btn", timeout=2500)
        except Exception:
            await page.evaluate("() => { const b=document.querySelector('.burger')||document.querySelector('#burger'); if(b) b.click(); }")
        await page.wait_for_timeout(800)
        out["drawer"] = await page.evaluate(
            "() => Array.from(document.querySelectorAll('.nd-panel [data-tab], .nd-panel .nd-item, .nd-panel a')).map(e=>e.textContent.trim()).filter(Boolean).slice(0,30)")
        await page.screenshot(path=os.path.join(OUT, "mobile-drawer.png"))
        await ctx.close()
        await b.close()

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
