#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复盘两页（每日复盘 + 复盘历史）2026-12-14 晚审计问题验收。

覆盖 11 项修复的接口数据 + 桌面/手机渲染 + 搜索/抽屉去重/生成窗口/失败重试 +
三主题趋势图非空 + 手机无横向溢出 + 点击区≥44px + console 0 错误。

用法：服务运行在 127.0.0.1:8899 后执行 python3 scripts/verify_review_audit.py
产出：shots/audit/*.png + stdout JSON 摘要（并写 shots/audit/report.json）
"""
import asyncio
import json
import os
import re
import sys
import urllib.request

from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8899"
OUT = "shots/audit"
os.makedirs(OUT, exist_ok=True)

passes, fails = [], []


def ck(name, cond, extra=""):
    (passes if cond else fails).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + ((" :: " + str(extra)[:220]) if extra and not cond else ""))


def get_json(path):
    with urllib.request.urlopen(BASE + path, timeout=60) as r:
        return json.load(r)


def api_checks():
    print("== 接口与数据核对 ==")
    day = get_json("/api/review/day")
    data = day.get("data") or {}
    m = {x["key"]: x for x in (day.get("compare") or {}).get("metrics") or []}
    ck("12-14 存档数字：3743/1673/166",
       (m["up"]["value"], m["down"]["value"], m["flat"]["value"]) == (3743, 1673, 166))
    ck("12-14 存档数字：52/16", (m["up_limit"]["value"], m["down_limit"]["value"]) == (52, 16))
    ck("12-14 成交额 14895 亿 / 最高 6 板",
       m["amount"]["value"] == 14895.0 and m["max_height"]["value"] == 6)
    tv = day["temp"]
    ck("12-14 温度如实展示（有真值给真值，无则待固化不编造）",
       (tv["status"] == "pending" and tv["value"] is None and "待固化" in (tv["message"] or ""))
       or (tv["status"] == "ok" and isinstance(tv["value"], (int, float)) and
           (tv.get("source") or "").find("bullbear") >= 0), tv)
    ck("仓位主口径=AI 建议", day["pos"]["source"] == "ai" and day["pos"]["label"] == "AI 建议仓位"
       and "AI 建议仓位为主口径，模型参考仓位仅作参考" in (day["pos"]["note"] or ""))
    ws = day["ai"]["warnings"]
    ck("warnings 统一裁决（无『以牛熊速查档位为准』）",
       any("AI 建议仓位为主口径，模型参考仓位仅作参考" in w for w in ws) and
       not any("以牛熊速查档位为准" in w for w in ws), ws)
    lm = day.get("ladder_meta") or {}
    ck("连板率真实分母 10/35、gap 17", (lm.get("rate_num"), lm.get("rate_den"), lm.get("gap")) == (10, 35, 17), lm)
    ck("梯队纳入规则/差额原因字段", "内置指数成分股池" in (lm.get("rule") or "") and
       "差额 17 只" in (lm.get("gap_note") or ""), lm.get("gap_note"))
    ck("4+连板逐只精确板数（西安饮食 6 板）",
       any(s.get("name") == "西安饮食" and s.get("board_days") == 6
           for s in ((lm.get("tier_stocks") or {}).get("4+连板") or [])), lm.get("tier_stocks"))
    rm = m.get("rate") or {}
    ck("对比表连板率按百分点（pct=None, delta=18.1）",
       rm.get("pct") is None and rm.get("delta") == 18.1 and
       "10/35" in (rm.get("source") or ""), rm)
    news = data.get("news") or []
    exx = [n for n in news if "埃克森美孚" in (n.get("text") or "")]
    ck("快讯去重：埃克森美孚只 1 条", len(exx) == 1, [n.get("text", "")[:30] for n in news])
    ck("快讯带日期+时间戳/未记录说明且非空",
       bool(news) and all(n.get("date") and
                          (not n.get("time") or re.match(r"\d\d:\d\d$", n["time"]))
                          for n in news)
       and max(len(n.get("text") or "") for n in news) >= 80)
    ov = data.get("overseas") or []
    ov_names = [x.get("name") for x in ov]
    ck("海外含原油/黄金/美元指数并标数据时间",
       all(k in ov_names for k in ("NYMEX原油", "COMEX黄金", "美元指数"))
       and bool(day.get("overseas_at")), (ov_names, day.get("overseas_at")))
    ck("每日页 AI 标题/摘要已按量能方向校正（存档原文保留在 original_stage）",
       day["ai"].get("volume_conflict") is True and day["ai"].get("volume_corrected") is True and
       "缩量" in (day["ai"].get("stage") or "") and "放量" not in (day["ai"].get("stage") or "") and
       "放量" not in (day["ai"].get("summary") or "") and
       "放量" in (day["ai"].get("volume_original_stage") or ""),
       (day["ai"].get("stage"), day["ai"].get("summary"), day["ai"].get("volume_original_stage")))

    hist = get_json("/api/review/history?n=90")
    items = hist["items"]
    by = {x["date"]: x for x in items}
    ck("历史搜索索引含小家电（12-11）", "小家电" in (by["2026-12-11"].get("search_text") or ""))
    ck("历史搜索索引含乘用车（12-14）", "乘用车" in (by["2026-12-14"].get("search_text") or ""))
    ck("历史搜索索引含龙头股名（欧圣电气）", "欧圣电气" in (by["2026-12-11"].get("search_text") or ""))
    ck("历史卡片摘要量能矛盾标记（12-14 / 12-11）",
       by["2026-12-14"].get("ai_volume_conflict") is True and
       by["2026-12-11"].get("ai_volume_conflict") is True)
    ck("delta 标注基期=archive", by["2026-12-14"].get("delta_basis") == "archive" and
       by["2026-12-14"].get("delta_prev_date") == "2026-12-11")

    d14 = get_json("/api/review/history?date=2026-12-14")
    rc14 = d14.get("recomputed") or {}
    ck("12-14 recomputed.total=5582 与三家数和一致",
       rc14.get("total") == 5582 == (rc14.get("up", 0) + rc14.get("down", 0) + rc14.get("flat", 0)),
       rc14)
    ck("12-14 详情快照连板口径与 4+ 板数",
       (d14["snapshot"].get("rate_num"), d14["snapshot"].get("rate_den"),
        d14["snapshot"].get("gap")) == (10, 35, 17), d14["snapshot"])
    ck("12-14 详情快照 AI 建议仓位 6–7 成",
       d14["derived"].get("ai_pos_short") == "6–7 成", d14["derived"].get("ai_pos_short"))

    d11 = get_json("/api/review/history?date=2026-12-11")
    br11 = d11["data"]["breadth"]
    rc11 = d11["recomputed"]
    ck("12-11 存档 61/12/180、重算 61/11/176、温度 56.2",
       (br11["up_limit"], br11["down_limit"], br11["flat"]) == (61, 12, 180) and
       (rc11["up_limit"], rc11["down_limit"], rc11["flat"]) == (61, 11, 176) and
       d11["derived"]["temp"]["value"] == 56.2,
       (br11, rc11, d11["derived"]["temp"]))

    d27 = get_json("/api/review/history?date=2026-11-27")
    ck("11-27 涨停 439 未回退", d27["data"]["breadth"]["up_limit"] == 439)
    return {"day": day, "hist_items": len(items), "meta": "ok"}


async def page_probe(pg, body_sel):
    return await pg.evaluate("""(bodySel) => {
      const q = s => document.querySelector(s);
      const qa = s => [...document.querySelectorAll(s)];
      const txt = s => { const e = q(s); return e ? e.innerText.replace(/\\s+/g, ' ').trim() : ''; };
      const tapBad = (roots) => {
        const bad = [];
        const sel = 'a,button,input,select,summary,.rvh-card,.rvh-cell,.rvh-dlist-item,.rvh-simc,[onclick]';
        roots.forEach(root => {
          if (!root) return;
          root.querySelectorAll(sel).forEach(e => {
            const cs = getComputedStyle(e);
            if (cs.display === 'none' || cs.visibility === 'hidden') return;
            const r = e.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) return;
            if (r.width < 44 || r.height < 44) {
              bad.push({cls: (e.className || e.tagName).toString().slice(0, 28),
                        txt: (e.innerText || '').trim().slice(0, 12),
                        w: Math.round(r.width), h: Math.round(r.height)});
            }
          });
        });
        return bad;
      };
      const canvasInfo = () => {
        const c = q('#rvhChart canvas');
        if (!c) return null;
        let nonEmpty = 0;
        try {
          const g = c.getContext('2d');
          const d = g.getImageData(0, 0, c.width, c.height).data;
          for (let i = 3; i < d.length; i += 4) if (d[i] > 0) nonEmpty++;
        } catch (e) {}
        return {w: c.width, h: c.height, nonEmpty};
      };
      const rs = bodySel === 'review'
        ? [document.getElementById('rvBody'), document.getElementById('rvMeta')]
        : [document.getElementById('rvhBody'), document.getElementById('rvhMeta')];
      return {
        meta: txt('#rvhMeta') || txt('#rvMeta'),
        kpiN: qa('.rvh-kpi').length,
        kpis: qa('.rvh-kpi').map(e => e.innerText.replace(/\\s+/g, ' ')),
        cellN: qa('.rvh-cell').length,
        cardN: qa('.rvh-card').length,
        qmarkCardN: qa('.rvh-card .rvh-q').length,
        sum1214: (q('.rvh-card[data-date="2026-12-14"] .sum') || {}).innerText || '',
        sum1214Title: (q('.rvh-card[data-date="2026-12-14"] .sum .rvh-q') || {}).title || '',
        sum1211: (q('.rvh-card[data-date="2026-12-11"] .sum') || {}).innerText || '',
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        tapBad: tapBad(rs),
        drawerOpen: !!q('.rvh-drawer.open'),
        drawerText: q('.rvh-drawer.open') ? q('.rvh-drawer.open').innerText.replace(/\\s+/g, ' ') : '',
        drawerTapBad: q('.rvh-drawer.open') ? tapBad([q('#rvhDrawerPanel')]) : [],
        hasChart: !!q('#rvhChart canvas'),
        canvas: canvasInfo(),
        fail: !!q('.rv-fail'),
        badge: txt('.rv-badge'),
        alert: txt('.rv-alert.on'),
        bodyText: txt('#' + (bodySel === 'review' ? 'rvBody' : 'rvhBody')),
        rvDate: txt('.rv-date'),
        rvHero: txt('.rv-hero'),
        rvCards: txt('.rv-grid'),
        rvCmp: txt('.rv-cmp'),
        rvAi: txt('.rv-ai'),
      };
    }""", body_sel)


async def shot_full(pg, name, desktop=False):
    if desktop:
        await pg.evaluate("""() => {
          if (document.getElementById('__shotfix')) return;
          const s = document.createElement('style'); s.id = '__shotfix';
          s.textContent = '#side,#topbar,.mnav{position:static!important}';
          document.head.appendChild(s);
        }""")
        await pg.wait_for_timeout(150)
    await pg.screenshot(path=os.path.join(OUT, name), full_page=True)
    if desktop:
        await pg.evaluate("()=>{const e=document.getElementById('__shotfix');if(e)e.remove();}")


async def desktop_history(b, res):
    print("== 桌面 · 复盘历史 ==")
    ctx = await b.new_context(viewport={"width": 1440, "height": 950})
    await ctx.add_init_script("try{localStorage.setItem('npTheme','light');localStorage.setItem('npSide','full')}catch(e){}")
    pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("PAGE " + str(e)[:180]))
    pg.on("console", lambda m: errs.append("C " + m.text[:180]) if m.type == "error" else None)
    reqs = []
    pg.on("request", lambda r: reqs.append(r.url) if "/api/review/history?date=" in r.url else None)

    await pg.goto(BASE + "/#rvhist", wait_until="domcontentloaded")
    await pg.wait_for_selector(".rvh-card", timeout=15000)
    await pg.wait_for_timeout(1200)
    p = await page_probe(pg, "rvhist")
    ck("历史页标题/统计/日历/卡片同口径 30 天",
       "近 30 个交易日" in p["meta"] and "近 30 日均值" in p["kpis"][0] and
       p["cellN"] == 30 and p["cardN"] == 30, (p["meta"], p["kpis"][0], p["cellN"], p["cardN"]))
    ck("历史页阶段带口径后缀（本页分段）", "本页分段" in p["kpis"][2])
    ck("历史页仓位 AI 主口径 + 模型参考仅参考",
       "AI 建议为主口径" in p["kpis"][3] and "仅作参考" in p["kpis"][3], p["kpis"][3])
    ck("历史卡片量能矛盾加 ? 标记且原文不改",
       p["qmarkCardN"] >= 2 and "放量" in p["sum1214"] and
       ("缩量" in p["sum1211"] or "放大" in p["sum1211"]) and "1.71万亿" in p["sum1211"] and
       "方向矛盾" in p["sum1214Title"], (p["qmarkCardN"], p["sum1214"], p["sum1211"], p["sum1214Title"]))
    ck("历史页桌面无横向溢出", p["overflow"] == 0, p["overflow"])

    # 搜索
    async def search(q):
        await pg.fill("#rvhQ", q)
        await pg.wait_for_timeout(250)
        return await pg.evaluate("()=>[...document.querySelectorAll('.rvh-card')].map(e=>e.dataset.date)")
    s1 = await search("小家电")
    s2 = await search("乘用车")
    s3 = await search("绝对不存在的搜索词zzz")
    ck("搜索『小家电』命中 2026-12-11", "2026-12-11" in s1, s1)
    ck("搜索『乘用车』命中 2026-12-14", "2026-12-14" in s2, s2)
    empty_txt = await pg.inner_text("#rvhList") if await pg.locator("#rvhList .rvh-empty").count() else ""
    ck("搜索不存在词显示无结果", not s3 and "没有符合条件" in empty_txt, (s3, empty_txt))
    await pg.click("#rvhReset")
    await pg.wait_for_timeout(250)

    # 抽屉：单次请求、详情数据
    reqs.clear()
    await pg.evaluate("()=>document.querySelector('.rvh-card[data-date=\"2026-12-14\"]').click()")
    await pg.wait_for_timeout(1300)
    p2 = await page_probe(pg, "rvhist")
    ck("点击卡片只请求一次 history?date=", len(reqs) == 1 and reqs[0].endswith("date=2026-12-14"), reqs)
    ck("抽屉详情：AI 建议仓位/模型参考仓位双列",
       "AI 建议仓位" in p2["drawerText"] and "模型参考仓位" in p2["drawerText"] and
       "6–7 成" in p2["drawerText"], p2["drawerText"][:200])
    ck("抽屉详情：连板率 28.6%（10/35）", "28.6%（10/35）" in p2["drawerText"])
    ck("抽屉详情：4+连板拆到具体板数（6板可核对）",
       "华新精科（4板）" in p2["drawerText"] and "西安饮食（6板）" in p2["drawerText"], p2["drawerText"][:500])
    ck("抽屉详情：梯队规则与 35 vs 52 差额说明",
       "差额 17 只" in p2["drawerText"] and "内置指数成分股池" in p2["drawerText"])
    ck("抽屉详情：delta 基期口径标注", "较前日·存档" in p2["drawerText"] and
       "delta 基期：上一存档交易日" in p2["drawerText"])
    ck("抽屉详情：阶段词带口径后缀（本页分段/上游6态）",
       "本页分段" in p2["drawerText"] and "上游6态" in p2["drawerText"])
    ck("抽屉详情：12-14 重算三家数和一致", "双口径对照" in p2["drawerText"] and "存档与重算完全一致" in p2["drawerText"])
    ck("抽屉详情：量能矛盾 ? 标记说明原文未改", "量能方向矛盾" in p2["drawerText"] or "存档原文未改" in p2["drawerText"])
    await pg.screenshot(path=os.path.join(OUT, "rvhist-desktop-drawer.png"))

    # 切换 12-11 看双口径修订
    await pg.evaluate("()=>{const e=document.querySelector('.rvh-dlist-item[data-date=\"2026-12-11\"]');if(e)e.click();}")
    await pg.wait_for_timeout(1000)
    t11 = (await page_probe(pg, "rvhist"))["drawerText"]
    ck("抽屉 12-11：存档 61/12/180、重算 61/11/176 同屏可见",
       all(x in t11 for x in ("61", "12", "180", "11", "176")), t11[:300])
    # 切换 12-10 看相似日后验 % 单位
    await pg.evaluate("()=>{const e=document.querySelector('.rvh-dlist-item[data-date=\"2026-12-10\"]');if(e)e.click();}")
    await pg.wait_for_timeout(1000)
    t10 = (await page_probe(pg, "rvhist"))["drawerText"]
    fwd_lines = re.findall(r"后3日\s+[+-]?[0-9.]+%[^后]*后5日\s+[+-]?[0-9.]+%", t10)
    ck("相似历史日后验补 % 单位", bool(fwd_lines), t10[t10.find("相似历史日"):t10.find("相似历史日") + 260])
    await pg.evaluate("()=>{const x=document.getElementById('rvhDClose');if(x)x.click();}")
    await pg.wait_for_timeout(400)

    # 截图正常桌面
    await shot_full(pg, "rvhist-desktop-light.png", desktop=True)

    # 三主题趋势图不空白
    res["themes"] = {}
    for th in ("dark", "glass"):
        for _ in range(2):
            if await pg.evaluate("()=>document.documentElement.dataset.theme") == th:
                break
            await pg.evaluate("()=>toggleTheme()")
            await pg.wait_for_timeout(650)
        await pg.wait_for_timeout(700)
        tp = await page_probe(pg, "rvhist")
        res["themes"][th] = tp["canvas"]
        ck(f"三主题趋势图非空白（{th}）", tp["hasChart"] and tp["canvas"] and tp["canvas"]["nonEmpty"] > 1000,
           tp["canvas"])
        await pg.screenshot(path=os.path.join(OUT, f"rvhist-theme-{th}.png"))
    for _ in range(2):
        if await pg.evaluate("()=>document.documentElement.dataset.theme") == "light":
            break
        await pg.evaluate("()=>toggleTheme()")
        await pg.wait_for_timeout(500)
    res["hist_errors"] = errs
    ck("历史页 console 0 错误", not errs, errs[:3])
    await ctx.close()


async def desktop_review(b, res):
    print("== 桌面 · 每日复盘 ==")
    ctx = await b.new_context(viewport={"width": 1440, "height": 950})
    await ctx.add_init_script("try{localStorage.setItem('npTheme','light');localStorage.setItem('npSide','full')}catch(e){}")
    pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("PAGE " + str(e)[:180]))
    pg.on("console", lambda m: errs.append("C " + m.text[:180]) if m.type == "error" else None)
    await pg.goto(BASE + "/#review", wait_until="domcontentloaded")
    await pg.wait_for_selector(".rv-kpi", timeout=15000)
    await pg.wait_for_timeout(1200)
    p = await page_probe(pg, "review")
    d = await pg.evaluate("()=>window.rvState && window.rvState.data")
    ck("每日页 5 指标卡 / 5 段 AI / 无失败卡",
       p["bodyText"].count("上证指数") >= 1 and await pg.locator(".rv-kpi").count() == 5 and
       await pg.locator(".rv-sec").count() == 5 and not p["fail"])
    ck("每日页温度如实显示（待固化或真值 55.4）",
       ("当日温度快照待固化" in p["rvHero"] and d["temp"]["value"] is None) or
       (d["temp"]["value"] is not None and f"{d['temp']['value']:.1f}" in p["rvHero"]), p["rvHero"][:240])
    ck("每日页仓位统一裁决文案",
       "AI 建议仓位为主口径，模型参考仓位仅作参考" in p["rvHero"], p["rvHero"][:300])
    ck("每日页风险区 warnings 不矛盾",
       "AI 建议仓位为主口径，模型参考仓位仅作参考" in p["rvAi"] and
       "以牛熊速查档位为准" not in p["rvAi"], p["rvAi"][-300:])
    hero_stage = await pg.evaluate("()=>{const e=document.querySelector('.rv-say .stage');return e?e.innerText.trim():''}")
    ai_concl = await pg.evaluate("()=>{const e=document.querySelector('.rv-ai .rv-sec .bd b');return e?e.innerText.trim():''}")
    ck("每日页标题与结论区同步改为缩量表述且不再出现放量普涨反包",
       "缩量" in hero_stage and "放量" not in hero_stage and hero_stage == ai_concl and
       "放量普涨反包" not in p["bodyText"] and "指数放量反包" not in p["rvHero"], (hero_stage, ai_concl))
    ck("每日页指标数字核对",
       all(x in p["bodyText"] for x in ("3,743", "1,673", "166", "52", "16", "14,895", "6")))

    # 海外补全 + 时间
    ov_card = await pg.evaluate("""()=>{
      const cards=[...document.querySelectorAll('.rv-card')];
      const c=cards.find(x=>x.innerText.includes('隔夜外围'));
      return c ? c.innerText.replace(/\\s+/g,' ') : '';
    }""")
    ck("每日页海外含原油/黄金/美元指数 + 数据时间",
       all(k in ov_card for k in ("NYMEX原油", "COMEX黄金", "美元指数")) and "数据时间" in ov_card, ov_card)
    weak = await pg.evaluate("""()=>{
      const h=[...document.querySelectorAll('.rv-card h4')].find(x=>x.innerText.includes('弱势题材'));
      return h ? h.parentElement.innerText.replace(/\\s+/g,' ') : '';
    }""")
    ck("弱势题材改名『板块内领涨』且仍显示辰奕智能",
       "板块内领涨" in weak and "领跌股" not in weak and "辰奕智能" in weak, weak[:200])
    ck("连板率 10/35 真实分母（非连板数/涨停数）",
       "（10/35）" in p["rvCards"] and "连板数 / 涨停数" not in p["bodyText"], p["rvCards"][:400])
    ck("梯队纳入规则与差额 + 4+ 逐只板数",
       "差额 17 只" in p["rvCards"] and "华新精科（4板）" in p["rvCards"] and
       "西安饮食（6板）" in p["rvCards"] and "内置指数成分股池" in p["rvCards"])
    ck("每日页阶段词带口径后缀（上游6态）", "上游6态" in p["rvHero"] and "上游6态" in p["rvCards"])
    ck("对比表连板率标百分点不标 +172%",
       "个百分点" in p["rvCmp"] and "172" not in p["rvCmp"], p["rvCmp"])
    ck("对比表 delta 标存档口径", "Δ（存档口径）" in p["rvCmp"])
    # 快讯
    news_items = await pg.evaluate("""()=>[...document.querySelectorAll('.rv-news-item')].map(e=>e.innerText.replace(/\\s+/g,' '))""")
    ck("快讯：埃克森美孚仅 1 条、标日期时间",
       sum("埃克森美孚" in x for x in news_items) == 1 and
       all(re.search(r"2026-\d\d-\d\d", x) and
           (re.search(r"2026-\d\d-\d\d \d\d:\d\d", x) or "时间未记录" in x)
           for x in news_items), news_items)
    more_before = await pg.locator(".rv-news-more").count()
    if more_before:
        await pg.locator(".rv-news-more").first.click()
        await pg.wait_for_timeout(200)
        opened = await pg.eval_on_selector(".rv-news-txt", "e=>e.classList.contains('open')")
        btn_txt = await pg.locator(".rv-news-more").first.inner_text()
        ck("快讯截断可展开/收起", opened and "收起" in btn_txt, (opened, btn_txt))
        await pg.locator(".rv-news-more").first.click()
    # AI 量能校正说明（不再只加 ? 兜底）
    ck("每日页 AI 量能校正说明（标题已改写）",
       "量能校正" in p["rvAi"] and await pg.locator(".rv-ai .rvh-q").count() == 0, p["rvAi"][:300])

    await shot_full(pg, "review-desktop-light.png", desktop=True)

    # 生成中/缓存降级页面不出现 500 失败页
    real = d
    gen = json.loads(json.dumps(real))
    gen["status"] = {"state": "generating", "label": "生成中", "cache_date": "2026-12-11",
                     "generated_at": None, "stale": True,
                     "note": "当日日线仍在同步或报告正在生成，先展示 2026-12-11 的上一份完整报告"}
    gen["date"] = "2026-12-11"
    gen["requested_date"] = "2026-12-14"
    await pg.route("**/api/review/day", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(gen)))
    await pg.evaluate("()=>loadReview(true)")
    await pg.wait_for_timeout(900)
    g = await page_probe(pg, "review")
    ck("模拟生成窗口：不出现失败/500 页，标生成中并展示上一份",
       not g["fail"] and "生成中" in g["badge"] and "上一份完整报告" in g["alert"] and
       g["badge"] and "2026-12-11" in g["rvDate"], (g["badge"], g["alert"], g["rvDate"]))
    await pg.screenshot(path=os.path.join(OUT, "review-desktop-generating.png"))
    await pg.unroute("**/api/review/day")

    # 失败自动重试 + 手动重试按钮
    _n = len(errs)
    st = {"n": 0}
    async def flaky(route):
        st["n"] += 1
        if st["n"] == 1:
            await route.abort()
        else:
            await route.continue_()
    await pg.route("**/api/review/day", flaky)
    await pg.evaluate("()=>{rvState.data=null;rvState.tries=0;loadReview(true)}")
    await pg.wait_for_timeout(900)
    first = await page_probe(pg, "review")
    first_btn = await pg.locator(".rv-fail button", has_text="立即重试").count()
    await pg.wait_for_timeout(3500)
    second = await page_probe(pg, "review")
    ck("失败有重试按钮 + 自动重试恢复",
       first["fail"] and first_btn == 1 and not second["fail"] and st["n"] >= 2,
       (first["fail"], first_btn, second["fail"], st["n"]))
    await pg.unroute("**/api/review/day")
    del errs[_n:]
    res["review_errors"] = errs
    ck("每日页 console 0 错误", not errs, errs[:3])
    await ctx.close()


async def mobile_pages(b, res):
    print("== 手机 390×844 · 两页 ==")
    for tag, hint in (("review", "#review"), ("rvhist", "#rvhist")):
        ctx = await b.new_context(viewport={"width": 390, "height": 844},
                                  is_mobile=True, has_touch=True, device_scale_factor=2)
        await ctx.add_init_script("try{localStorage.setItem('npTheme','light')}catch(e){}")
        pg = await ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append("PAGE " + str(e)[:180]))
        pg.on("console", lambda m: errs.append("C " + m.text[:180]) if m.type == "error" else None)
        await pg.goto(BASE + "/" + hint, wait_until="domcontentloaded")
        await pg.wait_for_timeout(4200)
        p = await page_probe(pg, tag)
        ck(f"手机 {tag} 无横向溢出", p["overflow"] == 0, p["overflow"])
        ck(f"手机 {tag} 点击区全部 ≥44px", not p["tapBad"], p["tapBad"][:8])
        if tag == "rvhist":
            rects = await pg.evaluate("""()=>({
              meta: (document.querySelector('#rvhMeta a')||{}).getBoundingClientRect().toJSON(),
              chk: (document.querySelector('#rvhExt')||{}).getBoundingClientRect().toJSON(),
              chkLabel: (document.querySelector('.rvh-chk')||{}).getBoundingClientRect().toJSON()
            })""")
            ck("历史页手机『今日复盘 →』≥44px",
               rects["meta"]["width"] >= 44 and rects["meta"]["height"] >= 44, rects["meta"])
            ck("历史页手机 checkbox 热区≥44px",
               rects["chk"]["width"] >= 44 and rects["chk"]["height"] >= 44, rects)
            await shot_full(pg, "rvhist-mobile-light.png")
            await pg.evaluate("()=>{const e=document.querySelector('.rvh-card');if(e)e.click();}")
            await pg.wait_for_timeout(1300)
            p2 = await page_probe(pg, "rvhist")
            ck("手机历史抽屉点击区全部 ≥44px", p2["drawerOpen"] and not p2["drawerTapBad"], p2["drawerTapBad"][:8])
            await pg.screenshot(path=os.path.join(OUT, "rvhist-mobile-drawer.png"))
        else:
            await shot_full(pg, "review-mobile-light.png")
        ck(f"手机 {tag} console 0 错误", not errs, errs[:3])
        res[f"mobile_{tag}_tapBad"] = p["tapBad"]
        res[f"mobile_{tag}_overflow"] = p["overflow"]
        await ctx.close()


async def main():
    res = {"api": api_checks()}
    async with async_playwright() as p:
        b = await p.chromium.launch()
        await desktop_history(b, res)
        await desktop_review(b, res)
        await mobile_pages(b, res)
        await b.close()
    print(f"\n{len(passes)}/{len(passes)+len(fails)} PASS" + ("" if not fails else f"  FAIL: {fails}"))
    with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as f:
        json.dump({"passes": len(passes), "fails": fails, "summary": {
            "themes": res.get("themes"), "mobile_review": res.get("mobile_review_overflow"),
            "mobile_rvhist": res.get("mobile_rvhist_overflow")}}, f, ensure_ascii=False, indent=1)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
