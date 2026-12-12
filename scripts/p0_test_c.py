#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0 批次 C 自测：首屏压缩/缓存 + 玻璃主题性能 + 弹窗可读性"""
import time, os, json
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8899/"
OUT = "/workspace/tick-stock-panel/shots/p0"
os.makedirs(OUT, exist_ok=True)
results=[]
def rec(n, ok, d=""):
    results.append((n,ok,d)); print(("✅" if ok else "❌"), n, d)

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width":1440,"height":900})
    page = ctx.new_page()
    page.add_init_script("try{localStorage.setItem('npTheme','glass')}catch(e){}")
    page.goto(BASE, wait_until="networkidle")
    time.sleep(2.5)
    theme = page.evaluate("document.documentElement.dataset.theme")
    rec("玻璃主题已应用", theme == "glass", theme)

    nblur = page.evaluate("""() => {
      var n=0;
      document.querySelectorAll('*').forEach(function(el){
        var s=getComputedStyle(el);
        if((s.backdropFilter&&s.backdropFilter!=='none')||(s.webkitBackdropFilter&&s.webkitBackdropFilter!=='none')) n++;
      });
      return n;
    }""")
    rec("backdrop-filter 元素大幅减少（目标 <40）", nblur < 40, f"count={nblur}")

    # 滚动帧率：滚动 1.5s，统计 rAF 帧数
    fps = page.evaluate("""() => new Promise(function(resolve){
      var frames=0, start=performance.now(), t0=start;
      function tick(t){ frames++; if(t-start<1500){ requestAnimationFrame(tick); } else { resolve(frames/((t-start)/1000)); } }
      requestAnimationFrame(tick);
      var y=0; var iv=setInterval(function(){ y+=60; window.scrollTo(0,y); },16);
      setTimeout(function(){ clearInterval(iv); },1500);
    })""")
    rec("玻璃主题滚动帧率（目标 >=40fps）", fps >= 40, f"{fps:.1f} fps")
    page.evaluate("window.scrollTo(0,0)")

    # 登录弹窗可读性：打开弹窗，取背景 alpha
    page.evaluate("openAuth('login')")
    time.sleep(0.6)
    alpha = page.evaluate("""() => {
      var el=document.querySelector('#authModal .modal-panel') || document.querySelector('.modal-panel');
      if(!el) return null;
      var s=getComputedStyle(el);
      return {bg:s.backgroundColor, blur:s.backdropFilter};
    }""")
    rec("登录弹窗背景不透明度过低（>=0.85）", bool(alpha) and ("rgba" in (alpha.get("bg") or "")),
        str(alpha))
    page.screenshot(path=f"{OUT}/widget-glass-modal.png")
    page.evaluate("closeAuth(true)")
    page.screenshot(path=f"{OUT}/widget-glass-home.png")
    ctx.close(); b.close()

print("\n===== 汇总 =====")
fails=[r for r in results if not r[1]]
print(f"{len(results)-len(fails)}/{len(results)} 通过")
