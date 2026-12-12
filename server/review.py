# -*- coding: utf-8 -*-
"""复盘助手（吞并自 stock-workspace-v3「A股复盘助手」）。

原项目是纯静态站：数据每天人工维护进 market-data.js（导致 undefined/日期错乱）。
本模块把它的「盘前/盘后复盘模板」改成全自动：每个数字都来自面板已有接口，
零人工维护、零静态数据文件。

五个维度：
  1. 大盘指数（ds.index_quotes，面板已有）
  2. 涨跌分布/涨跌停家数（westock.changedist，面板已有）
  3. 涨停梯队/连板率/最高板/情绪周期（复用 /api/limitup 的 lp 内部函数）
  4. 板块涨跌 Top/Bottom（westock.sector_rank，面板已有）
  5. 隔夜外围（新浪 int_ 美股三大指 + hf_ 原油/黄金，[7]=昨结算算涨跌幅）

财经日历/周末事件不做——面板无现成源，等真实需求再说。
"""
import json
import os
import time
from typing import Any, Dict, List, Optional

import requests

_OVERSEAS_URL = ("https://hq.sinajs.cn/list=int_dji,int_nasdaq,int_sp500,"
                 "int_hangseng,int_nikkei,int_ftse,hf_CHA50CFD,hf_CL,hf_GC,DINIW")
_OVERSEAS_TTL = 900          # 隔夜收盘数据，15 分钟缓存足够
overseas_cache: Dict[str, Any] = {"at": 0.0, "data": None}

# (code 后缀, 显示名, 类型)。int_=「名,价,涨跌额,涨跌幅」；hf_=[0]价 [7]昨结算；DINIW 只有价
_OVERSEAS_NAMES = {
    "int_dji": ("道琼斯", "int"), "int_nasdaq": ("纳斯达克", "int"),
    "int_sp500": ("标普500", "int"), "int_hangseng": ("恒生指数", "int"),
    "int_nikkei": ("日经225", "int"), "int_ftse": ("伦敦富时100", "int"),
    "hf_CHA50CFD": ("富时A50期货", "hf"), "hf_CL": ("NYMEX原油", "hf"),
    "hf_GC": ("COMEX黄金", "hf"), "DINIW": ("美元指数", "price"),
}

# (code, 显示名)，顺序即展示顺序
_INDEX_KEYS = ("sh000001", "sz399001", "sz399006", "sh000688")


def _indices() -> List[Dict[str, Any]]:
    """四大指数 + 两市成交额。index_quotes 的 amount 单位是万元 → 亿。"""
    import datasource as ds
    out: List[Dict[str, Any]] = []
    total_amount = 0.0
    try:
        for q in (ds.index_quotes() or []):
            if q.get("code") in _INDEX_KEYS:
                out.append({"code": q["code"], "name": q.get("name"),
                            "price": q.get("price"), "change_pct": q.get("change_pct")})
            if q.get("code") in ("sh000001", "sz399001") and q.get("amount"):
                total_amount += float(q["amount"])
    except Exception:
        pass
    return out + ([{"code": "amount", "name": "两市成交额",
                    "price": round(total_amount / 1e4, 0) if total_amount else None,
                    "change_pct": None}] if total_amount else [])


def _breadth() -> Dict[str, Any]:
    try:
        import westock
        d = westock.changedist() or {}
        return {"up": d.get("up"), "down": d.get("down"), "flat": d.get("flat"),
                "up_limit": d.get("up_limit"), "down_limit": d.get("down_limit"),
                "up_ratio": d.get("up_ratio"),
                # 量能方向校验要用：当前成交额与环比增减（亿元）。拿不到为 None。
                "turnover_yi": d.get("turnover_yi"),
                "turnover_delta_yi": d.get("turnover_delta_yi")}
    except Exception:
        return {}


_rows_cache: Dict[str, Any] = {"at": 0.0, "rows": None}


def _market_rows():
    """等价 app.MARKET.ensure() 的轻量版（app 循环依赖不能 import，60s 小缓存）。"""
    import datasource as ds
    now = time.time()
    if _rows_cache["rows"] and now - _rows_cache["at"] < 60:
        return _rows_cache["rows"]
    rows = ds.pool_rows("all") or []
    if rows:
        _rows_cache["at"], _rows_cache["rows"] = now, rows
    return rows


def _ladder() -> Dict[str, Any]:
    """复用 /api/limitup 的缓存管线（ensure_cached 首跑 ~9s，之后走缓存）。"""
    try:
        import limitup as lp
        import market_phase as mp
        import sqlite3
        import store
        rows = _market_rows()
        if not rows:
            return {}
        cached = lp.ensure_cached(rows, 200)
        data = lp.build_ladder(rows, limit=200, board_cache=cached, background=False)
        conn = sqlite3.connect(store.DB_PATH, timeout=15.0)
        try:
            ph = mp.get_phase_data(conn)
        finally:
            conn.close()
        ldr = data.get("ladder") or {}
        return {
            "up_count": sum(len(v) for v in ldr.values()),
            "rate": data.get("rate"), "max_height": data.get("max_height"),
            "phase": ph.get("phase"), "phase_ready": bool(ph.get("ready")),
            "ladder": {k: {"count": len(v), "names": [x.get("name") for x in v][:6]}
                       for k, v in ldr.items()},
        }
    except Exception as e:
        return {"error": str(e)}


def _sectors(n: int = 6) -> Dict[str, Any]:
    try:
        import westock
        items = (westock.sector_rank(200) or [])
        items = [x for x in items if x.get("change_pct") is not None]
        items.sort(key=lambda x: x["change_pct"], reverse=True)
        fmt = lambda x: {"name": x.get("name"), "chg": x.get("change_pct"),
                         "leader": (x.get("leader") or {}).get("name")
                         if isinstance(x.get("leader"), dict) else x.get("leader")}
        return {"top": [fmt(x) for x in items[:n]],
                "bottom": [fmt(x) for x in items[-n:][::-1]]}
    except Exception:
        return {}


def _overseas() -> List[Dict[str, Any]]:
    """新浪 int_（美股三大指：名,价,涨跌额,涨跌幅）+ hf_（商品：[0]现价 [7]昨结算）。"""
    now = time.time()
    if overseas_cache["data"] is not None and now - overseas_cache["at"] < _OVERSEAS_TTL:
        return overseas_cache["data"]
    out: List[Dict[str, Any]] = []
    try:
        r = requests.get(_OVERSEAS_URL, timeout=8,
                         headers={"Referer": "https://finance.sina.com.cn"})
        for line in r.text.splitlines():
            if "=\"" not in line:
                continue
            key, _, val = line.partition("=\"")
            val = val.rstrip("\";")
            code = key.replace("var hq_str_", "")
            hit = _OVERSEAS_NAMES.get(code)
            if not hit:
                continue
            nm, kind = hit
            f = val.split(",")
            if kind == "int":                    # 名,价,涨跌额,涨跌幅
                if not f or not f[1]:
                    continue                     # DAX 等偶发空串：跳过不占位
                out.append({"name": nm, "price": _f(f[1]) if len(f) > 1 else None,
                            "change_pct": _f(f[3]) if len(f) > 3 else None})
            elif kind == "hf":
                price, settle = _f(f[0]) if f else None, _f(f[7]) if len(f) > 7 else None
                pct = round((price - settle) / settle * 100, 2) \
                    if price and settle and abs((price - settle) / settle) < 0.12 else None
                out.append({"name": nm, "price": price, "change_pct": pct})
            else:                                # 美元指数：只有价，没有昨收
                out.append({"name": nm, "price": _f(f[1]) if len(f) > 1 else None,
                            "change_pct": None})
    except Exception:
        pass
    # 空结果不能按正常 TTL 缓存：启动预热时新浪可能限流一次，若把 [] 当有效
    # 缓存写进去，之后 15 分钟整页外围都是空的。失败只压 60 秒，尽快重试。
    overseas_cache["at"] = now if out else now - _OVERSEAS_TTL + 60
    overseas_cache["data"] = out
    return out


def _funds(n: int = 5) -> Dict[str, Any]:
    """行业主力资金净流入/流出 TOP（sector_rank 已有 main_net，单位万元 → 亿）。"""
    try:
        import westock
        items = [x for x in (westock.sector_rank(200) or [])
                 if x.get("main_net") is not None]
        items.sort(key=lambda x: x["main_net"], reverse=True)
        fmt = lambda x: {"name": x.get("name"), "net": round(x["main_net"] / 1e4, 2)}
        return {"in": [fmt(x) for x in items[:n]],
                "out": [fmt(x) for x in items[-n:][::-1]]}
    except Exception:
        return {}


def _lhb(n: int = 5) -> List[Dict[str, Any]]:
    """龙虎榜亮点：净买额 TOP（东财源，元 → 亿）。"""
    try:
        import westock as wst
        try:
            items = (wst.lhb_em(limit=n * 2) or {}).get("items") or []
        except Exception:
            items = wst.lhb_market(n * 2) or []
        out = []
        for x in items:
            nb = x.get("net_buy")
            out.append({"name": x.get("name"), "net": round(nb / 1e8, 2) if nb else None,
                        "chg": x.get("change_pct"),
                        "reason": (x.get("reason") or "")[:40]})
            if len(out) >= n:
                break
        return out
    except Exception:
        return []


def _news(n: int = 6) -> List[Dict[str, Any]]:
    """当日快讯（sector_verify 已有流，取头几条当复盘佐证）。"""
    try:
        import sector_verify as sv
        out = []
        for it in (sv._load_news(24) or []):
            c = (it.get("content") or "").strip()
            if not c or c[:60] in {o["text"][:60] for o in out}:
                continue
            tone = (it.get("sentiment") or {}).get("tone", "neutral")
            out.append({"text": c[:90], "tone": tone})
            if len(out) >= n:
                break
        return out
    except Exception:
        return []


def _f(x) -> Optional[float]:
    try:
        v = float(x)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def build() -> Dict[str, Any]:
    idx = _indices()
    br = _breadth()
    ld = _ladder()
    sec = _sectors()
    ov = _overseas()
    fd = _funds()
    lb = _lhb()
    nw = _news()
    ok = bool(idx or br or ov)
    return {"ok": ok, "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "indices": idx, "breadth": br, "ladder": ld,
            "sectors": sec, "overseas": ov,
            "funds": fd, "lhb": lb, "news": nw,
            "missing": [k for k, v in (("指数", idx), ("涨跌分布", br),
                                       ("涨停梯队", ld if "error" not in ld else None),
                                       ("板块", sec), ("外围", ov)) if not v]}


# ==================== AI 复盘解读 ====================
# 原站「市场定调/主线逻辑」是人工写的；我们没有人工，用面板已有的 LLM 通道
# 把上面五维数据 + 当日快讯生成文字。失败/未启用一律降级为 reason，不崩页面。

_AI_TTL = 1800                                  # 半天内看几次都命中缓存，不重复烧 Token
_ai_cache: Dict[str, Any] = {"date": "", "at": 0.0, "data": None}


def _prev_snapshot() -> List[str]:
    """取昨日固化报告的摘要行，喂给 AI 做与前日对比（学原站「较X暴增/锐减」文风）。"""
    import json as _json
    lst = _load_daily()
    if not lst:
        return []
    cur = _data_date()
    # 最近一条早于当前数据交易日的存档（节假日自动回退到上一个交易日）
    rec = next((x for x in reversed(lst) if x.get("date") < cur), None)
    if not rec:
        return []
    d = rec.get("data") or {}
    L = [f"【前一交易日 {rec.get('date')} 数据对比】"]
    idxs = {x.get("name"): x for x in (d.get("indices") or [])}
    parts = []
    for nm in ("上证指数", "深证成指", "创业板指"):
        x = idxs.get(nm)
        if x:
            parts.append(f"{nm}{x['change_pct']:+.2f}%")
    amt = idxs.get("两市成交额")
    if amt:
        parts.append(f"成交 {amt['price']:.0f} 亿")
    br = d.get("breadth") or {}
    if br:
        parts.append(f"涨跌 {br.get('up')}:{br.get('down')}、涨停 {br.get('up_limit')}、跌停 {br.get('down_limit')}")
    ld = d.get("ladder") or {}
    if ld and not ld.get("error"):
        parts.append(f"最高 {ld.get('max_height')} 板、连板率 {ld.get('rate', 0) * 100:.1f}%、情绪「{ld.get('phase')}」")
    if parts:
        L.append("  " + "，".join(parts))
    sec = d.get("sectors") or {}
    if sec.get("top"):
        L.append("  领涨：" + "，".join(f"{x['name']}({x['chg']:+.2f}%)" for x in sec["top"][:4] if x.get("name")))
    prev_ai = rec.get("ai") or {}
    if prev_ai.get("stage"):
        L.append(f"  前日情绪定位：「{prev_ai['stage']}」")
    return L if len(L) > 1 else []


def _ai_prompt(d: Dict[str, Any], news_lines: List[str]) -> str:
    L = ["【指数】"]
    for x in d.get("indices") or []:
        if x["name"] == "两市成交额":
            L.append(f"两市成交额 {x['price']:.0f} 亿")
        else:
            L.append(f"{x['name']} {x['price']}（{x['change_pct']:+.2f}%）")
    br = d.get("breadth") or {}
    if br:
        L.append(f"【涨跌分布】上涨 {br.get('up')} / 下跌 {br.get('down')} / 平盘 {br.get('flat')}；"
                 f"涨停 {br.get('up_limit')} 家，跌停 {br.get('down_limit')} 家")
    ld = d.get("ladder") or {}
    if ld and not ld.get("error"):
        L.append(f"【涨停梯队】连板率 {ld.get('rate', 0) * 100:.1f}%，最高 {ld.get('max_height')} 板，"
                 f"情绪周期「{ld.get('phase')}」；各梯队龙头：" +
                 "；".join(f"{k}:{','.join(v.get('names') or [])}" for k, v in (ld.get("ladder") or {}).items()))
    sec = d.get("sectors") or {}
    if sec.get("top"):
        L.append("【领涨板块】" + "，".join(f"{x['name']}({x['chg']:+.2f}%,龙头 {x['leader']})"
                                          for x in sec["top"] if x.get("name")))
    if sec.get("bottom"):
        L.append("【领跌板块】" + "，".join(f"{x['name']}({x['chg']:+.2f}%)" for x in sec["bottom"] if x.get("name")))
    ov = d.get("overseas") or []
    if ov:
        L.append("【隔夜外围】" + "，".join(f"{x['name']} {x['price']}({(x['change_pct'] or 0):+.2f}%)" for x in ov))
    if news_lines:
        L.append("【当日快讯（供参考，可能不全）】")
        L.extend("  - " + n for n in news_lines)
    L.extend(_prev_snapshot())
    L.append("\n基于以上数据写当日复盘，学下面这套模板文风："
             "①量价结构命名（如《放量反包》《缩量分化》《放量杀跌》）；"
             "②与前一日对比（涨停较昨日暴增/锐减、量能较昨日放大/缩量，基于对比数据，没有对比数据就不写）；"
             "③主线给逻辑归因（优先用当日快讯当催化线索，快讯里没有的催化宁可不写，不要编）。"
             "不预测涨跌、不荐股。只输出 JSON 块，不要额外文字，schema：\n"
             '{"stage":"情绪定位一句话≤20字（如：放量普涨反包·情绪修复·双主线共振）",'
             '"summary":"一段话总评≤150字：指数与量价结构命名+涨跌分布与前日对比+资金与主线结构",'
             '"mainlines":[{"name":"主线名≤16字","note":"≤70字：涨幅/龙头/资金/逻辑归因"}]（2-3条，按资金强度排序），'
             '"advice":{"position":"仓位建议≤60字，须给区间和依据",'
             '"rhythm":"节奏与方向≤60字：聚焦什么方向、回避什么",'
             '"risk":"风控≤60字：具体回避哪几类"},'
             '"variables":[{"name":"明日变量≤20字","reason":"≤70字：现状+若A则B、若B则C"}]（3条，按重要性排，第1条name前缀【最大】、第2条【次大】）}')
    return "\n".join(L)


def _parse_pct_range(txt: Optional[str]):
    """把「5–7 成」「50%~70%」「七成」解析成 (lo, hi) 小数。解析不了返回 None。"""
    import re
    if not txt:
        return None
    t = str(txt)
    cn = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*[%~]?\s*[-–—~至到]\s*([0-9]+(?:\.[0-9]+)?)\s*(成|%)", t)
    if m:
        lo, hi, u = float(m.group(1)), float(m.group(2)), m.group(3)
        k = 10.0 if u == "成" else 100.0
        return lo / k, hi / k
    m = re.search(r"([一二三四五六七八九十])\s*[-–—~至到]\s*([一二三四五六七八九十])\s*成", t)
    if m:
        return cn.get(m.group(1), 0) / 10.0, cn.get(m.group(2), 0) / 10.0
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(成|%)", t)
    if m:
        v = float(m.group(1)) / (10.0 if m.group(2) == "成" else 100.0)
        return v, v
    m = re.search(r"([一二三四五六七八九十])\s*成", t)
    if m:
        v = cn.get(m.group(1), 0) / 10.0
        return v, v
    return None


def _band_if_cached():
    """牛熊档位：只在行情缓存已热时取，绝不在复盘接口里触发一次全量拉取。

    market_overview() 冷启动要跑 CLI（几十秒到几分钟）。复盘页打开时先请求
    /api/review（会预热缓存），随后 /api/review/analyze 才能免费拿到档位；
    直接单独命中 analyze 时宁可不加这条提示，也不把接口拖死。
    """
    try:
        import bullbear
        import westock
        if westock._cache_get("mktov", 300) is None:
            return None
        bb = bullbear.score(westock.market_overview())
        return bb.get("band") if bb.get("ok") else None
    except Exception:
        return None


def _consistency_warnings(out: Dict[str, Any], d: Dict[str, Any]) -> List[str]:
    """AI 复盘生成后的数字一致性校验（P0-4②）。

    只做两件事，都可核对：
      1) 仓位建议与「牛熊速查」六档区间比对，偏离超过 5 个百分点就标注；
      2) 量能方向与两市成交额环比比对；同段同时出现「放量」「缩量」也算矛盾。
    不重写 AI 正文（那是另一套成本与不确定性），而是在建议上方给出黄色提示，
    并明确「以结构化数据为准」。
    """
    warns: List[str] = []
    br = d.get("breadth") or {}
    band = None
    try:
        band = _band_if_cached()
    except Exception:
        band = None
    pos = _parse_pct_range((out.get("advice") or {}).get("position"))
    if pos and band:
        lo, hi = pos
        blo, bhi = float(band.get("pos_lo") or 0), float(band.get("pos_hi") or 0)
        if hi < blo - 0.05 or lo > bhi + 0.05:
            warns.append(
                "仓位建议 %d%%~%d%% 与牛熊速查档位「%s」不一致，以牛熊速查档位为准。"
                % (round(lo * 100), round(hi * 100), band.get("pos_text") or "—"))
        else:
            # 区间只是「擦边」重叠（如 5–7 成 vs 30%~50% 只共享 50% 这一个点）时
            # 上面那条不报，但两处给用户的感觉仍是两套建议。用中枢差再兜一层。
            mid_d = abs((lo + hi) / 2 - (blo + bhi) / 2)
            if mid_d >= 0.15:
                warns.append(
                    "仓位建议 %d%%~%d%%（中枢 %d%%）与牛熊速查档位「%s」（中枢 %d%%）中枢相差 %d 个百分点，"
                    "两处口径不一致，建议以牛熊速查档位为准。"
                    % (round(lo * 100), round(hi * 100), round((lo + hi) * 50),
                       band.get("pos_text") or "—", round((blo + bhi) * 50), round(mid_d * 100)))
    delta = br.get("turnover_delta_yi")
    turn = br.get("turnover_yi")
    text = " ".join([str(out.get("stage") or ""), str(out.get("summary") or "")])
    if delta is not None:
        try:
            delta = float(delta)
            turn = float(turn) if turn else 0.0
            significant = (turn > 0 and abs(delta) / turn >= 0.02) or abs(delta) >= 500
            says_up = ("放量" in text) or ("放大" in text)
            says_down = ("缩量" in text) or ("萎缩" in text)
            if says_up and says_down:
                warns.append("同一段复盘同时出现「放量」与「缩量」，量能方向自相矛盾。")
            if significant and says_up and delta < 0:
                warns.append("复盘写「放量」，但两市成交额较上一交易日减少 %.0f 亿。" % abs(delta))
            if significant and says_down and delta > 0:
                warns.append("复盘写「缩量」，但两市成交额较上一交易日增加 %.0f 亿。" % delta)
        except Exception:
            pass
    return warns


def analyze(d: Dict[str, Any]) -> Dict[str, Any]:
    """生成 AI 复盘文字；缓存按交易日 + 30 分钟 TTL，降级返回 reason。"""
    import json as _json
    import re as _re
    today = time.strftime("%Y-%m-%d")
    if (_ai_cache["data"] is not None and _ai_cache["date"] == today
            and time.time() - _ai_cache["at"] < _AI_TTL):
        return dict(_ai_cache["data"], cached=True)
    # 当日快讯当佐证（拿不到不影响，LLM 会被叮嘱不编）
    news_lines: List[str] = []
    try:
        import sector_verify as sv
        for it in (sv._load_news(24) or [])[:8]:
            c = (it.get("content") or "").strip()
            if c:
                news_lines.append(c[:80])
    except Exception:
        pass
    try:
        import llm_client
        sys_p = ("你是严谨的 A 股复盘作者。输入是结构化行情数据。"
                 "按 user 消息里给出的 JSON schema 输出，只输出 JSON 块，不要额外文字。")
        text = llm_client.chat([{"role": "system", "content": sys_p},
                                {"role": "user", "content": _ai_prompt(d, news_lines)}],
                               max_tokens=1000, temperature=0.3)
        m = _re.search(r"```json\s*(.*?)```", text, _re.S)
        cand = m.group(1) if m else text
        try:
            obj = _json.loads(cand.strip())
        except Exception:
            m2 = _re.search(r"\{.*\}", cand, _re.S)
            obj = _json.loads(m2.group(0)) if m2 else {}

        def s(k, hi):
            v = obj.get(k)
            return v.strip()[:hi] if isinstance(v, str) and v.strip() else None

        def lines(v, n, hi_name, hi_note):
            out = []
            for x in (v or [])[:n]:
                if isinstance(x, dict) and x.get("name"):
                    out.append({"name": str(x["name"]).strip()[:hi_name],
                                "note": str(x.get("note") or x.get("reason") or "").strip()[:hi_note]})
            return out or None

        adv_in = obj.get("advice") if isinstance(obj.get("advice"), dict) else {}
        advice = {k: (str(adv_in.get(k)).strip()[:60] if isinstance(adv_in.get(k), str) and adv_in.get(k).strip() else None)
                  for k in ("position", "rhythm", "risk")}
        # 旧四字段兜底：老格式 / 模型没给全时能降级显示
        stage = s("stage", 20)
        summary = s("summary", 160) or s("takeaway", 160)
        ml = lines(obj.get("mainlines"), 3, 16, 70)
        var = lines(obj.get("variables"), 3, 24, 70)
        if not stage and not summary:
            return {"ok": False, "reason": "AI 输出不过格式（缺 stage/summary），未采用"}
        out = {"ok": True, "stage": stage, "summary": summary, "mainlines": ml,
               "advice": advice if any(advice.values()) else None,
               "variables": var,
               # 兼容旧字段（watch 由 variables 折出，takeaway=summary）
               "takeaway": summary, "risk": advice.get("risk"),
               "watch": [x["name"] for x in var][:2] if var else [],
               "generated_at": time.strftime("%Y-%m-%d %H:%M:%S")}
        # P0-4②：数字一致性校验（仓位 / 量能方向），结果给前端显示黄色提示
        try:
            w = _consistency_warnings(out, d)
            if w:
                out["warnings"] = w
        except Exception as e:
            print(f"[review] 一致性校验失败（忽略）：{e}")
        _ai_cache.update({"date": today, "at": time.time(), "data": out})
        return dict(out, cached=False)
    except Exception as e:
        return {"ok": False, "reason": str(e)}


# ==================== 每日固化（收盘后一份，幂等落库） ====================
# 用户要求：每天收盘后出一份复盘报告（数据 + AI 解读），跑完就缓存，
# 页面读缓存不再重复现算。存 meta JSON 列表（同 crowding/buffett 模式，
# 不建新表，上限 400 行 = 一年多）。
#
# 固化时机两条路，互为冗余：
#   · 懒触发 —— 收盘后任何人打开复盘页，build() 落当日；
#   · 日循环线程 —— app startup 起每小时整点查一次「已过 15:10 且今日未固化」。
# 盘中（15:05 前）一律实时现算、不落库——盘中数据定格没有意义。

K_REVIEW_DAILY = "review_daily_json"
_CAPTURE_AFTER = "15:05"          # 收盘 15:00 留 5 分钟给数据收尾


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def _is_trading_day(d) -> bool:
    """周末 + 法定休市日 → False。与 limitup/_trading_day 同一口径。"""
    if d.weekday() >= 5:
        return False
    try:
        import holidays as hol
        return not hol.is_market_holiday(d.isoformat())
    except Exception:
        return True


def _data_date() -> str:
    """固化/读取应挂的交易日：盘前（<09:15）挂上一交易日；周末/节假日回退。

    2026-12-12 修复：旧实现只看「是不是周末」，于是周六 15:05 之后仍会固化一份
    挂周六的记录（历史里出现 12-05 / 12-06 两条，涨停数还完全相同）。
    """
    import datetime as _dt
    d = _dt.date.today()
    if time.strftime("%H:%M") < "09:15":
        d -= _dt.timedelta(days=1)
    for _ in range(20):
        if _is_trading_day(d):
            break
        d -= _dt.timedelta(days=1)
    return d.strftime("%Y-%m-%d")


def _after_close() -> bool:
    return time.strftime("%H:%M") >= _CAPTURE_AFTER


def _frozen() -> bool:
    """读缓存的窗口：收盘后到次日开盘前（凌晨看的是昨晚的报告，不是实时）。"""
    return _after_close() or time.strftime("%H:%M") < "09:15"


def _load_daily() -> List[Dict[str, Any]]:
    import json as _json
    import store as _st
    try:
        lst = _json.loads(_st.meta_get(K_REVIEW_DAILY, "[]") or "[]")
    except Exception:
        return []
    # 按日去重（保留同日最后一条）：早期版本在并发/重复触发下append 过重复行
    seen: Dict[str, Dict[str, Any]] = {}
    for x in lst:
        if x.get("date"):
            seen[x["date"]] = x
    return list(seen.values())


def _save_daily(lst: List[Dict[str, Any]]) -> None:
    import json as _json
    import store as _st
    _st.meta_set(K_REVIEW_DAILY, _json.dumps(lst[-400:], ensure_ascii=False))


def daily_record(date: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """取某天的固化记录；缺省取「数据所属交易日」（盘前=上一交易日）。没有返回 None。"""
    date = date or _data_date()
    for x in _load_daily():
        if x.get("date") == date:
            return x
    return None


def capture(d: Optional[Dict[str, Any]] = None, ai: Optional[Dict[str, Any]] = None,
            force: bool = False) -> Optional[Dict[str, Any]]:
    """固化今天：数据 + AI 解读合并进一条记录（按日幂等；ai 可后补）。

    force=True 供「重新生成」用；默认当日已固化则只补缺失的 ai 字段。
    """
    today = _data_date()                    # 盘前 force 固化的也是上一交易日的数据
    if not _after_close() and not force:
        return None
    # 非交易日不固化（P0-4③）：周六/周日/节假日 15:05 后也不该生成一份「当天」记录。
    # 日期由 _data_date() 回退到最近交易日；这里再拦一次，避免 force 之外的路径漏网。
    if not force:
        import datetime as _dt
        if not _is_trading_day(_dt.date.today()):
            return None
    lst = _load_daily()
    rec = next((x for x in lst if x.get("date") == today), None)
    if d is None and (rec is None or force):
        d = build()                     # force 或首固：重建数据（新维度要进来）
        rec = {"date": today, "data": d, "ai": None, "at": int(time.time())}
        lst.append(rec)
    if d is not None:
        rec["data"] = d
    if ai is not None:
        rec["ai"] = ai
    elif rec.get("ai") is None:
        try:
            import llm_client
            if llm_client.is_ready():
                rec["ai"] = analyze(rec.get("data") or {})
        except Exception:
            pass                      # AI 失败不阻断固化，事后 /analyze 可补
    rec["at"] = int(time.time())
    _save_daily(lst)
    try:
        _note_vendor(today, (rec.get("data") or {}).get("breadth") or {})
    except Exception:
        pass
    return rec


def daily_history(n: int = 10) -> List[Dict[str, Any]]:
    """最近 n 天固化记录摘要（倒序），给前端「历史复盘」。"""
    return [{"date": x.get("date"),
             "at": x.get("at"),
             "has_ai": bool(x.get("ai")),
             "phase": ((x.get("data") or {}).get("ladder") or {}).get("phase"),
             "up_limit": ((x.get("data") or {}).get("breadth") or {}).get("up_limit"),
             # 存档的三个口径数字，供前端与「重算值」并列对照
             "breadth": {k: ((x.get("data") or {}).get("breadth") or {}).get(k)
                         for k in ("up", "down", "flat", "up_limit", "down_limit")}}
            for x in _load_daily()[-n:]][::-1]


# ---------------------------------------------------------------- 历史口径重算
# 为什么要有「重算值」：存档是当天 15:05 固化的快照，供应商收盘后还会修订
# （典型：12-11 存档平盘 180，次日同口径只有 176）。存档不能改——AI 正文与
# 那组数字配套生成，改数字会让正文更对不上，也毁掉可审计性。所以并列展示：
# 存档保持原样，旁边给一行「按本地日线重算」的对照值，注明修订来源。
#
# 重算口径：本地 daily_bars 的收盘价 vs 交易所涨停价（round(昨收×(1±限幅),2)，
# 主板 10% / 双创 20% / 北交所 30%）。实测 12-11 复现出「涨停 61 / 跌停 12」，
# 与存档完全一致；平盘算 176，正是供应商修订后的值。
_RECOMP_CACHE: Dict[str, Any] = {}

# 供应商（腾讯自选股/交易所）盘后修订过的当日口径，按数据日留档。
# 本地日线能复现「涨停 61 / 跌停 12」，但供应商最新修订是「跌停 11」；
# 历史复盘要跟当日页同一口径，所以这里按日缓存供应商值，有则优先用。
_VENDOR_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "data", "breadth_vendor.json")


def _vendor_all() -> Dict[str, Any]:
    try:
        with open(_VENDOR_PATH, encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def _note_vendor(date: str, br: Dict[str, Any]) -> None:
    if not date or not br or br.get("down_limit") is None:
        return
    m = _vendor_all()
    cur = {"up": br.get("up"), "down": br.get("down"), "flat": br.get("flat"),
           "up_limit": br.get("up_limit"), "down_limit": br.get("down_limit"),
           "at": int(time.time())}
    if m.get(date) == cur:
        return
    m[date] = cur
    try:
        tmp = _VENDOR_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, _VENDOR_PATH)
    except Exception:
        pass


def _limit_pct_rd(code: str) -> float:
    c = code.replace("sh", "").replace("sz", "").replace("bj", "")
    if code.startswith("bj"):
        return 30.0
    if c.startswith(("300", "301", "302", "688", "689")):
        return 20.0
    return 10.0


def _r2(x: float) -> float:
    from decimal import Decimal, ROUND_HALF_UP
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def recompute_breadth(dates: List[str]) -> Dict[str, Dict[str, Any]]:
    """用本地日线重算若干交易日的涨跌家数（一次 SQL，结果进程内缓存）。"""
    import datetime as _dt
    import sqlite3
    import store

    want = [d for d in dict.fromkeys(dates or []) if d and d not in _RECOMP_CACHE]
    if want:
        try:
            start = (min(_dt.date.fromisoformat(d) for d in want) -
                     _dt.timedelta(days=25)).isoformat()
            end = max(want)
            ph = ",".join("?" * len(want))
            sql = ("WITH x AS (SELECT code, date, close, "
                   "LAG(close) OVER (PARTITION BY code ORDER BY date) AS prev "
                   "FROM daily_bars WHERE date >= ? AND date <= ?) "
                   "SELECT date, code, close, prev FROM x "
                   "WHERE date IN (%s) AND prev > 0 AND close > 0" % ph)
            conn = sqlite3.connect(store.DB_PATH, timeout=25.0)
            try:
                rows = conn.execute(sql, [start, end] + want).fetchall()
            finally:
                conn.close()
            acc: Dict[str, Dict[str, int]] = {}
            for d, code, close, prev in rows:
                a = acc.setdefault(d, {"up": 0, "down": 0, "flat": 0,
                                       "up_limit": 0, "down_limit": 0, "total": 0})
                a["total"] += 1
                L = _limit_pct_rd(code)
                if abs(close - _r2(prev * (1 + L / 100.0))) < 0.005:
                    a["up_limit"] += 1
                if abs(close - _r2(prev * (1 - L / 100.0))) < 0.005:
                    a["down_limit"] += 1
                if close > prev:
                    a["up"] += 1
                elif close < prev:
                    a["down"] += 1
                else:
                    a["flat"] += 1
            vend = _vendor_all()
            for d in want:
                base = acc.get(d) or {}
                v = vend.get(d)
                if base and isinstance(v, dict) and v.get("down_limit") is not None:
                    base = dict(base)
                    for k in ("up", "down", "flat", "up_limit", "down_limit"):
                        if v.get(k) is not None:
                            base[k] = v[k]
                    base["vendor"] = True
                _RECOMP_CACHE[d] = base
        except Exception as e:                  # noqa: BLE001
            print(f"[review] 历史口径重算失败（不影响存档展示）：{type(e).__name__}: {e}")
            for d in want:
                _RECOMP_CACHE.setdefault(d, {})
    return {d: _RECOMP_CACHE.get(d) or {} for d in dates or []}


def selfcheck() -> int:
    fails = 0

    def ok(label, cond):
        nonlocal fails
        print(f"  {'✅' if cond else '❌'} {label}")
        if not cond:
            fails += 1

    ok("build() 返回 ok", build()["ok"] is True)
    d = build()
    ok("四大指数+成交额齐全", len(d["indices"]) >= 5
       and d["indices"][-1]["name"] == "两市成交额")
    ok("涨跌分布含涨跌停家数", d["breadth"].get("up_limit") is not None)
    ok("梯队含最高板与阶段", d["ladder"].get("max_height") is not None
       and d["ladder"].get("phase") is not None)
    ok("板块 Top/Bottom 各若干", len(d["sectors"].get("top", [])) > 0
       and len(d["sectors"].get("bottom", [])) > 0)
    ok("外围三大指+双商品", len(d["overseas"]) >= 5
       and all(x.get("price") for x in d["overseas"]))
    ov = d["overseas"]
    oils = [x for x in ov if x["name"] == "NYMEX原油"]
    ok("商品涨跌幅在 ±12% 内", not oils or abs(oils[0]["change_pct"] or 0) <= 12)
    return fails
