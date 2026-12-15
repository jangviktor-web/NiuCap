# -*- coding: utf-8 -*-
"""ETF 资金观测（第一期）：盘中分钟成交额排名 + 单只当日分钟曲线 + 当日资金榜。

口径说明（页面必须照抄，别改）：
  · 分钟成交额 = 腾讯 m1 K 线 amount 累加，**成交口径，不是申赎口径**。
    申赎口径净流入 = 份额变化 × 净值，需要日度份额历史，等第二期攒够数据再说。
  · 资金榜 = 东财 push2 主力净流入 f62（成交口径的主力单，仍不是申赎）。

腾讯 m1 单次上限约 800 根（一天 240 根），20 只约 2~4s；缓存 60s。
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import requests

# 20 大 ETF：规模最大的宽基+主流行业，原站也是这一批（顺序即默认展示顺序）
TOP20 = [
    "sh510300", "sh510500", "sh510050", "sh512100", "sh588000",
    "sz159915", "sh510880", "sh512880", "sh512480", "sh515790",
    "sh518880", "sh513050", "sh513100", "sh513180", "sh512660",
    "sh512010", "sh512170", "sh515030", "sz159949", "sh510900",
]

_CACHE: Dict[str, Any] = {"at": 0.0, "data": None}
_TTL = 60


def _mins(bars: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """取最后一日的分钟行，累计成交额（亿）。

    腾讯 m1 只给 volume（股），没有 amount —— 用 volume × 该分钟均价折算。
    ponytail: 均价取 (H+L+C)/3，与真实 VWAP 的误差在 1% 内，盘口观测够用；
    要精确 VWAP 得换付费源，不值得。
    """
    if not bars:
        return []
    last = str(bars[-1]["date"])[:8]
    out, cum = [], 0.0
    for b in bars:
        d = str(b.get("date") or "")
        if d[:8] != last:
            continue
        px = (float(b.get("high") or 0) + float(b.get("low") or 0) + float(b.get("close") or 0)) / 3
        cum += float(b.get("volume") or 0) * px
        out.append({"t": (d[8:10] + ":" + d[10:12]) if len(d) >= 12 else d,
                    "cum": round(cum / 1e8, 4)})
    return out


def _rows() -> List[Dict[str, Any]]:
    """20 只的当日分钟累计 + 收盘快照。直接复用 datasource 的 kline_tencent。"""
    import datasource as ds
    out = []
    for code in TOP20:
        try:
            bars = ds.kline_tencent(code, "m1", 300)
        except Exception:
            bars = []
        m = _mins(bars)
        # 名称/涨跌幅：腾讯批量快照一次拿全（比逐只请求便宜）
        out.append({"code": code, "name": code, "chg": None, "price": None,
                    "amount": m[-1]["cum"] if m else 0.0, "mins": m})
    try:
        q = ds.quote_tencent(TOP20, use_cache=False) or {}
        for r in out:
            s = q.get(r["code"]) or {}
            if s.get("name"):
                r["name"] = s["name"]
            if s.get("price"):
                r["price"] = float(s["price"])
            if s.get("change_pct") is not None:
                r["chg"] = float(s["change_pct"])
    except Exception:
        pass
    return out


def board() -> Dict[str, Any]:
    now = time.time()
    if _CACHE["data"] is not None and now - _CACHE["at"] < _TTL:
        return dict(_CACHE["data"], cached=True)
    rows = _rows()
    total = sum(r["amount"] for r in rows) or 1.0
    for r in rows:
        r["share"] = round(r["amount"] / total * 100, 2)
    rows.sort(key=lambda r: -(r["amount"] or 0))
    ok = sum(1 for r in rows if r["mins"])
    d = {"ok": ok >= 10, "at": time.strftime("%H:%M:%S"), "rows": rows,
         "got": ok, "total": len(TOP20),
         "note": "成交口径（分钟成交额累加），不是申赎口径；缺失的标的当日无分钟数据（停牌/源异常）"}
    _CACHE["at"], _CACHE["data"] = now, d
    return dict(d, cached=False)


# ---------- 当日资金榜（东财 f62，成交口径） ----------
_FLOW_CACHE: Dict[str, Any] = {"at": 0.0, "data": None}
_FLOW_TTL = 120


def flow_top(n: int = 20) -> Dict[str, Any]:
    now = time.time()
    if _FLOW_CACHE["data"] is not None and now - _FLOW_CACHE["at"] < _FLOW_TTL:
        return dict(_FLOW_CACHE["data"], cached=True)
    url = ("https://push2.eastmoney.com/api/qt/clist/get?pn=1&pz=%d&po=1&np=1"
           "&fltt=2&invt=2&fid=f62&fs=b:MK0021&fields=f12,f14,f2,f3,f62,f184" % max(n, 1))
    items: List[Dict[str, Any]] = []
    err = None
    # push2 对请求特征极敏感：同一 UA 时而 200 时而 RemoteDisconnected，
    # 换个 UA 又能通（实测 122 通、124 断，隔几分钟再测反过来）。所以轮换 UA 重试，
    # 这也是「别频繁拉、一次拿全」的另一个理由 —— 少打几次源，成功率更高。
    _UAS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0",
    ]
    for _try in range(4):
        try:
            ua = _UAS[_try % len(_UAS)]
            r = requests.get(url, timeout=10,
                             headers={"User-Agent": ua,
                                      "Referer": "https://quote.eastmoney.com/",
                                      "Accept": "*/*"})
            diff = ((r.json().get("data") or {}).get("diff") or [])
            # diff 有时是 list、有时是 {"0":...,"1":...}：两种都吃
            seq = diff.values() if isinstance(diff, dict) else diff
            rows = [{"code": str(x.get("f12") or ""), "name": x.get("f14"),
                     "price": x.get("f2"), "chg": x.get("f3"),
                     "net": round((x.get("f62") or 0) / 1e8, 2)} for x in seq]
            if rows:
                items = rows
                break
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
        time.sleep(0.8)
    if not items:
        # 东财在开盘/高峰时段会整体限流（curl 也 000）。此时不把空榜丢给页面：
        # 有上次成功的就回上次的（标注 stale），没有才如实报错。
        prev = _FLOW_CACHE.get("data") or {}
        if prev.get("items"):
            return dict(prev, cached=True, stale=True,
                        note=(prev.get("note") or "") + "· 本次拉取失败，显示上次成功结果")
        return {"ok": False, "items": [], "error": err or "空结果"}
    d = {"ok": bool(items), "items": items[:n], "at": time.strftime("%H:%M:%S"),
         "note": "东财主力净流入（成交口径），非申赎口径"}
    _FLOW_CACHE["at"], _FLOW_CACHE["data"] = now, d
    return dict(d, cached=False)


# ==================== 每日定时采集（防频繁拉取） ====================
# 用户要求：固定时间拉一次，别让页面实时打源把对端打挂。
# 一次采集同时落两样东西，都是按日幂等（重复跑只覆盖当天）：
#   · daily  —— 当日收盘快照：20 只的成交额/涨跌幅/份额（f84，实时可得）
#   · series —— 只记份额，用来算「份额变化 × 净值」的申赎净流入（第二期）
# 存 meta JSON，不新建表（同 crowding/buffett 模式），上限 400 行≈一年多。

K_DAILY = "etf_flow_daily_json"
K_SHARES = "etf_share_daily_json"
SHARE_UNIVERSE_LIMIT = 300          # 份额只采成交额前 300，够覆盖宽基+主流行业
COLLECT_AFTER = "15:15"             # 收盘 15:00 留 15 分钟给净值/份额披露


def _load(k: str) -> List[Dict[str, Any]]:
    import json as _json
    import store as _st
    try:
        lst = _json.loads(_st.meta_get(k, "[]") or "[]")
    except Exception:
        return []
    seen: Dict[str, Dict[str, Any]] = {}
    for x in lst:                                   # 按日去重，保留同日最后一条
        if x.get("date"):
            seen[x["date"]] = x
    return list(seen.values())


def _save(k: str, lst: List[Dict[str, Any]]) -> None:
    import json as _json
    import store as _st
    _st.meta_set(k, _json.dumps(lst[-400:], ensure_ascii=False))


def _shares(codes: List[str]) -> Dict[str, float]:
    """腾讯快照取 ETF 总份额（份）。

    quote_tencent 的解析只挑常用字段、不含份额；份额在原始行第 72/73 位
    （实测 510300 = 464.9 亿份，与东财 f84 的 463.6 亿同量级）。这里直接读原始行，
    不复用 quote_tencent 的字段表 —— 只为两个下标去改公共解析器不值。
    """
    import datasource as ds
    out: Dict[str, float] = {}
    for i in range(0, len(codes), 60):
        chunk = codes[i:i + 60]
        try:
            r = ds._get("https://qt.gtimg.cn/q=" + ",".join(chunk), encoding="gbk")
        except Exception:
            continue
        for line in r.text.split(";"):
            if "=\"" not in line:
                continue
            code = line.split("=")[0].replace("v_", "").strip()
            f = line.split("=\"")[1].split("\"")[0].split("~")
            if len(f) > 72:
                try:
                    v = float(f[72] or 0)
                    if v > 0:
                        out[code] = v
                except ValueError:
                    pass
    return out


def _is_trading_day(day: str) -> bool:
    """A 股交易日：周末 + 法定休市日 → False（与 limitup/_trading_day 同一口径）。"""
    import datetime as _dt
    d = _dt.date.fromisoformat(day[:10])
    if d.weekday() >= 5:
        return False
    try:
        import holidays as hol
        return not hol.is_market_holiday(day[:10])
    except Exception:
        return True


def _purge_non_trade_rows(lst: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """清掉非交易日空跑记录（2026-12-12/13 周末复制了 12-11 的快照与份额）。"""
    out = []
    for x in lst:
        d = str(x.get("date") or "")
        if d and not _is_trading_day(d):
            continue
        out.append(x)
    return out


def collect(force: bool = False) -> Optional[Dict[str, Any]]:
    """采一次当日快照。15:15 前除非 force 否则不采（盘中数不是收盘数）。

    2026-12-15 修复：非交易日原样「采」了一次，结果是 12-12/13 两天都写进了与
    12-11 完全相同的金额（快照是冻结的周五收盘数），看起来像周末有资金进出。
    现在非交易日直接跳过；历史脏行顺手清掉（份额序列同样处理）。
    """
    import time as _t
    today = _t.strftime("%Y-%m-%d")
    if not force:
        if not _is_trading_day(today):
            return None
        if _t.strftime("%H:%M") < COLLECT_AFTER:
            return None
        if any(x.get("date") == today for x in _load(K_DAILY)):
            return None     # 今日已采（每小时巡检不会重复打源/覆盖 at_str）
    b = board()
    if not b.get("ok"):
        return None
    rows = b["rows"]
    shares = _shares([r["code"] for r in rows])
    rec = {
        "date": today, "at": int(_t.time()), "at_str": _t.strftime("%H:%M:%S"),
        "rows": [{k: r.get(k) for k in ("code", "name", "amount", "share", "chg", "price")}
                 for r in rows],
        "shares_n": len(shares),
    }
    lst = _purge_non_trade_rows([x for x in _load(K_DAILY) if x["date"] != today]) + [rec]
    _save(K_DAILY, lst)

    # 份额序列：单独存，只留 code→份数，条目比 daily 小
    if shares:
        ser = _purge_non_trade_rows([x for x in _load(K_SHARES) if x["date"] != today]) + [
            {"date": today, "shares": shares}]
        _save(K_SHARES, ser)
    elif _load(K_SHARES):
        _save(K_SHARES, _purge_non_trade_rows(_load(K_SHARES)))
    return rec


def prune_non_trade() -> int:
    """一次性清理历史非交易日脏行；返回清理条数（幂等）。"""
    n = 0
    for k in (K_DAILY, K_SHARES):
        old = _load(k)
        new = _purge_non_trade_rows(old)
        if len(new) != len(old):
            n += len(old) - len(new)
            _save(k, new)
    return n


def daily_history(n: int = 30) -> List[Dict[str, Any]]:
    """已采集的交易日（倒序）+ 每天的首位 ETF，给页面显示采集状态。"""
    out = []
    for x in _load(K_DAILY)[-n:][::-1]:
        top = (x.get("rows") or [{}])[0]
        out.append({"date": x.get("date"), "at_str": x.get("at_str"),
                    "top": top.get("name"), "top_amount": top.get("amount"),
                    "shares_n": x.get("shares_n")})
    return out


def collect_status() -> Dict[str, Any]:
    """采集状态：最后采集时间、已积累天数、是否该采了。"""
    import time as _t
    d = _purge_non_trade_rows(_load(K_DAILY))
    s = _purge_non_trade_rows(_load(K_SHARES))
    today = _t.strftime("%Y-%m-%d")
    trading = _is_trading_day(today)
    return {"last_date": d[-1]["date"] if d else None,
            "last_at": d[-1].get("at_str") if d else None,
            "days": len(d), "share_days": len(s),
            "today_done": bool(d and d[-1]["date"] == today),
            "trading_day": trading,
            "non_trade_skipped": len(_load(K_DAILY)) - len(d) + len(_load(K_SHARES)) - len(s),
            "schedule": COLLECT_AFTER,
            "note": "仅交易日收盘后采集；非交易日不生成记录（不会复制上一交易日金额）",
            "need": bool(trading and _t.strftime("%H:%M") >= COLLECT_AFTER
                         and not (d and d[-1]["date"] == today))}


def selfcheck() -> int:
    fails = 0

    def ok(label, cond, extra=None):
        nonlocal fails
        print(f"  {'✅' if cond else '❌'} {label}" + ("" if cond else f"  ({extra})"))
        if not cond:
            fails += 1

    b = board()
    ok("board 至少拿到 10 只分钟数据", b["got"] >= 10)
    ok("累计成交额单调不减", all(
        all(a["cum"] <= b2["cum"] + 1e-9 for a, b2 in zip(r["mins"], r["mins"][1:]))
        for r in b["rows"] if r["mins"]))
    ok("占比合计≈100", abs(sum(r["share"] for r in b["rows"]) - 100) < 0.5)
    f = flow_top(5)
    if not f.get("items"):
        f = flow_top(5)                     # 东财偶发断连：selfcheck 给第二次机会
    ok("资金榜返回条目", len(f.get("items") or []) > 0, f.get("error"))
    sh = _shares(TOP20[:5])
    ok("份额解析拿到 ≥3 只", len(sh) >= 3)
    ok("份额量级合理（10 亿~5000 亿份）",
       all(1e9 < v < 5e12 for v in sh.values()) if sh else False)
    st = collect_status()
    ok("采集状态可读", "schedule" in st and "days" in st)
    print(f"\n{'全部通过' if not fails else str(fails) + ' 项失败'}")
    return fails


if __name__ == "__main__":
    raise SystemExit(1 if selfcheck() else 0)
