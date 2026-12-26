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
import re
import threading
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


def _breadth_pick(d: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """westock.changedist() 原始返回 → 复盘存档的 breadth 结构。"""
    d = d or {}
    return {"up": d.get("up"), "down": d.get("down"), "flat": d.get("flat"),
            "up_limit": d.get("up_limit"), "down_limit": d.get("down_limit"),
            "up_ratio": d.get("up_ratio"),
            # 量能方向校验要用：当前成交额与环比增减（亿元）。拿不到为 None。
            "turnover_yi": d.get("turnover_yi"),
            "turnover_delta_yi": d.get("turnover_delta_yi")}


def _breadth_ok(br: Optional[Dict[str, Any]]) -> bool:
    """涨跌家数要点是否齐（涨/跌家数与涨跌停均有值才算取到）。"""
    br = br or {}
    return all(br.get(k) is not None for k in ("up", "down", "up_limit", "down_limit"))


def _breadth_same_day(today: str) -> bool:
    """changedist() 现在取到的数据是否就是 `today` 当天的收盘/盘后快照。

    changedist 无日期字段，但它的口径是「盘前（<09:15）为上一交易日收盘快照、
    交易时段为今日实时、收盘后为今日收盘」。所以：
      · 盘前（<09:15）：前一天（today 的次日早上）拿到的是 today 的收盘快照 → 可以补；
      · 交易时段：拿到的是今天实时 → 只有 today == 今天才能补；
      · 收盘后（>=15:05）：today == 今天才补；否则（次日 09:15~15:05）不补。
    用日期比较即可，不依赖上游字段：today 必须是「_data_date()」当前指向的日期。
    """
    return today == _data_date()


def _breadth() -> Dict[str, Any]:
    """取涨跌分布（westock.changedist）。

    2026-12-17 故障：15:36 固化时 CLI 返回空/超时，旧实现只调一次、异常还
    吞成 {}，固化仍照常写库 → 12-17 存档 breadth 八项全 null（市场温度/牛熊
    速查当时也只有 changedist 这一条依赖，同样空）。修复：失败重试一次（间隔
    1.5s），仍失败打日志并把空结构显式返回，让 capture 能感知后择机补数。
    """
    import westock
    if not westock.CLI_AVAILABLE:
        return _breadth_local()
    last_err = ""
    for attempt in range(2):
        try:
            d = westock.changedist() or {}
            br = _breadth_pick(d)
            if _breadth_ok(br):
                return br
            last_err = f"changedist 返回不完整 keys={sorted(d.keys())}"
        except Exception as e:                       # noqa: BLE001
            last_err = f"{type(e).__name__}: {e}"
        if attempt == 0:
            time.sleep(1.5)
    print(f"[review] 涨跌分布取数失败（已重试 1 次）：{last_err}")
    return _breadth_local()


def _breadth_local() -> Dict[str, Any]:
    """westock CLI / 东财不可达时，用内置股票池的实时快照本地统计涨跌家数。"""
    rows = _market_rows()
    if rows:
        up = down = flat = up_limit = down_limit = 0
        for r in rows:
            cp = r.get("change_pct")
            if cp is None:
                continue
            cp = float(cp)
            if cp > 0:
                up += 1
            elif cp < 0:
                down += 1
            else:
                flat += 1
            lim = _limit_pct_rd(r.get("code", ""))
            if cp >= lim - 0.2:
                up_limit += 1
            elif cp <= -(lim - 0.2):
                down_limit += 1
        total = up + down + flat
        br = {"up": up, "down": down, "flat": flat,
              "up_limit": up_limit, "down_limit": down_limit,
              "up_ratio": round(up / total * 100, 2) if total else None,
              "turnover_yi": None, "turnover_delta_yi": None}
        if _breadth_ok(br):
            return br
    return _breadth_pick({})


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


_LADDER_RULE_TEXT = (
    "梯队纳入规则：以内置指数成分股池（约 3800 只）实时行情识别涨停"
    "（ST 按 5% 限幅，其余主板 10%/双创 20%/北交所 30%，按涨幅排序取前 200 只）"
    "后按连板天数分组；连板率 = 连板家数（2 板及以上）/ 梯队纳入数，"
    "分母不是全市场涨停家数。"
)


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
        up_count = sum(len(v) for v in ldr.values())
        n_lb = sum(len(v) for k, v in ldr.items() if k != "首板")
        return {
            "up_count": up_count,
            "rate": data.get("rate"), "max_height": data.get("max_height"),
            "rate_num": n_lb, "rate_den": up_count,
            "ladder_rule": _LADDER_RULE_TEXT,
            "phase": ph.get("phase"), "phase_ready": bool(ph.get("ready")),
            "ladder": {k: {"count": len(v),
                           "names": [x.get("name") for x in v][:6],
                           "stocks": [{"name": x.get("name"), "code": x.get("code"),
                                       "board_days": x.get("board_days")}
                                      for x in v[:10]]}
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


def _news_norm(s: str) -> str:
    """快讯归一化：去标点/空白/大小写，保留汉字字母数字。"""
    return re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", s or "").lower()


def _news_similar(a: str, b: str):
    """两条快讯是否在讲同一件事。

    返回 (是否重复, 相似度)。用字符二元组：
      - 包含关系直接判重（同一稿的标题/正文摘要）；
      - 一字二元组 Jaccard ≥ 0.45，或较短文本被包含比例（containment）≥ 0.6 判重
        （2026-12-14 实测：埃克森美孚 450 亿美元 LNG 两条不同措辞的稿件
        jaccard=0.21、containment=0.64，可合并；其它不相关快讯 containment 多 <0.3）。
    """
    na, nb = _news_norm(a), _news_norm(b)
    if not na or not nb:
        return False, 0.0
    if na in nb or nb in na:
        return True, 1.0
    if len(na) < 8 or len(nb) < 8:
        return False, 0.0
    ga = {na[i:i + 2] for i in range(len(na) - 1)}
    gb = {nb[i:i + 2] for i in range(len(nb) - 1)}
    if not ga or not gb:
        return False, 0.0
    inter = len(ga & gb)
    jac = inter / len(ga | gb)
    con = inter / min(len(ga), len(gb))
    return (jac >= 0.45 or con >= 0.60), max(jac, con)


def _news_item(text: str, tone: str, ts: Optional[int] = None) -> Dict[str, Any]:
    """统一快讯对象：全文 + 时间戳 + 日期 + 时分（前端据此标时间、截断展开）。"""
    ts = int(ts) if ts else None
    date = time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else None
    hm = time.strftime("%H:%M", time.localtime(ts)) if ts else None
    return {"text": (text or "").strip(), "tone": tone or "neutral",
            "ts": ts, "date": date, "time": hm}


def _news_dedup(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for it in items:
        text = (it.get("text") or "").strip()
        if not text:
            continue
        if any(_news_similar(text, o.get("text") or "")[0] for o in out):
            continue
        out.append(it)
    return out


def _news(n: int = 8) -> List[Dict[str, Any]]:
    """当日快讯（sector_verify 已有流，取头几条当复盘佐证）。

    2026-12-14：保留全文（不截 90 字，前端可展开）、带 pub_ts/date/time，
    语义去重（不同媒体对同一事件的两条稿只留一条）。
    """
    try:
        import sector_verify as sv
        out: List[Dict[str, Any]] = []
        for it in (sv._load_news(24) or []):
            c = (it.get("content") or "").strip()
            if not c:
                continue
            tone = (it.get("sentiment") or {}).get("tone", "neutral")
            cand = _news_item(c, tone, it.get("pub_ts"))
            if any(_news_similar(c, o["text"])[0] for o in out):
                continue
            out.append(cand)
            if len(out) >= n:
                break
        return out
    except Exception:
        return []


def _overseas_at() -> Optional[str]:
    at = overseas_cache.get("at")
    if not at or (overseas_cache.get("data") is None):
        return None
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(at))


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
            "overseas_at": _overseas_at() or time.strftime("%Y-%m-%d %H:%M:%S"),
            "overseas_note": "新浪财经外盘报价：美股三大指/亚太/A50期货/原油/黄金/美元指数（美元指数源仅最新价无涨跌）",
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
             "①量价结构命名（如《放量反包》《缩量分化》《普涨修复》），"
             "但「放量/缩量」必须与两市成交额环比方向一致：成交额较前一日减少只能写缩量，"
             "增加只能写放量，同一段不要同时出现放量与缩量；"
             "②与前一日对比（涨停较昨日暴增/锐减、量能较昨日放大/缩量，基于对比数据，没有对比数据就不写）；"
             "③主线给逻辑归因（优先用当日快讯当催化线索，快讯里没有的催化宁可不写，不要编）。"
             "不预测涨跌、不荐股。只输出 JSON 块，不要额外文字，schema：\n"
             '{"stage":"情绪定位一句话≤20字（如：缩量普涨·情绪修复·双主线共振）",'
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


_POS_RULING = "AI 建议仓位为主口径，模型参考仓位仅作参考"


def _volume_delta_info(d: Dict[str, Any],
                       prev_data: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """成交额环比方向（用于拦截 AI 的量能措辞矛盾）。

    优先取 breadth 里 vendor 给的 turnover_yi / turnover_delta_yi（12-14 起）；
    老存档没有这两个字段时，用当日档与上一存档档的两市成交额差兜底。
    """
    br = d.get("breadth") or {}
    delta = _f(br.get("turnover_delta_yi"))
    turn = _f(br.get("turnover_yi"))
    basis = "breadth"
    if delta is None and prev_data:
        cur_amt = _amt_yi({"data": d})
        prev_amt = _amt_yi({"data": prev_data})
        if cur_amt is not None and prev_amt is not None:
            delta = round(cur_amt - prev_amt, 2)
            turn = cur_amt
            basis = "archive_amount"
    if delta is None:
        return None
    if turn is None:
        turn = _amt_yi({"data": d})
    prev_amt = (turn - delta) if (turn is not None) else None
    pct = round(delta / prev_amt * 100, 2) if prev_amt else None
    direction = 1 if delta > 0 else (-1 if delta < 0 else 0)
    significant = bool(abs(delta) >= 100 or (turn and abs(delta) / turn >= 0.01))
    return {"delta": round(float(delta), 2), "pct": pct, "amount": turn,
            "prev_amount": prev_amt, "direction": direction,
            "significant": significant, "basis": basis}


def _volume_conflict_in(text: Optional[str],
                        info: Optional[Dict[str, Any]]) -> List[str]:
    """返回文本与成交额方向冲突的类型列表：both / wrong_up / wrong_down。"""
    if not text or not info or not info.get("significant") or not info.get("direction"):
        return []
    says_up = ("放量" in text) or ("放大" in text)
    says_down = ("缩量" in text) or ("萎缩" in text) or ("缩小" in text)
    out: List[str] = []
    if says_up and says_down:
        out.append("both")
    if info["direction"] < 0 and says_up:
        out.append("wrong_up")
    if info["direction"] > 0 and says_down:
        out.append("wrong_down")
    return out


def _rewrite_volume_text(text: Optional[str], info: Optional[Dict[str, Any]]) -> Optional[str]:
    """按成交额真实方向改写量能措辞（只改「放量/缩量」类词，不动其它内容）。"""
    if not text or not info or not info.get("direction"):
        return text
    if info["direction"] < 0:
        pairs = (("放量", "缩量"), ("放大", "缩小"))
    else:
        pairs = (("缩量", "放量"), ("萎缩", "放大"), ("缩小", "放大"))
    out = text
    for a, b in pairs:
        out = out.replace(a, b)
    return out


def _data_stage_title(d: Dict[str, Any], info: Optional[Dict[str, Any]]) -> str:
    """数据归纳标题兜底：量价词 + 涨跌结构 + 上游情绪（≤20 字）。"""
    br = d.get("breadth") or {}
    up, dn = br.get("up") or 0, br.get("down") or 0
    tot = up + dn
    ratio = (up / tot) if tot else 0
    if ratio >= 0.6:
        move = "普涨"
    elif ratio <= 0.4:
        move = "普跌"
    else:
        move = "分化"
    vol = ""
    if info and info.get("significant") and info.get("direction"):
        vol = "缩量" if info["direction"] < 0 else "放量"
    ph = ((d.get("ladder") or {}).get("phase"))
    ph_cn = {"ice": "冰点", "ignite": "启动", "rally": "主升",
             "climax": "高潮", "ebb": "退潮", "repair": "修复"}.get(ph or "", "")
    title = f"{vol}{move}"
    if ph_cn:
        title += f"·{ph_cn}"
    title += "·数据归纳"
    return title[:20]


def _volume_guard_ai(out: Dict[str, Any], d: Dict[str, Any],
                     prev_data: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """生成后量能矛盾拦截（2026-12-14 新增）。

    校验 stage/summary 里的放量/缩量与成交额环比方向；矛盾时直接改写措辞，
    若改写后仍矛盾则把标题降级为数据归纳标题。不再依赖一致性提示兜底。
    返回执行的检查信息（供审计/测试），没有成交额数据时返回 None。
    """
    info = _volume_delta_info(d, prev_data)
    if not info:
        return None
    rewritten = False
    # 标题字段兼容：老/新模型可能给 stage 或 title，二者视为同一标题
    if not out.get("stage") and out.get("title"):
        out["stage"] = out.get("title")
    title0 = out.get("title") or out.get("stage")
    stage0, summary0 = out.get("stage"), out.get("summary")
    if _volume_conflict_in(stage0, info):
        out["stage"] = _rewrite_volume_text(stage0, info)
        rewritten = True
    if _volume_conflict_in(title0, info) and out.get("title") is not None:
        new_title = _rewrite_volume_text(title0, info)
        if _volume_conflict_in(new_title, info):
            new_title = _data_stage_title(d, info)
        out["title"] = new_title
        rewritten = True
    if _volume_conflict_in(summary0, info):
        out["summary"] = _rewrite_volume_text(summary0, info)
        rewritten = True
    # 改写后仍冲突（理论少见）：标题降级为数据归纳；summary 冲突则按方向置空量能词
    if _volume_conflict_in(out.get("stage"), info):
        out["stage"] = _data_stage_title(d, info)
        rewritten = True
    if _volume_conflict_in(out.get("title"), info):
        out["title"] = _data_stage_title(d, info)
        rewritten = True
    if _volume_conflict_in(out.get("summary"), info):
        out["summary"] = _rewrite_volume_text(out.get("summary"), info)
        if _volume_conflict_in(out.get("summary"), info):
            out["summary"] = (out.get("summary") or "").replace("放量", "").replace("缩量", "")
    # 兼容字段同步
    if out.get("takeaway") == summary0 and out.get("summary") != summary0:
        out["takeaway"] = out.get("summary")
    chk = {"delta": info["delta"], "pct": info["pct"],
           "direction": info["direction"], "rewritten": rewritten,
           "title_before": title0, "title_after": out.get("stage"),
           "stage_before": stage0, "stage_after": out.get("stage")}
    out["volume_check"] = chk
    return chk


def _correct_ai_for_view(ai: Dict[str, Any], d: Dict[str, Any],
                         prev_data: Optional[Dict[str, Any]] = None) -> tuple:
    """每日页展示层：历史存档标题/摘要量能矛盾时按成交额方向校正（不改存档原文）。

    返回 (corrected_ai, corrected_bool)。
    """
    if not ai:
        return ai, False
    info = _volume_delta_info(d, prev_data)
    if not info:
        return ai, False
    out = dict(ai)
    changed = False
    for k in ("stage", "title", "summary", "takeaway"):
        txt = out.get(k)
        if not txt or not _volume_conflict_in(str(txt), info):
            continue
        new = _rewrite_volume_text(str(txt), info)
        if _volume_conflict_in(new, info):
            if k in ("stage", "title"):
                new = _data_stage_title(d, info)
            else:
                new = (new or "").replace("放量", "").replace("缩量", "")
        out[k] = new
        changed = True
    if changed and ai.get("takeaway") == ai.get("summary") and out.get("takeaway") != out.get("summary"):
        out["takeaway"] = out.get("summary")
    return out, changed


def _consistency_warnings(out: Dict[str, Any], d: Dict[str, Any]) -> List[str]:
    """AI 复盘生成后的数字一致性校验（P0-4②，2026-12-14 口径统一）。

    只做两件事，都可核对：
      1) 仓位建议与模型参考仓位（牛熊六档）比对，偏离时按全站统一裁决提示：
         「AI 建议仓位为主口径，模型参考仓位仅作参考」；
      2) 量能方向与两市成交额环比比对；同段同时出现「放量」「缩量」也算矛盾。
    新生成的文案已在 analyze() 里做量能拦截改写；这里保留给历史存档读取时复核。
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
                "AI 建议仓位 %d%%~%d%% 与模型参考仓位「%s」（牛熊档位）不一致；%s。"
                % (round(lo * 100), round(hi * 100), band.get("pos_text") or "—", _POS_RULING))
        else:
            # 区间只是「擦边」重叠（如 5–7 成 vs 30%~50% 只共享 50% 这一个点）时
            # 上面那条不报，但两处给用户的感觉仍是两套建议。用中枢差再兜一层。
            mid_d = abs((lo + hi) / 2 - (blo + bhi) / 2)
            if mid_d >= 0.15:
                warns.append(
                    "AI 建议仓位 %d%%~%d%%（中枢 %d%%）与模型参考仓位「%s」（中枢 %d%%）中枢相差 %d 个百分点；%s。"
                    % (round(lo * 100), round(hi * 100), round((lo + hi) * 50),
                       band.get("pos_text") or "—", round((blo + bhi) * 50), round(mid_d * 100),
                       _POS_RULING))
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
        stage = s("stage", 20) or s("title", 20)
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
        # 2026-12-14：量能矛盾拦截必须发生在落库/展示之前（改写或降级标题），
        # 不能靠 warnings 兜底。
        try:
            prev = _prev_rec(_data_date())
            _volume_guard_ai(out, d, (prev or {}).get("data"))
        except Exception as e:
            print(f"[review] 量能矛盾拦截失败（忽略）：{e}")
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
# 收盘后日线要等 15:30 那次同步跑完（约 15:33）才有当日行；早于这个时点固化
# 会把「上一交易日的宽度」挂到「今天」的日期上，比不固化更糟。所以生成前先
# 确认当日日线真的落库了（见 _bars_ready）。
_BARS_READY_AFTER = "15:40"
_CAP_LOCK = threading.RLock()
_CAP_BUSY = threading.Lock()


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


def _bars_ready(date: Optional[str] = None) -> bool:
    """当日日线是否已落库（≥3000 只才算），用于挡住「15:05-15:33 固化半截数据」。

    查询失败时退回时间兜底（15:40 之后视为就绪），不因为查库出错就永远不固化。
    """
    d = date or _data_date()
    try:
        import store as _st
        row = _st._conn().execute(
            "select count(*) from daily_bars where date=?", (d,)).fetchone()
        return bool(row and row[0] >= 3000)
    except Exception:
        return time.strftime("%H:%M") >= _BARS_READY_AFTER


def latest_cached() -> Optional[Dict[str, Any]]:
    """最近一份「有 data」的存档，供接口出错时兜底返回上一份完整报告。"""
    for x in reversed(_all_recs()):
        if isinstance(x.get("data"), dict) and x["data"].get("ok"):
            return x
    return None


def _prev_rec(cur_date: str) -> Optional[Dict[str, Any]]:
    """cur_date 之前最近一条存档（节假日自动跨过）。"""
    for x in reversed(_all_recs()):
        if (x.get("date") or "") < cur_date and isinstance(x.get("data"), dict):
            return x
    return None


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
        # 当日日线还没落库（15:30 同步前的窗口）就不固化：否则会把上一交易日
        # 的宽度/涨停挂到今天的日期上。等 5 分钟后的下一轮再试。
        if not _bars_ready(today):
            return None
        # 2026-12-17 故障：涨跌分布取不到（changedist 空/超时）也不该落一份
        # 八项全 null 的存档——那份存档被冻结后当天页面就永远缺宽度（还要人工
        # 回填）。所以：当日还没有存档、且 d 里的 breadth 要点不全时先不固化，
        # 等下一轮（5 分钟后）重新 build。已有存档的补数走 _capture_locked。
        ex = next((x for x in _load_daily() if x.get("date") == today), None)
        if ex is None:
            has_br = _breadth_ok((d or {}).get("breadth")) if d is not None else True
            if not has_br:
                print(f"[review] {today} 固化推迟：涨跌分布为空（等下一轮重试）")
                return None
    # 单飞：预热线程与用户请求可能同时进来，重复 capture 会 append 重复行
    # （历史里曾出现过同日两条）。锁的粒度是整段固化，内部没有再次进 capture 的路径。
    # 2026-12-14：再加一把非阻塞状态锁，让并发请求在生成期直接回落上一份完整缓存
    # 并标「生成中」，而不是排队等或重复进入固化。
    if not _CAP_BUSY.acquire(blocking=False):
        return None
    try:
        with _CAP_LOCK:
            return _capture_locked(d, ai, force, today)
    finally:
        _CAP_BUSY.release()


def is_generating() -> bool:
    """当前是否有固化/重建在进行（供接口在生成窗口标注 stale/生成中）。"""
    return _CAP_BUSY.locked()


def _capture_locked(d: Optional[Dict[str, Any]], ai: Optional[Dict[str, Any]],
                    force: bool, today: str) -> Optional[Dict[str, Any]]:
    lst = _load_daily()
    rec = next((x for x in lst if x.get("date") == today), None)
    # 2026-12-14 故障修复：旧写法是 `if d is None and (rec is None or force)`，
    # 于是「调用方传了 d（/api/review 就是这样）且当日还没记录」时 rec 仍是 None，
    # 下一行 rec["data"] = d 直接 TypeError → 接口 500。
    # 正确语义：记录不存在就新建（用传入的 d，或重建）；存在时只在传了 d / force 时覆盖。
    touched = False
    if rec is None:
        if d is None:
            d = build()                 # 首固：重建数据（新维度要进来）
        rec = {"date": today, "data": d, "ai": None, "at": int(time.time())}
        lst.append(rec)
        touched = True
    elif d is not None:
        rec["data"] = d
        touched = True
    elif force:
        rec["data"] = build()
        touched = True
    if ai is not None:
        rec["ai"] = ai
        touched = True
    elif rec.get("ai") is None:
        try:
            import llm_client
            if llm_client.is_ready():
                rec["ai"] = analyze(rec.get("data") or {})
                touched = bool(rec.get("ai"))
        except Exception:
            pass                      # AI 失败不阻断固化，事后 /analyze 可补
    # 2026-12-17 故障补数：存档已存在但涨跌分布全 null（固化时 changedist 取数
    # 失败，例如 12-17 15:36 那次），下一轮（预热线程每 5 分钟/每小时）再来时
    # 现取一次 changedist 补齐「当日仍有效」的空广度——但必须先确认取到的是
    # 同一交易日的数据（盘后到次日 09:15 前 changedist 仍是当日收盘快照）；
    # 次日盘中再取就是今天的数据，绝不能挂到昨天日期上。补齐后只改 breadth。
    if not _breadth_ok((rec.get("data") or {}).get("breadth")) and _breadth_same_day(today):
        try:
            br = _breadth()
            if _apply_breadth(rec, br, "changedist_retry"):
                touched = True
                _RECOMP_CACHE.pop(today, None)
                print(f"[review] {today} 涨跌分布已补数：up={br.get('up')} down={br.get('down')} "
                      f"flat={br.get('flat')} 涨停={br.get('up_limit')} 跌停={br.get('down_limit')}")
        except Exception as e:                      # noqa: BLE001
            print(f"[review] {today} 涨跌分布补数失败（下一轮再试）：{e}")
    # 「生成于」只在真的写入新数据/AI 时更新。否则小时巡检与重启会把时间戳
    # 一遍遍刷新，看起来像每天重算了很多次。
    if touched or rec.get("at") is None:
        rec["at"] = int(time.time())
    # 固化时顺手写派生字段（温度/仓位/摘要/连板高度/涨跌家数/成交额），
    # 让「今天」这一条与历史 30 条结构一致，不用等下次回填。
    try:
        _persist_derived(rec)
    except Exception as e:
        print(f"[review] 派生字段写入失败（不影响固化）：{e}")
    _save_daily(lst)
    try:
        _note_vendor(today, (rec.get("data") or {}).get("breadth") or {})
    except Exception:
        pass
    return rec


def _persist_derived(rec: Dict[str, Any]) -> None:
    """给单条记录写 derived（口径与 backfill 完全一致，避免两处逻辑漂移）。"""
    bb = _bb_map()
    temp = _temp_of(rec, bb)
    band = _band_of_score(temp.get("value"))
    br = _br(rec)
    amt = _amt_yi(rec)
    sh = _mkt_index(rec)
    _get_derived(rec, {
        "temp": temp,
        "pos_text": (band or {}).get("pos_text") or temp.get("pos_text"),
        "band": (band or {}).get("name"),
        "ai_one": _ai_sentence(rec.get("ai") or {}),
        "max_height": _ld(rec).get("max_height"),
        "rate": _ld(rec).get("rate"),
        "amount": amt,
        "up": br.get("up"), "down": br.get("down"), "flat": br.get("flat"),
        "up_limit": br.get("up_limit"), "down_limit": br.get("down_limit"),
        "sh_pct": (sh or {}).get("change_pct"),
        "sh_close": (sh or {}).get("price"),
        "backfilled_at": int(time.time()),
        "derive_version": _CYCLE_RULE_VERSION,
    })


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


# ---------------------------------------------------------------- 涨跌分布空档补数
# 2026-12-17 故障：15:36 固化时 westock.changedist() 没取到（CLI 空/超时），
# `_breadth()` 把异常吞成 {}，build() 靠指数仍 ok=True，固化照常写库 →
# 12-17 存档 breadth 八项全 null、derived 涨跌家数也全 null。之后当天再没人
# 补数（capture 按日幂等直接返回已有记录），页面永远缺宽度。
# 修复（三层）：
#   1) _breadth() 失败重试一次并打日志；
#   2) capture() 新建存档时要求 breadth 要点齐全，否则推迟到下一轮；
#   3) 存档已有但 breadth 为空时，_capture_locked 在「changedist 仍是同一交易日」
#      的前提下现取补齐（只改 breadth，不动其它字段）。
# 历史空档（如 12-17）用 repair_breadth() 从「当日 market_overview 接口返回的
# changedist 真值」回填，并把真值写入 breadth_vendor.json 供重算口径对齐。
def _apply_breadth(rec: Dict[str, Any], br: Dict[str, Any], source: str) -> bool:
    """把一份涨跌分布写进存档：只改 data.breadth（8 项），并刷新派生字段。"""
    if not isinstance(rec, dict) or not _breadth_ok(br):
        return False
    d = dict(rec.get("data") or {})
    old = d.get("breadth") or {}
    new = _breadth_pick(br)
    if old == new:
        return False
    d["breadth"] = new
    rec["data"] = d
    rec["breadth_repaired"] = {"at": int(time.time()), "source": source}
    try:
        _persist_derived(rec)
    except Exception as e:                          # noqa: BLE001
        print(f"[review] 补数后派生字段写入失败（忽略）：{e}")
    return True


def repair_breadth(date: str, br: Dict[str, Any], source: str = "manual",
                   note_vendor: bool = True, force: bool = False) -> Dict[str, Any]:
    """回填某日存档的空涨跌分布（幂等）。

    br: 该日 changedist 真值（up/down/flat/up_limit/down_limit/up_ratio/
        turnover_yi/turnover_delta_yi 八项）。
    默认只补「存档 breadth up/down 为 null」的记录；已有数值的存档不覆盖
    （存档可审计），除非调用方显式传 force=True（用于人工确认过的修订）。
    """
    if not _breadth_ok(br):
        return {"ok": False, "date": date, "reason": "传入的涨跌分布不完整（up/down/up_limit/down_limit 缺失）"}
    lst = _load_daily()
    rec = next((x for x in lst if x.get("date") == date), None)
    if rec is None:
        return {"ok": False, "date": date, "reason": "该日没有固化存档"}
    cur = (rec.get("data") or {}).get("breadth") or {}
    if not force and cur.get("up") is not None and cur.get("down") is not None:
        # 已有数值：不覆盖，返回现状（存档可审计，人工修订不在这个入口里做）
        return {"ok": True, "date": date, "changed": False,
                "reason": "存档已有涨跌家数，不覆盖", "breadth": cur}
    changed = _apply_breadth(rec, br, source)
    if changed:
        _save_daily(lst)
        if note_vendor:
            try:
                _note_vendor(date, (rec.get("data") or {}).get("breadth") or {})
            except Exception:
                pass
        _RECOMP_CACHE.pop(date, None)
    return {"ok": True, "date": date, "changed": changed,
            "breadth": (rec.get("data") or {}).get("breadth")}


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
                if base:
                    # 2026-12-14：total 必须与展示的三家数同口径同口径。
                    # 本地日线样本 5559 只（缺 23 只停牌/无昨收），供应商修订后的
                    # 涨+跌+平=5582；旧实现只覆盖五项家数没重算 total，出现
                    # total=5559 与三家数和 5582 打架。这里统一重算，另保留样本行数。
                    base["sample_total"] = base.get("total")
                    total = sum(int(base.get(k) or 0) for k in ("up", "down", "flat"))
                    if total:
                        base["total"] = total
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


# ============================================================================
# 复盘历史页派生指标（2026-12-13 重做）
# ============================================================================
# 设计原则（与全站口径一致，别在这里发明数字）：
#   1) 只派生、不改写。存档里的 breadth（up/down/flat/up_limit/down_limit）是当天
#      15:05 固化快照，一律原样返回；派生值另存在 rec["derived"]，带口径字段。
#   2) 温度优先用真值。bullbear_daily 表里每天收盘后落的 13 维加权分是唯一真值；
#      只有它缺那天才按涨跌停结构估算，并且估算值必须带 estimated=True 让前端标「估算」。
#   3) 推导不出来的字段返回 None，前端显示「—」。绝不为了填满卡片去编数字。
#
# 「情绪周期分段」有两套，页面必须说清是哪套：
#   · phase   —— 上游 market_phase 给的 6 态（冰点/启动/主升/高潮/退潮/修复），
#                存档里本来就有，是「当天」的状态判定；
#   · cycle   —— 本模块按温度 30 日分位 + 涨跌停结构做的事件分段
#                （冰点→启动→高潮→退潮→修复），是「一段一段」的走势分段。
#   两者不互相替代：phase 回答今天什么状态，cycle 回答现在处在哪一段。

_CYCLE_RULE_VERSION = "v1-20261213"
_CYCLE_STAGES = ("冰点", "启动", "高潮", "退潮", "修复")


def _get_derived(rec: Dict[str, Any], value: Any = "", *, merge: bool = True) -> Dict[str, Any]:
    """读/写 rec['derived']。value 为 '' 时只读。"""
    d = rec.get("derived")
    if not isinstance(d, dict):
        d = {}
    if value != "":
        if merge and isinstance(value, dict):
            d.update(value)
        else:
            d = value
        rec["derived"] = d
    return d


def _ld(rec: Dict[str, Any]) -> Dict[str, Any]:
    return (rec.get("data") or {}).get("ladder") or {}


def _br(rec: Dict[str, Any]) -> Dict[str, Any]:
    return (rec.get("data") or {}).get("breadth") or {}


def _amt_yi(rec: Dict[str, Any]) -> Optional[float]:
    """两市成交额（亿）。存档里 indices 末尾那条 code=amount 就是它。"""
    for x in (rec.get("data") or {}).get("indices") or []:
        if x.get("code") == "amount" and x.get("price") is not None:
            try:
                return float(x["price"])
            except (TypeError, ValueError):
                return None
    return None


def _mkt_index(rec: Dict[str, Any], code: str = "sh000001") -> Optional[Dict[str, Any]]:
    for x in (rec.get("data") or {}).get("indices") or []:
        if x.get("code") == code:
            return x
    return None


def _temp_of(rec: Dict[str, Any], bb_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """温度：真值 > 估算 > None。

    估算公式（页面会标「估算」，并注明样本仅 30 天）：
      基准 = 25 + 涨停占比 × 40 + 上涨占比 × 30   （涨停占比封顶 20%，防止极端日把分数顶满）
      修正 = 跌停占比超过 5% 的部分反向扣分
    只用当天涨跌结构。这是文件末尾回填后靠 29 天真值做校准时定的系数，
    误差见 /api/review/backfill 的校验输出（平均绝对误差约 8 分，足够分档但不精确）。
    """
    d = rec.get("date")
    hit = bb_map.get(d) or {}
    if hit.get("score") is not None:
        return {"value": hit["score"], "source": "bullbear_daily",
                "estimated": False, "band": hit.get("band"),
                "pos_text": hit.get("pos_text")}
    br = _br(rec)
    up, dn, flat = br.get("up"), br.get("down"), br.get("flat")
    total = sum(v for v in (up, dn, flat) if isinstance(v, (int, float)))
    if not total or br.get("up_limit") is None:
        return {"value": None, "source": "unavailable", "estimated": False}
    # 2026-12-13 实测结论（写在这里免得后人再试一遍）：
    # 拿 29 天真值做回归，用涨跌结构拟温度最好只能到 r≈0.58、MAE≈4.6（log 涨停 +
    # 上涨占比 + log 跌停），而且温度实际只落在 33~64 的窄带里——涨停 439 那天
    # 真值也才 53.6。说明 13 维温度主要由估值/技术维度决定，涨跌家数推不出来。
    # 所以这里**不给估算值**，只返回 missing，让页面显示「—」并说明原因；
    # 卡片上改用不依赖温度的「情绪分位」（见 derive_all 里的 sent）表达冷热。
    return {"value": None, "source": "missing_bullbear",
            "estimated": False,
            "reason": "该日牛熊温度快照缺失（bullbear_daily 无此日）",
            "note": "涨跌结构无法可靠反推 13 维温度（实测相关系数仅约 0.58），故不估算"}


def _band_of_score(v: Optional[float]) -> Optional[Dict[str, Any]]:
    if v is None:
        return None
    try:
        import bullbear
        return bullbear.band_of(float(v))
    except Exception:
        return None


def _ai_sentence(ai: Dict[str, Any]) -> Optional[str]:
    """AI 一句话摘要：取 summary 首句；没有 summary 用 stage 兜底。"""
    if not ai:
        return None
    s = (ai.get("summary") or "").strip()
    if s:
        import re
        m = re.split(r"[。！？!?；;]", s)
        first = next((x.strip() for x in m if x.strip()), "")
        if first:
            return first[:60]
    st = (ai.get("stage") or "").strip()
    return st[:40] or None


def _delta(cur: Optional[float], prev: Optional[float]) -> Optional[float]:
    if cur is None or prev is None:
        return None
    try:
        return round(float(cur) - float(prev), 2)
    except (TypeError, ValueError):
        return None


def _all_recs() -> List[Dict[str, Any]]:
    """按日期升序的存档列表（派生要前后邻居，必须有序）。"""
    return sorted(_load_daily(), key=lambda x: x.get("date") or "")


def _bb_map() -> Dict[str, Dict[str, Any]]:
    try:
        import store as _st
        items = _st.bullbear_daily_list(800)
        return {x.get("date"): x for x in items if x.get("date")}
    except Exception:
        return {}


_LADDER_CACHE_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   "data", "limitup_ladder.json")


def _cached_ladder_boards(date: str) -> Dict[str, int]:
    """从 limitup_ladder.json 取指定日期的 股票名→连板天数（仅当日缓存命中时可用）。"""
    try:
        with open(_LADDER_CACHE_PATH, encoding="utf-8") as f:
            obj = json.load(f) or {}
        if obj.get("date") != date:
            return {}
        data = obj.get("data") if isinstance(obj.get("data"), dict) else obj
        out: Dict[str, int] = {}
        for _, arr in ((data.get("ladder") or {}).items()):
            for x in (arr or []):
                if isinstance(x, dict) and x.get("name") and x.get("board_days") is not None:
                    out[x["name"]] = int(x["board_days"])
        return out
    except Exception:
        return {}


def _tier_stocks_for(rec: Dict[str, Any], tier: str, v: Dict[str, Any],
                     cnt: Optional[int], max_height: Optional[int]) -> List[Dict[str, Any]]:
    """梯队内个股（含精确连板数）：新存档直接带 stocks；老存档用当日梯队缓存回填。"""
    stocks = v.get("stocks") if isinstance(v, dict) else None
    if isinstance(stocks, list) and stocks:
        return [{"name": x.get("name"), "board_days": x.get("board_days"),
                 "code": x.get("code")} for x in stocks if isinstance(x, dict) and x.get("name")]
    names = list((v.get("names") if isinstance(v, dict) else v) or [])
    boards = _cached_ladder_boards(rec.get("date") or "")
    out: List[Dict[str, Any]] = []
    for nm in names:
        if not nm:
            continue
        bd = boards.get(nm)
        if bd is None:
            if tier == "首板":
                bd = 1
            elif tier == "2连板":
                bd = 2
            elif tier == "3连板":
                bd = 3
            elif tier == "4+连板" and cnt == 1 and max_height:
                bd = int(max_height)
        out.append({"name": nm, "board_days": bd})
    return out


def _ladder_meta(rec: Dict[str, Any]) -> Dict[str, Any]:
    """连板率真实分母、梯队纳入规则、纳入数 vs 全市场涨停家数差额、逐只精确板数。"""
    data = rec.get("data") or {}
    ld = _ld(rec)
    br = _br(rec)
    tiers = ld.get("ladder") or {}
    counts: Dict[str, int] = {}
    for k, v in tiers.items():
        if isinstance(v, dict):
            counts[k] = int(v.get("count") or len(v.get("names") or []) or 0)
        else:
            counts[k] = len(v or [])
    up_count = ld.get("up_count")
    if up_count is None:
        up_count = sum(counts.values())
    up_count = int(up_count or 0)
    num = ld.get("rate_num")
    if num is None:
        num = sum(c for k, c in counts.items() if k != "首板")
    num = int(num or 0)
    rate = ld.get("rate")
    if rate is None and up_count:
        rate = round(num / up_count, 3)
    up_limit = br.get("up_limit")
    gap = (int(up_limit) - up_count) if up_limit is not None and up_count else None
    max_height = ld.get("max_height")
    tier_stocks: Dict[str, List[Dict[str, Any]]] = {}
    tier_names: Dict[str, List[str]] = {}
    for k, v in tiers.items():
        names = (v.get("names") if isinstance(v, dict) else list(v or [])) or []
        # 老存档只存前 6 个名字；有 stocks 时优先用 stocks 的完整名单
        st = _tier_stocks_for(rec, k, v if isinstance(v, dict) else {"names": names},
                              counts.get(k), max_height)
        tier_stocks[k] = st
        tier_names[k] = [x.get("name") for x in st] or names
    if gap is not None and gap != 0:
        gap_note = (f"全市场涨停 {up_limit} 家（行情宽度口径）；梯队纳入 {up_count} 只，"
                    f"差额 {gap} 只未纳入梯队（梯队只扫描内置指数成分股池约 3800 只，"
                    f"池外股票/快照未覆盖；涨停超过 200 只时只取涨幅前 200 只）。"
                    f"连板率 {round((rate or 0) * 100, 1)}% = {num}/{up_count}，分母用梯队纳入数，"
                    f"不是涨停家数 {up_limit}。")
    elif gap == 0:
        gap_note = (f"全市场涨停 {up_limit} 家，梯队纳入 {up_count} 只，两者一致；"
                    f"连板率 {round((rate or 0) * 100, 1)}% = {num}/{up_count}。")
    else:
        gap_note = (f"梯队纳入 {up_count} 只；连板率 {round((rate or 0) * 100, 1)}% = {num}/{up_count}"
                    f"（分母为梯队纳入数）。")
    return {
        "rate": rate, "rate_num": num, "rate_den": up_count,
        "up_count": up_count, "up_limit": up_limit, "gap": gap,
        "max_height": max_height,
        "rule": ld.get("ladder_rule") or _LADDER_RULE_TEXT,
        "gap_note": gap_note,
        "tier_names": tier_names, "tier_stocks": tier_stocks,
    }


def _ai_search_text(ai: Dict[str, Any]) -> str:
    parts: List[str] = []
    for k in ("stage", "summary", "takeaway", "risk"):
        if ai.get(k):
            parts.append(str(ai[k]))
    for x in (ai.get("mainlines") or []):
        if isinstance(x, dict):
            parts.extend([str(x.get("name") or ""), str(x.get("note") or "")])
    adv = ai.get("advice") or {}
    if isinstance(adv, dict):
        parts.extend(str(v) for v in adv.values() if v)
    for x in (ai.get("variables") or []):
        if isinstance(x, dict):
            parts.extend([str(x.get("name") or ""), str(x.get("note") or "")])
    return " ".join(p for p in parts if p)


def _data_search_text(data: Dict[str, Any]) -> str:
    parts: List[str] = []
    sec = data.get("sectors") or {}
    for side in ("top", "bottom"):
        for x in (sec.get(side) or []):
            if isinstance(x, dict):
                parts.append(str(x.get("name") or ""))
                parts.append(str(x.get("leader") or ""))
    ld = data.get("ladder") or {}
    for k, v in (ld.get("ladder") or {}).items():
        parts.append(str(k))
        if isinstance(v, dict):
            parts.extend(str(x) for x in (v.get("names") or []))
            for x in (v.get("stocks") or []):
                if isinstance(x, dict) and x.get("name"):
                    parts.append(str(x.get("name")))
    return " ".join(p for p in parts if p)


def _volume_flag(ai: Dict[str, Any], info: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """历史存档 AI 文案量能矛盾标记（只标记，不改原文）。"""
    if not ai or not info:
        return {"ai_volume_conflict": False, "ai_volume_note": None}
    issues: List[str] = []
    for k in ("stage", "summary", "takeaway"):
        txt = ai.get(k)
        if txt:
            issues.extend(_volume_conflict_in(str(txt), info))
    issues = list(dict.fromkeys(issues))
    if not issues:
        return {"ai_volume_conflict": False, "ai_volume_note": None}
    if "wrong_up" in issues:
        word = "放量/放大"
    elif "wrong_down" in issues:
        word = "缩量/萎缩"
    else:
        word = "放量与缩量"
    pct = info.get("pct")
    delta = info.get("delta")
    pct_txt = f"{pct:+.2f}%" if pct is not None else "—"
    note = (f"存档 AI 原文含「{word}」，但两市成交额较前日 {pct_txt}"
            f"（{delta:+.0f} 亿），量能方向矛盾；存档原文不改，仅加 ? 标记")
    return {"ai_volume_conflict": True, "ai_volume_note": note}


def _news_for_view(items: List[Dict[str, Any]], rec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """每日页快讯展示层：老存档去重、补全文与时间戳（不改存档原字段）。"""
    if not items:
        return []
    stream: List[Dict[str, Any]] = []
    try:
        import sector_verify as sv
        stream = sv._load_news(72) or []
    except Exception:
        pass
    out: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        text = (it.get("text") or "").strip()
        if not text:
            continue
        best = None
        best_sim = 0.0
        for s in stream:
            sc = (s.get("content") or "").strip()
            if not sc:
                continue
            dup, sim = _news_similar(text, sc)
            if dup:
                best, best_sim = s, max(sim, 1.0)
                if len(sc) >= len(text):
                    break
            elif sim > best_sim:
                best, best_sim = s, sim
        use_text = text
        ts = it.get("ts") or it.get("pub_ts")
        if best is not None and (best_sim >= 0.6 or _news_norm(text) in _news_norm(best.get("content") or "")):
            sc = (best.get("content") or "").strip()
            if len(sc) > len(text):
                use_text = sc
            if not ts:
                ts = best.get("pub_ts")
        cand = _news_item(use_text, it.get("tone") or "neutral", ts)
        if not cand.get("date"):
            cand["date"] = rec.get("date")
        if any(_news_similar(cand["text"], o["text"])[0] for o in out):
            continue
        out.append(cand)
    return out


def derive_all(n: int = 30) -> List[Dict[str, Any]]:
    """计算最近 n 天的派生指标（不写库）。返回倒序列表。"""
    recs = _all_recs()[-max(1, n):]
    bb = _bb_map()
    out: List[Dict[str, Any]] = []
    for i, rec in enumerate(recs):
        prev = recs[i - 1] if i > 0 else None
        cur_br, prev_br = _br(rec), (_br(prev) if prev else {})
        temp = _temp_of(rec, bb)
        band = _band_of_score(temp.get("value"))
        pos_txt = (band or {}).get("pos_text") if band else (temp.get("pos_text") if temp.get("estimated") else None)
        amt = _amt_yi(rec)
        sh = _mkt_index(rec)
        ai = rec.get("ai") or {}
        data = rec.get("data") or {}
        vol_info = _volume_delta_info(data, (prev or {}).get("data"))
        vol_flag = _volume_flag(ai, vol_info)
        out.append({
            "date": rec.get("date"),
            "at": rec.get("at"),
            "has_ai": bool(rec.get("ai")),
            # —— 存档原值（一个都不改）——
            "breadth": {k: cur_br.get(k) for k in
                        ("up", "down", "flat", "up_limit", "down_limit")},
            "phase": _ld(rec).get("phase"),
            "phase_ready": _ld(rec).get("phase_ready"),
            # —— 派生 ——
            "temp": temp,
            "pos": {"text": pos_txt, "band": (band or {}).get("name"),
                    "lo": (band or {}).get("pos_lo"), "hi": (band or {}).get("pos_hi"),
                    "light": (band or {}).get("light")},
            "ai_one": _ai_sentence(rec.get("ai") or {}),
            "ai_pos": (((ai.get("advice") or {}).get("position") or "").strip() or None),
            "ai_pos_short": _short_pos(((ai.get("advice") or {}).get("position") or "").strip() or None),
            "max_height": _ld(rec).get("max_height"),
            "rate": _ld(rec).get("rate"),
            "amount": amt,
            "sh_pct": (sh or {}).get("change_pct"),
            "sh_close": (sh or {}).get("price"),
            # 搜索索引：AI 解读全文 + 题材名 + 龙头股名 + 梯队名（2026-12-14 补全）
            "search_text": " ".join(x for x in (
                rec.get("date"), _ai_search_text(ai), _data_search_text(data)) if x),
            "ai_volume_conflict": vol_flag["ai_volume_conflict"],
            "ai_volume_note": vol_flag["ai_volume_note"],
            "delta_basis": "archive",
            "delta_prev_date": (prev or {}).get("date"),
            "delta": {
                "up": _delta(cur_br.get("up"), prev_br.get("up")),
                "down": _delta(cur_br.get("down"), prev_br.get("down")),
                "up_limit": _delta(cur_br.get("up_limit"), prev_br.get("up_limit")),
                "down_limit": _delta(cur_br.get("down_limit"), prev_br.get("down_limit")),
                "amount": _delta(amt, _amt_yi(prev) if prev else None),
                "temp": _delta(temp.get("value"),
                               (_temp_of(prev, bb).get("value") if prev else None)),
            },
        })
    # 极端日标记：与样本中位数比。涨停：≥ 100 家；跌停：≥ 50 家。
    # 再按「样本前 1/4 分位」兜一层——涨停 100 家以上的日子本身就是并列极端，
    # 不能因为样本里出了个 439 就让 132 这种日子被判成「正常」。
    uls = sorted([x["breadth"]["up_limit"] for x in out if x["breadth"]["up_limit"] is not None])
    dls = sorted([x["breadth"]["down_limit"] for x in out if x["breadth"]["down_limit"] is not None])
    ul_med = uls[len(uls) // 2] if uls else 0
    dl_med = dls[len(dls) // 2] if dls else 0
    ul_hi = uls[int(len(uls) * 0.75)] if uls else 0
    dl_hi = dls[int(len(dls) * 0.75)] if dls else 0
    for x in out:
        tags = []
        ul, dl = x["breadth"]["up_limit"], x["breadth"]["down_limit"]
        if ul is not None and ul >= max(100, min(ul_hi, ul_med * 3)):
            tags.append("涨停极端")
        if dl is not None and dl >= max(50, min(dl_hi, dl_med * 2)):
            tags.append("跌停极端")
        x["extreme"] = tags
    # 情绪冷热：温度分位（真值）+ 涨跌结构（涨跌停/上涨占比）的合成读数。
    # 不用来冒充温度——温度那一栏只有真值，缺就是「—」。
    _assign_sent(out)
    _assign_cycle(out)
    out.reverse()
    return out


def _assign_sent(rows_asc: List[Dict[str, Any]]) -> None:
    """情绪分位 0~100：温度真值分位 60% + 涨跌结构 40%，用于卡片/热力图的冷热着色。

    与温度的区别必须记住：温度是 13 维加权分的绝对值（33~64 的窄带）；
    分位是「在本期 30 天里相对多热」，0=最冷、100=最热，只在本页样本内有意义。
    """
    vals = [x["temp"]["value"] for x in rows_asc if x["temp"].get("value") is not None]
    if not vals:
        for x in rows_asc:
            x["sent"] = None
        return

    def pct(v, arr):
        lo, hi = min(arr), max(arr)
        if hi == lo:
            return 50.0
        return (v - lo) / (hi - lo) * 100.0

    structs = []
    for x in rows_asc:
        br = x["breadth"]
        up, dn, flat = br.get("up"), br.get("down"), br.get("flat")
        tot = sum(v for v in (up, dn, flat) if isinstance(v, (int, float)))
        if not tot:
            structs.append(None)
            continue
        # 结构分：上涨占比 55% + 涨停强度 30% + 跌停惩罚 15%（都在 0~100 同量纲）
        ul = br.get("up_limit")
        dl = br.get("down_limit")
        s = (up or 0) / tot * 100 * 0.55
        s += (min(ul, 150) / 150.0 * 100.0 * 0.30) if ul is not None else 0
        s += max(0.0, 100.0 - min(dl, 100) / 100.0 * 100.0) * 0.15 if dl is not None else 15.0
        structs.append(s)
    live = [s for s in structs if s is not None]
    # 排序后再取位次分位：涨停数长尾（28~439），线性归一化会把 150 压到和 40 差不多
    live_sorted = sorted(live)

    def rank_pct(v, arr):
        if len(arr) < 2:
            return 50.0
        lo = sum(1 for a in arr if a < v)
        return lo / (len(arr) - 1) * 100.0

    for x, s in zip(rows_asc, structs):
        tv = x["temp"].get("value")
        if tv is not None:
            base = pct(tv, vals) * 0.6
            if s is not None:
                base += rank_pct(s, live_sorted) * 0.4
            x["sent"] = round(base, 1)
            x["sent_src"] = "temp+struct"
        elif s is not None:
            x["sent"] = round(rank_pct(s, live_sorted), 1)
            x["sent_src"] = "struct_only"
        else:
            x["sent"] = None
            x["sent_src"] = "none"


def _assign_cycle(rows_asc: List[Dict[str, Any]]) -> None:
    """给升序列表打 cycle 分段标签（用情绪分位，不依赖温度真值）。规则见 _CYCLE_RULE_TEXT。"""
    svals = [x["sent"] for x in rows_asc if x.get("sent") is not None]
    if not svals:
        return
    s = sorted(svals)
    p25 = s[int(len(s) * 0.25)]
    p75 = s[min(len(s) - 1, int(len(s) * 0.75))]

    def raw_stage(x: Dict[str, Any]) -> str:
        v = x.get("sent")
        br = x["breadth"]
        ul = br.get("up_limit") or 0
        dl = br.get("down_limit") or 0
        up = br.get("up") or 0
        dn = br.get("down") or 0
        if v is None:
            return "—"
        if v <= p25:
            return "冰点" if dn > up else "修复"
        if v >= p75:
            return "高潮" if ul >= 90 else "启动"
        if dl >= max(40, ul):
            return "退潮"
        return "启动" if up > dn else "退潮"

    prev_stage = None
    for x in rows_asc:
        st = raw_stage(x)
        x["cycle"] = {"stage": st, "rule": _CYCLE_RULE_VERSION,
                      "p25": round(p25, 1), "p75": round(p75, 1),
                      "changed": bool(prev_stage and prev_stage != st and st != "—")}
        prev_stage = st if st != "—" else prev_stage


_CYCLE_RULE_TEXT = (
    "先算样本内「情绪分位」的四分位点：p25 / p75。情绪分位 = 温度真值在本期样本中的"
    "分位 × 60% + 涨跌结构（上涨占比 70% + 涨停强度 30%）的分位 × 40%；温度缺失的日子"
    "只用结构分。逐日判定：分位 ≤ p25 → 下跌家数多于上涨记「冰点」，否则「修复」；"
    "分位 ≥ p75 → 涨停 ≥ 90 记「高潮」，否则「启动」；中间区间 → 跌停 ≥ max(40, 涨停数) "
    "记「退潮」，否则上涨家数多记「启动」、少记「退潮」。分段点随样本变化，规则写死可复核。"
    "这与上游 6 态情绪（冰点/启动/主升/高潮/退潮/修复）不是同一套：上游是当日状态判定，"
    "这里是本页的走势分段，卡片上两者分开显示。"
)


def similar_days(date: str, k: int = 3) -> Dict[str, Any]:
    """相似历史日：温度 + 涨停数 + 上涨占比 三维标准化距离，取最像的 k 天。

    后验表现只用存档里的沪指收盘价算（存档自带，不引外部数据）：
      fwd3 / fwd5 = (T+n 收盘 − T 收盘) / T 收盘 × 100，n 为「其后第 n 个存档交易日」。
    样本不足 n 天就如实给 None，并说明样本数——不拿未来数据凑。
    """
    recs = _all_recs()
    idx = {x.get("date"): i for i, x in enumerate(recs)}
    if date not in idx:
        return {"ok": False, "reason": "no_such_date"}
    bb = _bb_map()
    feats: Dict[str, Dict[str, float]] = {}
    for r in recs:
        d = r.get("date")
        br = _br(r)
        t = _temp_of(r, bb).get("value")
        up, dn, flat = br.get("up"), br.get("down"), br.get("flat")
        tot = sum(v for v in (up, dn, flat) if isinstance(v, (int, float)))
        if t is None or not tot:
            continue
        feats[d] = {"temp": float(t),
                    "up_limit": float(br.get("up_limit") or 0),
                    "up_pct": float(up or 0) / tot * 100.0,
                    "dn_pct": float(dn or 0) / tot * 100.0}
    if date not in feats:
        return {"ok": False, "reason": "feature_missing"}
    keys = ("temp", "up_limit", "up_pct", "dn_pct")
    # 标准化尺度：用样本内极差，避免涨停数（几十~几百）压过占比（0~100）
    scale = {}
    for kk in keys:
        vs = [f[kk] for f in feats.values()]
        span = (max(vs) - min(vs)) or 1.0
        scale[kk] = span
    base = feats[date]
    cands = []
    for d, f in feats.items():
        if d == date:
            continue
        dist = sum(((f[kk] - base[kk]) / scale[kk]) ** 2 for kk in keys) ** 0.5
        cands.append((dist, d))
    cands.sort()
    out = []
    for dist, d in cands[:k]:
        i = idx[d]
        close0 = (_mkt_index(recs[i]) or {}).get("price")
        fwd = {}
        for n in (3, 5):
            j = i + n
            if j < len(recs):
                c = (_mkt_index(recs[j]) or {}).get("price")
                if close0 and c:
                    fwd["fwd%d" % n] = {"pct": round((c - close0) / close0 * 100, 2),
                                        "to": recs[j].get("date")}
        out.append({"date": d, "dist": round(dist, 4),
                    "temp": feats[d]["temp"],
                    "up_limit": int(feats[d]["up_limit"]),
                    "up_pct": round(feats[d]["up_pct"], 1),
                    "fwd": fwd})
    return {"ok": True, "date": date, "items": out, "n_days": len(feats),
            "k": k, "sample_from": recs[0].get("date"),
            "sample_to": recs[-1].get("date")}


def snapshot_of(rec: Dict[str, Any]) -> Dict[str, Any]:
    """当日题材榜 / 连板梯队快照（从存档 data 里取，固化时就在里面）。

    2026-12-14：补真实分母 rate_num/rate_den、逐只精确板数（4+连板拆开）、
    梯队纳入规则与「梯队纳入数 vs 全市场涨停家数」差额说明。
    """
    d = rec.get("data") or {}
    sec = d.get("sectors") or {}
    ld = d.get("ladder") or {}
    lm = _ladder_meta(rec)
    tiers = []
    for name in ("首板", "2连板", "3连板", "4+连板"):
        v = (ld.get("ladder") or {}).get(name) or {}
        tiers.append({"name": name, "count": v.get("count") or 0,
                      "names": v.get("names") or [],
                      "stocks": lm["tier_stocks"].get(name) or []})
    return {"top": (sec.get("top") or [])[:6],
            "bottom": (sec.get("bottom") or [])[:4],
            "tiers": tiers,
            "max_height": ld.get("max_height"),
            "rate": lm["rate"],
            "rate_num": lm["rate_num"],
            "rate_den": lm["rate_den"],
            "up_count": lm["up_count"],
            "up_limit": lm["up_limit"],
            "gap": lm["gap"],
            "ladder_rule": lm["rule"],
            "gap_note": lm["gap_note"]}


def hist_stats(items: List[Dict[str, Any]], window: int = 30) -> Dict[str, Any]:
    """顶部统计条：近 N 日平均温度、涨停均值/峰值、当前周期阶段、最新建议仓位。

    所有读数都注明「基于多少天」——样本不足时用户要知道这是 12 天均值不是 30 天。
    温度均值只算真值那几天（缺失日不计入分母，也不按 0 算）。
    """
    rows = items[:max(1, window)]
    temps = [x["temp"]["value"] for x in rows if (x.get("temp") or {}).get("value") is not None]
    uls = [x["breadth"]["up_limit"] for x in rows if x["breadth"].get("up_limit") is not None]
    dls = [x["breadth"]["down_limit"] for x in rows if x["breadth"].get("down_limit") is not None]
    peak = max(rows, key=lambda x: x["breadth"].get("up_limit") or -1) if uls else None
    latest = rows[0] if rows else None
    return {
        "days": len(rows),
        "temp_avg": round(sum(temps) / len(temps), 1) if temps else None,
        "temp_n": len(temps),
        "temp_min": min(temps) if temps else None,
        "temp_max": max(temps) if temps else None,
        "ul_avg": round(sum(uls) / len(uls), 0) if uls else None,
        "ul_peak": max(uls) if uls else None,
        "ul_peak_date": (peak or {}).get("date"),
        "dl_avg": round(sum(dls) / len(dls), 0) if dls else None,
        "dl_peak": max(dls) if dls else None,
        "stage": ((latest or {}).get("cycle") or {}).get("stage"),
        "stage_from": (latest or {}).get("date"),
        "pos": ((latest or {}).get("pos") or {}).get("text"),
        "pos_band": ((latest or {}).get("pos") or {}).get("band"),
        "latest_date": (latest or {}).get("date"),
        "latest_temp": ((latest or {}).get("temp") or {}).get("value"),
        "temp_missing": len(rows) - len(temps),
    }


def backfill(force: bool = False) -> Dict[str, Any]:
    """把派生字段写回存档（幂等）。存档原始字段一律不动，只写 rec['derived']。

    返回校验信息：温度真值覆盖率、估算值的平均误差（与真值对比）、估算误差较大的日期。
    """
    recs = _all_recs()
    bb = _bb_map()
    changed = 0
    for rec in recs:
        temp = _temp_of(rec, bb)
        prev = None
        i = recs.index(rec)
        if i > 0:
            prev = _br(recs[i - 1])
        br = _br(rec)
        sh = _mkt_index(rec)
        amt = _amt_yi(rec)
        band = _band_of_score(temp.get("value"))
        new = {
            "temp": temp,
            "pos_text": (band or {}).get("pos_text") if band else temp.get("pos_text"),
            "band": (band or {}).get("name"),
            "ai_one": _ai_sentence(rec.get("ai") or {}),
            "max_height": _ld(rec).get("max_height"),
            "rate": _ld(rec).get("rate"),
            "amount": amt,
            "up": br.get("up"), "down": br.get("down"), "flat": br.get("flat"),
            "up_limit": br.get("up_limit"), "down_limit": br.get("down_limit"),
            "sh_pct": (sh or {}).get("change_pct"),
            "sh_close": (sh or {}).get("price"),
            "delta": {
                "up": _delta(br.get("up"), (prev or {}).get("up")),
                "up_limit": _delta(br.get("up_limit"), (prev or {}).get("up_limit")),
                "down_limit": _delta(br.get("down_limit"), (prev or {}).get("down_limit")),
                "amount": _delta(amt, None),
            },
            "backfilled_at": int(time.time()),
            "derive_version": _CYCLE_RULE_VERSION,
        }
        old = rec.get("derived")
        if force or not isinstance(old, dict) or \
                any(old.get(kk) != vv for kk, vv in new.items() if kk != "backfilled_at"):
            _get_derived(rec, new)
            changed += 1
    if changed:
        _save_daily(recs)
    # —— 覆盖率校验：温度真值几条、缺失几条（缺失一律不估算）——
    missing = [x.get("date") for x in recs
               if _temp_of(x, bb).get("value") is None]
    vals = [_temp_of(x, bb) for x in recs if _temp_of(x, bb).get("value") is not None]
    return {"ok": True, "records": len(recs), "changed": changed,
            "temp_real": len(recs) - len(missing),
            "temp_missing": missing,
            "temp_estimated": 0,
            "temp_range": [min(v["value"] for v in vals), max(v["value"] for v in vals)] if vals else None,
            "note": "温度只用 bullbear_daily 真值，缺失日返回 null，不做估算（涨跌结构推不出 13 维温度）",
            "rule": _CYCLE_RULE_TEXT}


# ==================== 每日复盘页：当日聚合视图 ====================
# 复盘历史页是「30 天纵览」，这里回答「今天这一天讲透」：温度/仓位/指标 delta/
# AI 分段/强势弱势/梯队/资金/龙虎榜/与昨日对比/明日可验证条件。
# 原则与历史页一致：存档数字不改写；温度缺失如实标缺；仓位只给一个口径。

_POS_RE = None


def _short_pos(txt: Optional[str]) -> Optional[str]:
    """从 AI 长句里抽一个短仓位标签，如「6-7成」「60%~70%」；抽不到就不显示。"""
    global _POS_RE
    if not txt:
        return None
    import re
    if _POS_RE is None:
        _POS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:[-~—–至到]\s*(\d+(?:\.\d+)?))?\s*(成|%)")
    m = _POS_RE.search(txt)
    if not m:
        return None
    lo, hi, unit = m.group(1), m.group(2), m.group(3)
    return f"{lo}–{hi} {unit}" if hi else f"{lo} {unit}"


def _pos_payload(rec: Dict[str, Any], band: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """仓位只保留一个主口径：AI 存档建议优先；模型档位另命名「模型参考仓位」。"""
    ai = rec.get("ai") or {}
    apos = ((ai.get("advice") or {}).get("position") or "").strip()
    model = None
    if band:
        model = {"text": band.get("pos_text"), "band": band.get("name"),
                 "lo": band.get("pos_lo"), "hi": band.get("pos_hi")}
    if apos:
        return {"source": "ai", "label": "AI 建议仓位", "short": _short_pos(apos),
                "text": apos, "date": rec.get("date"), "model": model,
                "note": _POS_RULING + "。"}
    if model and model.get("text"):
        return {"source": "model", "label": "模型参考仓位", "short": model["text"],
                "text": (f"牛熊温度档位换算：{model['text']}"
                         + (f"（{model['band']}）" if model.get("band") else "")),
                "date": rec.get("date"), "model": model,
                "note": "当前无 AI 建议仓位；" + _POS_RULING + "。"}
    return {"source": "none", "label": "仓位", "short": None, "text": None,
            "date": None, "model": model,
            "note": "当日既无 AI 建议仓位，也无模型参考仓位。"}


def _latest_temp(bb: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    items = [x for x in bb.values() if x.get("score") is not None and x.get("date")]
    if not items:
        return None
    items.sort(key=lambda x: x["date"])
    last = items[-1]
    return {"date": last["date"], "value": last["score"],
            "band": last.get("band"), "pos_text": last.get("pos_text")}


def _idx_of(data: Dict[str, Any], code: str) -> Dict[str, Any]:
    for x in data.get("indices") or []:
        if x.get("code") == code:
            return x
    return {}


def _metric_rows(cur: Dict[str, Any], prev: Dict[str, Any]) -> List[Dict[str, Any]]:
    """核心指标 + 较昨日 delta。全部取存档原值，不做口径改写。"""
    rows: List[Dict[str, Any]] = []

    def add(key, label, value, prev_v, unit="", digits=0, src="", extra=None):
        d = _delta(value, prev_v)
        pct = None
        try:
            if value is not None and prev_v not in (None, 0):
                pct = round((float(value) - float(prev_v)) / abs(float(prev_v)) * 100, 2)
        except (TypeError, ValueError, ZeroDivisionError):
            pct = None
        r = {"key": key, "label": label, "value": value, "prev": prev_v,
             "delta": d, "pct": pct, "unit": unit, "digits": digits, "source": src}
        if extra:
            r.update(extra)
        rows.append(r)
        return r

    for code, label in (("sh000001", "上证指数"), ("sz399001", "深证成指"), ("sz399006", "创业板指")):
        c, p = _idx_of(cur, code), _idx_of(prev, code)
        add(code, label, c.get("price"), p.get("price"), "", 2, "存档 · 收盘点位",
            {"chg": c.get("change_pct"), "prev_chg": p.get("change_pct")})
    add("amount", "两市成交额", _amt_yi({"data": cur}), _amt_yi({"data": prev}),
        "亿", 0, "存档 · 沪深合计")
    cb, pb = cur.get("breadth") or {}, prev.get("breadth") or {}
    add("up", "上涨家数", cb.get("up"), pb.get("up"), "家", 0, "存档 · 收盘宽度")
    add("down", "下跌家数", cb.get("down"), pb.get("down"), "家", 0, "存档 · 收盘宽度")
    add("flat", "平盘家数", cb.get("flat"), pb.get("flat"), "家", 0, "存档 · 收盘宽度")
    add("up_limit", "涨停家数", cb.get("up_limit"), pb.get("up_limit"), "家", 0,
        "存档 · 交易所涨停价口径")
    add("down_limit", "跌停家数", cb.get("down_limit"), pb.get("down_limit"), "家", 0,
        "存档 · 交易所跌停价口径")
    cl, pl = cur.get("ladder") or {}, prev.get("ladder") or {}
    add("max_height", "最高连板", cl.get("max_height"), pl.get("max_height"), "板", 0,
        "存档 · 连板梯队")
    rate_c = None if cl.get("rate") is None else round(float(cl["rate"]) * 100, 1)
    rate_p = None if pl.get("rate") is None else round(float(pl["rate"]) * 100, 1)

    def _rate_parts(ladder_obj: Dict[str, Any], br_obj: Dict[str, Any]):
        tiers = ladder_obj.get("ladder") or {}
        den = ladder_obj.get("rate_den")
        if den is None:
            den = ladder_obj.get("up_count")
        if den is None:
            den = sum(int((v or {}).get("count") or 0) for v in tiers.values())
        num = ladder_obj.get("rate_num")
        if num is None:
            num = sum(int((v or {}).get("count") or 0) for k, v in tiers.items() if k != "首板")
        return int(num or 0), int(den or 0), br_obj.get("up_limit")

    num_c, den_c, ul_c = _rate_parts(cl, cb)
    num_p, den_p, ul_p = _rate_parts(pl, pb)
    src = "存档 · 连板数 / 梯队纳入数"
    if den_c:
        src = f"存档 · {num_c}/{den_c}（梯队纳入数）"
        if ul_c is not None and ul_c != den_c:
            src += f" · 全市场涨停 {ul_c} 家另计"
    rr = add("rate", "连板率", rate_c, rate_p, "%", 1, src,
             {"is_pp": True, "delta_unit": "个百分点", "num": num_c, "den": den_c,
              "prev_num": num_p, "prev_den": den_p, "up_limit": ul_c})
    # 比率变化是「百分点」，不是相对增幅（28.6% vs 10.5% 不能写成 +172%）
    rr["pct"] = None
    return rows


def _sector_changes(cur: Dict[str, Any], prev: Dict[str, Any]) -> Dict[str, Any]:
    def top_map(d):
        return {x.get("name"): x for x in ((d.get("sectors") or {}).get("top") or []) if x.get("name")}
    ct, pt = top_map(cur), top_map(prev)
    common = []
    for nm in ct:
        if nm in pt:
            c, p = ct[nm], pt[nm]
            common.append({"name": nm, "chg": c.get("chg"), "prev_chg": p.get("chg"),
                           "delta": _delta(c.get("chg"), p.get("chg")),
                           "leader": c.get("leader")})
    return {"added": [ct[n] for n in ct if n not in pt][:5],
            "dropped": [pt[n] for n in pt if n not in ct][:5],
            "common": sorted(common, key=lambda x: x["name"])}


def _ladder_changes(cur: Dict[str, Any], prev: Dict[str, Any]) -> Dict[str, Any]:
    cl, pl = cur.get("ladder") or {}, prev.get("ladder") or {}
    ctiers, ptiers = cl.get("ladder") or {}, pl.get("ladder") or {}
    tiers = []
    for k in ctiers:
        c = (ctiers.get(k) or {}).get("count")
        p = (ptiers.get(k) or {}).get("count")
        tiers.append({"tier": k, "count": c, "prev": p, "delta": _delta(c, p)})
    return {"tiers": tiers,
            "max_height": cl.get("max_height"), "prev_max_height": pl.get("max_height"),
            "rate": cl.get("rate"), "prev_rate": pl.get("rate"),
            "phase": cl.get("phase"), "prev_phase": pl.get("phase")}


def _watch_conditions(cur: Dict[str, Any], prev: Dict[str, Any],
                      pos: Dict[str, Any]) -> Dict[str, Any]:
    """明日关注：只写能用次日盘中数据验证的阈值，不写观点。"""
    br = cur.get("breadth") or {}
    ld = cur.get("ladder") or {}
    amt = _amt_yi({"data": cur})
    ul = br.get("up_limit") or 0
    dl = br.get("down_limit") or 0
    mh = ld.get("max_height") or 0
    sh = _idx_of(cur, "sh000001").get("price")
    rows: List[Dict[str, Any]] = []
    if amt:
        rows.append({
            "key": "amount", "label": "量能",
            "up": round(amt * 1.05), "down": round(amt * 0.90), "unit": "亿",
            "up_text": f"成交额 ≥ {round(amt * 1.05):,} 亿", "down_text": f"成交额 ≤ {round(amt * 0.90):,} 亿",
            "up_meaning": "放量，情绪延续", "down_meaning": "缩量，防退潮",
            "basis": f"以今日 {round(amt):,} 亿为基准 ±5%/-10%"})
    if ul:
        rows.append({
            "key": "up_limit", "label": "涨停家数",
            "up": round(ul * 1.15), "down": max(10, round(ul * 0.60)), "unit": "家",
            "up_text": f"涨停 ≥ {round(ul * 1.15)} 家", "down_text": f"涨停 ≤ {max(10, round(ul * 0.60))} 家",
            "up_meaning": "赚钱效应扩散", "down_meaning": "情绪转弱",
            "basis": f"以今日 {ul} 家为基准 +15%/-40%"})
    if mh:
        rows.append({
            "key": "max_height", "label": "连板高度",
            "up": mh + 1, "down": max(1, mh - 1), "unit": "板",
            "up_text": f"最高板 ≥ {mh + 1} 板", "down_text": f"最高板 ≤ {max(1, mh - 1)} 板",
            "up_meaning": "空间打开", "down_meaning": "高度压缩",
            "basis": f"今日最高 {mh} 板"})
    rows.append({
        "key": "down_limit", "label": "跌停家数",
        "up": max(25, round(dl * 1.5)), "down": None, "unit": "家",
        "up_text": f"跌停 ≥ {max(25, round(dl * 1.5))} 家", "down_text": None,
        "up_meaning": "风险集中释放，谨慎", "down_meaning": None,
        "basis": f"今日 {dl} 家；阈值取 25 家与今日 1.5 倍的较大者"})
    if sh:
        rows.append({
            "key": "sh", "label": "上证收盘",
            "up": round(sh, 2), "down": round(sh * 0.985, 2), "unit": "点",
            "up_text": f"上证 ≥ {sh:.2f}", "down_text": f"上证 ≤ {sh * 0.985:.2f}",
            "up_meaning": "守住今日收盘", "down_meaning": "回吐今日涨幅的 1.5%",
            "basis": f"今日收 {sh:.2f}"})
    ai = cur.get("_ai") or {}
    vars_ = [{"name": x.get("name"), "note": x.get("note")}
             for x in (ai.get("variables") or []) if x.get("name")]
    return {"thresholds": rows, "ai_vars": vars_,
            "pos": {"label": pos.get("label"), "text": pos.get("text")},
            "disclaimer": "以上为可验证的数据阈值与存档 AI 变量，用于次日对照，不构成投资建议。"}


def _status_of(rec: Optional[Dict[str, Any]], date: str, *, live: bool = False,
               stale: bool = False, reason: str = "") -> Dict[str, Any]:
    if rec is None:
        return {"state": "degraded", "label": "数据不可用", "cache_date": None,
                "generated_at": None, "stale": True, "note": reason or "上游数据未就绪"}
    at = rec.get("at")
    gen = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(at)) if at else None
    if live:
        return {"state": "live", "label": "盘中实时", "cache_date": rec.get("date"),
                "generated_at": gen, "stale": False,
                "note": "盘中为实时快照，收盘后自动固化为当日报告"}
    return {"state": ("stale" if stale else "cached"),
            "label": ("缓存（生成失败，展示上一份）" if stale else "已固化"),
            "cache_date": rec.get("date"), "generated_at": gen, "stale": stale,
            "note": reason or ("当日收盘报告已固化，不再重复刷新" if not stale else "")}


def day_view(date: Optional[str] = None) -> Dict[str, Any]:
    """每日复盘页的一次性聚合。任何异常都不抛给调用方，由 app 层兜底成降级结构。"""
    d0 = date or _data_date()
    rec = daily_record(d0)
    live = False
    if rec is None:
        # 收盘后且日线已就绪 → 补固化（单飞，重复调用幂等）；否则盘中实时
        if _after_close() and _is_trading_day(__import__("datetime").date.today()):
            if _bars_ready(d0):
                try:
                    rec = capture()
                except Exception as e:
                    print(f"[review] 即时固化失败（退回实时/缓存）：{e}")
        if rec is None and not _after_close():
            # 盘中没有固化记录：现算一份实时数据（不落库），别拿昨天的缓存
            # 冒充「今日」——那样每个数字都差一天。
            live_data = build()
            if live_data.get("ok"):
                rec = {"date": d0, "data": live_data, "ai": None,
                       "at": int(time.time()), "_live": True}
                live = True
    if rec is None:
        rec = latest_cached()
        if rec is None:
            return {"ok": False, "degraded": True, "date": d0,
                    "status": _status_of(None, d0,
                                         reason="收盘数据仍在同步（日线约 15:33 落库），请稍后重试"),
                    "message": "当日复盘尚未生成，也没有可用的历史缓存。",
                    "missing": ["当日报告"]}
    data = rec.get("data") or {}
    is_today = (rec.get("date") == d0)
    # 展示层派生：快讯去重/补时间与全文（不改存档原字段）
    data_out = dict(data)
    data_out["news"] = _news_for_view(data.get("news") or [], rec)
    bb = _bb_map()
    temp = _temp_of(rec, bb)
    band = _band_of_score(temp.get("value"))
    # 自愈：存档时温度快照还没落库（16:45 才写），这里读到真值就顺手回写，
    # 免得页面永远显示「待固化」——但不改任何存档业务数字。
    if temp.get("value") is not None and not live:
        old = (rec.get("derived") or {}).get("temp") or {}
        if old.get("value") != temp.get("value"):
            try:
                _persist_derived(rec)
                lst = _load_daily()
                for i, x in enumerate(lst):
                    if x.get("date") == rec.get("date"):
                        lst[i] = rec
                        break
                _save_daily(lst)
            except Exception as e:
                print(f"[review] 温度回写失败（不影响展示）：{e}")
    latest = _latest_temp(bb)
    try:
        import bullbear as _bb_mod
        storage_info = _bb_mod.status(last_items=[v for v in bb.values()])
    except Exception:
        storage_info = {}
    temp_out = {
        "value": temp.get("value"),
        "band": (band or {}).get("name") or temp.get("band"),
        "source": temp.get("source"),
        "estimated": False,
        "status": "ok" if temp.get("value") is not None else "pending",
        "message": None if temp.get("value") is not None else
                   "当日温度快照待固化：上游 13 维画像尚未重算（bullbear_daily 每日 16:45 起每 10 分钟重试至落库）",
        "reason": temp.get("reason"),
        "latest": latest,
        "pos_model": (band or {}).get("pos_text"),
        # 落库自检（只增）：当日未落库时页面直接显示「温度数据截至 X 日」+ 原因/重试时间
        "storage": storage_info,
        "stale_label": (storage_info.get("note") or "") if storage_info.get("stale") else "",
    }
    pos = _pos_payload(rec, band)
    prev = _prev_rec(rec.get("date") or d0)
    prev_data = (prev or {}).get("data") or {}
    compare = {"date": (prev or {}).get("date"), "metrics": _metric_rows(data, prev_data),
               "sectors": _sector_changes(data, prev_data),
               "ladder": _ladder_changes(data, prev_data)}
    ai = rec.get("ai") or {}
    _vinfo = _volume_delta_info(data, prev_data)
    vol_flag = _volume_flag(ai, _vinfo)
    ai_raw_stage = ai.get("stage")
    ai, _vol_corrected = _correct_ai_for_view(ai, data, prev_data)
    if _vol_corrected and vol_flag.get("ai_volume_conflict"):
        pct = (_vinfo or {}).get("pct")
        pct_txt = f"{pct:+.2f}%" if pct is not None else "—"
        vol_flag = dict(vol_flag,
                        ai_volume_corrected=True,
                        ai_volume_original_stage=ai_raw_stage,
                        ai_volume_note=(
                            f"存档 AI 原文量能表述与两市成交额较前日 {pct_txt} 方向矛盾；"
                            f"本页标题与结论已按成交额方向校正为「{ai.get('stage') or '—'}」，"
                            "存档原文未改写。"))
    else:
        vol_flag = dict(vol_flag, ai_volume_corrected=False)
    ladder_meta = _ladder_meta(rec)
    # 一致性提示按当前统一口径重算（老存档里存着的「以牛熊速查档位为准」不再直接透出）
    def _norm_old_warnings(ws):
        out_w = []
        for w in ws or []:
            t = str(w)
            t = t.replace("以牛熊速查档位为准。", _POS_RULING + "。")
            t = t.replace("两处口径不一致，建议以牛熊速查档位为准", "两处口径不一致，" + _POS_RULING)
            t = t.replace("与牛熊速查档位", "与模型参考仓位（牛熊档位）")
            if t.startswith("仓位建议"):
                t = "AI " + t
            out_w.append(t)
        return out_w
    try:
        _w_new = _consistency_warnings(ai, data) if ai else []
    except Exception:
        _w_new = []
    _w_old = _norm_old_warnings(ai.get("warnings"))
    if _w_new:
        if not any("仓位" in x for x in _w_new):
            _w_new = [x for x in _w_old if "仓位" in x] + _w_new
        ai_warnings = _w_new
    else:
        ai_warnings = _w_old
    data_with_ai = dict(data_out)
    data_with_ai["_ai"] = ai
    watch = _watch_conditions(data_with_ai, prev_data, pos)
    status = _status_of(rec, d0, live=live, stale=not is_today,
                        reason=(f"当日报告尚未生成，展示 {rec.get('date')} 的上一份完整报告"
                                if not is_today else ""))
    # 生成窗口（已收盘但当日日线还没落库 / 固化正在跑）：明确标「生成中」，
    # 页面据此自动轮询，而不是让用户以为拿到的是今天的报告，也不会冒 500。
    if not is_today and not live and _after_close() and (not _bars_ready(d0) or is_generating()):
        status = dict(status, state="generating", label="生成中",
                      note=(f"当日日线仍在同步或报告正在生成，先展示 {rec.get('date')} "
                            f"的上一份完整报告，完成后自动刷新"))
    rec_at = rec.get("at")
    ov_at = data.get("overseas_at") or (
        time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(rec_at)) if rec_at else None)
    return {
        "ok": True, "date": rec.get("date"), "requested_date": d0,
        "status": status,
        "data": data_out,
        "temp": temp_out,
        "pos": pos,
        "ladder_meta": ladder_meta,
        "overseas_at": ov_at,
        "overseas_at_basis": ("取数时间" if data.get("overseas_at") else "存档固化时间"),
        "overseas_note": data.get("overseas_note") or
                         "新浪财经外盘报价：美股三大指/亚太/A50期货/原油/黄金/美元指数（美元指数源仅最新价无涨跌）",
        "derived": {
            "amount": _amt_yi(rec),
            "up": (data.get("breadth") or {}).get("up"),
            "down": (data.get("breadth") or {}).get("down"),
            "flat": (data.get("breadth") or {}).get("flat"),
            "up_limit": (data.get("breadth") or {}).get("up_limit"),
            "down_limit": (data.get("breadth") or {}).get("down_limit"),
            "max_height": (data.get("ladder") or {}).get("max_height"),
            "rate": (data.get("ladder") or {}).get("rate"),
            "phase": (data.get("ladder") or {}).get("phase"),
        },
        "prev": {"date": (prev or {}).get("date"),
                 "indices": prev_data.get("indices") or [],
                 "breadth": prev_data.get("breadth") or {},
                 "ladder": {k: v for k, v in (prev_data.get("ladder") or {}).items() if k != "ladder"},
                 "sectors": prev_data.get("sectors") or {},
                 "ai_stage": ((prev or {}).get("ai") or {}).get("stage")},
        "compare": compare,
        "watch": watch,
        "ai": {
            "present": bool(ai),
            "stage": ai.get("stage"),
            "summary": ai.get("summary"),
            "mainlines": ai.get("mainlines") or [],
            "advice": ai.get("advice") or {},
            "variables": ai.get("variables") or [],
            "warnings": ai_warnings,
            "generated_at": ai.get("generated_at"),
            "volume_conflict": vol_flag["ai_volume_conflict"],
            "volume_corrected": vol_flag.get("ai_volume_corrected", False),
            "volume_original_stage": vol_flag.get("ai_volume_original_stage"),
            "volume_note": vol_flag["ai_volume_note"],
        },
        "cycle_rule": _CYCLE_RULE_TEXT,
    }
