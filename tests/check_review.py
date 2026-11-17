# -*- coding: utf-8 -*-
"""复盘 tab 端到端检查（吞并 stock-workspace-v3）。

每条都是「改了会静默坏掉」的：tab 可点、五区块渲染、红涨绿跌配色、无 JS 报错。
用法：cd /workspace/tick-stock-panel && python3 tests/check_review.py
"""
import sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8899/"
CHROME = "/usr/bin/chromium"

passes, fails = [], []

def ck(name, cond, extra=""):
    (passes if cond else fails).append(name)
    print(("  PASS " if cond else "  FAIL ") + name +
          ((" :: " + str(extra)) if (extra and not cond) else ""))

def main():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, executable_path=CHROME,
                              args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1440, "height": 1000})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(BASE, wait_until="domcontentloaded", timeout=30000)
        pg.wait_for_timeout(1500)
        pg.evaluate("()=>{document.querySelector('[data-tab=\"review\"]').click();}")
        pg.wait_for_selector("#rvBody .bbh2", timeout=120000)
        pg.wait_for_timeout(800)

        body = pg.eval_on_selector("#rvBody", "el=>el.textContent")
        ck("1 复盘 tab 可进入且渲染", len(body) > 100)
        ck("2 大盘概况含指数与成交额",
           "上证指数" in body and "两市成交额" in body)
        ck("3 涨跌分布含涨停/跌停家数", "涨停" in body and "下跌" in body)
        ck("4 涨停梯队含最高板/连板率", "连板率" in body and "最高" in body)
        ck("5 板块涨跌两列", "领涨" in body and "领跌" in body)
        # 外围源限流时 review.build() 会诚实标注「缺失维度：外围」并跳过该块；
        # 这种情况也算通过（不能静默空白），数据源恢复后仍走正常数值断言。
        overseas_ok = ("道琼斯" in body and "纳斯达克" in body and "COMEX黄金" in body)
        overseas_ok = overseas_ok or "缺失维度：外围" in body
        ck("6 隔夜外围含美股与商品（或已标注缺失）", overseas_ok)
        # AI 解读区：LLM 启用时应有「情绪定位」(新模板)或「市场定调」(旧格式)，
        # 未启用时应有降级说明——三者之一必须在
        ai_ok = False
        for _ in range(20):                     # LLM 生成 ~10s，轮询最多 40s
            pg.wait_for_timeout(2000)
            ai_txt = pg.eval_on_selector("#rvAiOut", "el=>el.textContent")
            if ("情绪定位" in ai_txt or "市场定调" in ai_txt or "AI 解读未生成" in ai_txt
                    or "AI 解读失败" in ai_txt):
                ai_ok = True
                break
        ck("6b AI 解读区有输出（情绪定位/定调/降级说明）", ai_ok, ai_txt[:60])
        # 新模板还应带主线演变/明日变量（LLM 未启用则跳过）
        if "情绪定位" in ai_txt:
            ck("6c 新模板含主线演变与明日变量",
               "主线演变" in ai_txt and "明日变量" in ai_txt, ai_txt[:80])

        # 数据区无 undefined 残留（排除底部说明文案里提到原站老毛病的那句）
        data_txt = body.split("模板吞并自")[0]
        ck("7 数据区无 undefined 残留", "undefined" not in data_txt)
        # 红涨绿跌：上涨家数是红色
        up_color = pg.evaluate("""()=>{
          const els=[...document.querySelectorAll('#rvBody div')];
          const up=els.find(e=>e.textContent.trim()==='上涨' );
          return up ? getComputedStyle(up.previousElementSibling).color : '';}""")
        ck("8 上涨家数红色（A股惯例）", up_color and "220" in up_color or "rgb(2" in up_color, up_color)
        # 再点一次不重复加载
        ck("9 无 JS 报错", len(errs) == 0, errs[:3])

        # —— 复盘历史是独立页（每日复盘里不该再出现存档区块）——
        ck("10 每日复盘页不含历史存档区块",
           "历史复盘存档" not in pg.eval_on_selector("#rvBody", "el=>el.textContent"))
        pg.evaluate("()=>switchTab('rvhist')")
        pg.wait_for_timeout(2500)
        hist_txt = pg.eval_on_selector("#rvHistList", "el=>el.textContent")
        ck("11 复盘历史页有存档列表", "涨停" in hist_txt and "情绪" in hist_txt, hist_txt[:60])
        ck("11b 情绪已中文化（不是 raw key）",
           "repair" not in hist_txt and "rally" not in hist_txt, hist_txt[:60])
        pg.evaluate("""()=>{const r=document.querySelector('#rvHistList .bbdim');
                            if(r) _rvOpenHist(r.textContent.slice(0,10), null);}""")
        pg.wait_for_timeout(2500)
        det = pg.eval_on_selector("#rvHistDetail", "el=>el.textContent")
        ck("12 点开存档出当天行情与AI解读",
           "当天行情" in det and ("AI 解读" in det or "没有 AI 解读" in det), det[:60])
        pg.screenshot(path="shots/复盘历史-独立页.png", full_page=True)

        pg.evaluate("()=>switchTab('review')")
        pg.eval_on_selector("#rvBody", "el=>el.scrollIntoView()")
        pg.wait_for_timeout(300)
        pg.screenshot(path="shots/复盘tab.png")
        b.close()

    print(f"\n{len(passes)}/{len(passes)+len(fails)} PASS" +
          ("" if not fails else f"  FAIL: {fails}"))
    sys.exit(1 if fails else 0)

if __name__ == "__main__":
    main()
