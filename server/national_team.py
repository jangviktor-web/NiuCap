# -*- coding: utf-8 -*-
"""国家队（中央汇金系）ETF 申赎净买卖追踪。

口径（页面必须照抄，别改）：
  净买入/净卖出 = (当日基金份额 − 前一交易日份额) × 当日单位净值（亿元）
  · 份额增加 → 净买入（净申购）；减少 → 净卖出（净赎回）；无变化 → 0
  · 这是**申赎口径**，与 etf_flow 的成交额口径是两回事，不可混用
  · 篮子 ≠ 汇金实际持仓，全市场申赎无法反推汇金自身买卖，页面需标注

数据来源：
  · 份额：项目种子缓存（上交所 fund_etf_scale_sse + 深交所官方），每日 akshare 增量
  · 净值：天天基金 fund_open_fund_info_em
  · 指数K线：东财 push2his（失败退腾讯），缓存本地

参考实现：https://github.com/wwww1998/national-team-etf-flow （算法已验证）
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import requests

# ---------------------------------------------------------------- 常量
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SHARES_PATH = os.path.join(ROOT, "data", "national_team_shares.json")
NAV_PATH = os.path.join(ROOT, "data", "national_team_nav.json")
KLINE_PATH = os.path.join(ROOT, "data", "national_team_kline.json")
BOARD_PATH = os.path.join(ROOT, "data", "national_team_board.json")

# 23 只汇金基础持仓（2025 年报口径）+ 救市新增品种
BASE23 = {
    "510300", "510310", "510330", "159919", "510050", "510100", "510500", "512500",
    "159922", "512100", "159845", "560010", "159629", "159915", "159952", "159977",
    "588080", "588050", "159901", "510180", "510230", "515800", "560050",
}
# (代码, 名称, 市场, 指数类别)
TARGETS: List[tuple] = [
    ("510300", "沪深300ETF 华泰柏瑞", "sh", "沪深300"),
    ("510310", "沪深300ETF 易方达", "sh", "沪深300"),
    ("510330", "沪深300ETF 华夏", "sh", "沪深300"),
    ("159919", "沪深300ETF 嘉实", "sz", "沪深300"),
    ("515330", "沪深300ETF 天弘", "sh", "沪深300"),
    ("510050", "上证50ETF 华夏", "sh", "上证50"),
    ("510100", "上证50ETF 易方达", "sh", "上证50"),
    ("510500", "中证500ETF 南方", "sh", "中证500"),
    ("512500", "中证500ETF 华夏", "sh", "中证500"),
    ("159922", "中证500ETF 嘉实", "sz", "中证500"),
    ("512100", "中证1000ETF 南方", "sh", "中证1000"),
    ("159845", "中证1000ETF 华夏", "sz", "中证1000"),
    ("560010", "中证1000ETF 广发", "sh", "中证1000"),
    ("159629", "中证1000ETF 富国", "sz", "中证1000"),
    ("159633", "中证1000ETF 易方达", "sz", "中证1000"),
    ("159915", "创业板ETF 易方达", "sz", "创业板"),
    ("159952", "创业板ETF 广发", "sz", "创业板"),
    ("159977", "创业板ETF 天弘", "sz", "创业板"),
    ("159949", "创业板ETF 嘉实", "sz", "创业板"),
    ("588080", "科创50ETF 易方达", "sh", "科创50"),
    ("588050", "科创50ETF 工银", "sh", "科创50"),
    ("588000", "科创50ETF 华夏", "sh", "科创50"),
    ("563360", "A500ETF 华泰柏瑞", "sh", "中证A500"),
    ("512050", "A500ETF 华夏", "sh", "中证A500"),
    ("563800", "A500ETF 广发", "sh", "中证A500"),
    ("563220", "A500ETF 富国", "sh", "中证A500"),
    ("159338", "中证A500ETF 国泰", "sz", "中证A500"),
    ("159352", "中证A500ETF 南方", "sz", "中证A500"),
    ("159361", "中证A500ETF 易方达", "sz", "中证A500"),
    ("159351", "中证A500ETF 嘉实", "sz", "中证A500"),
    ("510180", "上证180ETF 华安", "sh", "上证180"),
    ("510230", "上证180金融ETF 国泰", "sh", "上证180金融"),
    ("159901", "深证100ETF 易方达", "sz", "深证100"),
    ("515800", "中证800ETF 汇添富", "sh", "中证800"),
    ("560050", "MSCI中国A50ETF 汇添富", "sh", "MSCI中国A50"),
]
CAT_MAP = {c: cat for c, _, _, cat in TARGETS}
MKT_OF = {c: m for c, _, m, _ in TARGETS}
KEEP = {c for c, _, _, _ in TARGETS}

# 各类指数 → 东财 secid / 腾讯 code（K线联动）
CAT_INDEX = {
    "沪深300": ("1.000300", "sh000300"),
    "上证50": ("1.000016", "sh000016"),
    "中证500": ("1.000905", "sh000905"),
    "中证1000": ("1.000852", "sh000852"),
    "创业板": ("0.399006", "sz399006"),
    "科创50": ("1.000688", "sh000688"),
    "中证A500": ("1.000510", "sh000510"),
    "上证180": ("1.000010", "sh000010"),
    "深证100": ("0.399330", "sz399330"),
    "中证800": ("1.000906", "sh000906"),
}
HOT = 10           # 明细矩阵最近交易日数
# 官方份额是「T+1 次日发布」：今日收盘份额要到明早才公布。
# 刷新窗口对齐参考项目 GitHub Actions 的真实节奏：
#   早盘 08:00~09:30 主抓（覆盖次日发布），16:00 / 23:00 兜底。
# 早于 WINDOW_START 或落在两个窗口之间不刷，避免空跑打源。
WINDOW_START = "08:00"
WINDOW_END = "10:00"
# 兜底是「小时区间」不是精确分钟：守卫线程的检查时刻分钟偏移随机，
# 精确匹配 "16:00"/"23:00" 几乎永远撞不上（2026-12-11 排查确认）。
FALLBACK_TIMES = ("16:00", "23:00")
FALLBACK_RANGES = (("16:00", "16:59"), ("23:00", "23:59"))
# 官方份额按北京时间发布；显式 UTC+8，不依赖服务器本地时区。
BJ_TZ = timezone(timedelta(hours=8))
ATTEMPT_GAP = 25 * 60   # 数据未发布时同窗口内重试的最小间隔（秒）
COLLECT_AFTER = WINDOW_START   # 兼容旧字段：对外仍说「早盘后自动刷新」
BOARD_TTL = 300    # 前端看板缓存 5 分钟

_BOARD_CACHE: Dict[str, Any] = {"at": 0.0, "data": None}
_BOARD_LOCK = threading.Lock()
_BOARD_REFRESHING = {"v": False}
_KLINE_CACHE: Optional[Dict[str, Any]] = None


# ---------------------------------------------------------------- 工具
def _load(path: str, default: Any) -> Any:
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def _save(path: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def _int_date(d: Any) -> str:
    s = str(d)[:10].replace("-", "").replace("/", "")
    return s[:8] if len(s) >= 8 and s[:8].isdigit() else ""


def _fmt_date(d: str) -> str:
    d = str(d)
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) == 8 and d.isdigit() else d


def _retry(fn, tries=3, gap=2):
    last = None
    for i in range(tries):
        try:
            return fn()
        except Exception as e:
            last = f"{type(e).__name__}: {str(e)[:90]}"
            if i < tries - 1:
                time.sleep(gap)
    raise RuntimeError(last or "retry failed")


def _trade_days(cache: Dict[str, Any]) -> set:
    days = sorted((cache.get("trade_days") or {}).get("days") or [])
    return set(days)


# ---------------------------------------------------------------- 数据采集
def _fetch_shares_incremental(cache: Dict[str, Any]) -> int:
    """增量拉沪市份额（上交所逐日）+ 深市（东财 f84 快照兜底）。返回补入格数。"""
    hist = cache.setdefault("shares", {})
    cal = _trade_days(cache)
    today = _now_bj().replace(tzinfo=None)
    # 只拉最近 12 个工作日（覆盖周末/晚发布），交易日过滤在非交易日兜底时放宽
    window = []
    d = today
    while len(window) < 12:
        ds = d.strftime("%Y%m%d")
        if d.weekday() < 5 and (not cal or ds in cal or ds >= max(cal) if cal else True):
            window.append(ds)
        d -= timedelta(days=1)
    # 沪市：官方逐日
    filled = 0
    try:
        import akshare as ak
        for ds in sorted(window):
            try:
                df = _retry(lambda ds=ds: ak.fund_etf_scale_sse(date=ds), tries=2, gap=2)
            except Exception:
                continue
            if df is None or not len(df):
                continue
            for _, row in df.iterrows():
                code = str(row.get("基金代码")).zfill(6)
                if code not in KEEP:
                    continue
                try:
                    hist.setdefault(ds, {})[code] = float(row.get("基金份额"))
                    filled += 1
                except Exception:
                    pass
    except Exception as e:
        print(f"[nat_team] 沪市份额增量失败: {str(e)[:80]}", flush=True)
    # 深市：优先通达信（一次拉全 14 只，且自带份额日期，可落到真实日期）；
    # 不可用时退深交所官方快照（无日期，只能写 latest）；再退东财 f84 逐只。
    # 2026-12-11 排查记录：东财 push2 全域名 RemoteDisconnected，深市 14 只
    # 自 12-04 起全部断更（每日只剩沪市 21 只），故引入通达信作首选。
    latest = max(hist) if hist else ""
    need = [c for c, _, m, _ in TARGETS if m == "sz"]
    tdx_map = _fetch_tdx_shares(need, hist)
    if tdx_map:
        for code, (v, d) in tdx_map.items():
            # d 已在 _fetch_tdx_shares 里校准到真实交易日
            tgt = d or latest
            if not tgt:
                continue
            row = hist.setdefault(tgt, {})
            old = row.get(code)
            if old is not None and abs(old - v) <= max(1.0, v * 1e-6):
                continue
            row[code] = v
            filled += 1
    else:
        # —— 兜底：交易所快照 / 东财 f84，均不带日期，只能写 latest ——
        prev = {}
        for ds in sorted(hist):
            if ds < latest and any(c in hist[ds] for c in need):
                prev = hist[ds]
        sz_map = _fetch_szse_shares(need)      # 官方快照，{code: 份额}
        for code in need:
            v = sz_map.get(code)
            if v is None:
                try:
                    v = _fetch_em_share(code)  # 兜底：东财 f84
                except Exception:
                    continue
            if not v:
                continue
            p = prev.get(code)
            # 快照与上一交易日完全相同 → 未滚动，跳过，避免伪造新交易日
            if p and abs(v - p) <= max(1.0, p * 1e-9):
                continue
            hist.setdefault(latest, {})[code] = v
            filled += 1
    # 交易日历补全
    try:
        import akshare as ak
        td = sorted({str(x)[:10].replace("-", "") for x in ak.tool_trade_date_hist_sina()["trade_date"]})
        if td:
            cache["trade_days"] = {"days": td, "end": td[-1]}
    except Exception:
        pass
    return filled


# 通达信行情服务器（端口 7709）。实测常见若干 IP 中并非全部可达，按序尝试、
# 任一成功即用；全失败时上层自动退回交易所接口。
TDX_HOSTS = [
    ("180.153.18.170", 7709),
    ("119.147.212.81", 7709),
    ("218.108.98.244", 7709),
    ("123.125.114.144", 7709),
    ("114.80.63.12", 7709),
]


def _fetch_eltdx_shares(need: List[str]) -> Dict[str, tuple]:
    """项目内置 eltdx（通达信 7709 协议、带连接池与多服务器轮询）取 ETF 总份额。

    finance 快照里 zong_gu_ben 字段对 ETF 即总份额，**单位是万股**，需 ×10000。
    实测其服务器池的 finance 数据可能比交易所滞后一交易日、而 updated_date
    仍标成当日（159915 标 20261210 却给 12-09 的 599.37 亿份，12-10 实为
    596.80 亿），所以这里返回的日期只当「标签」，落库前必须过值校验。
    """
    out: Dict[str, tuple] = {}
    try:
        from sources import eltdx_source
        if not eltdx_source.available():
            return out
        client = eltdx_source._get_client()
        full = [("sz" if c.startswith("1") else "sh") + c for c in need]
        batch = client.corporate.finance_batch(codes=full)
        today = _now_bj().strftime("%Y%m%d")
        for r in getattr(batch, "records", ()) or ():
            code = str(getattr(r, "code", "") or "")
            if code not in need:
                continue
            v = getattr(r, "zong_gu_ben_raw_float", None)
            d = _int_date(getattr(r, "updated_date_raw", None))
            if v and v > 0 and "20200101" <= d <= today:
                out[code] = (float(v) * 10000.0, d)   # 万股 → 份
    except Exception as e:
        print(f"[nat_team] eltdx 份额失败: {str(e)[:80]}", flush=True)
    return out


def _fetch_pytdx_shares(need: List[str]) -> Dict[str, tuple]:
    """pytdx 直连通达信取 ETF 总份额（eltdx 不可用或不完整时兜底）。

    与 eltdx 走同一协议同一份 finance 快照，但直连单台服务器；实测
    180.153.18.170 的数据比 eltdx 服务器池更新鲜且 updated_date 自洽。
    """
    out: Dict[str, tuple] = {}
    try:
        from pytdx.hq import TdxHq_API
    except Exception as e:
        print(f"[nat_team] pytdx 不可用: {str(e)[:60]}", flush=True)
        return out
    api = TdxHq_API()
    conn = None
    for host, port in TDX_HOSTS:
        try:
            if api.connect(host, port, time_out=6):
                conn = f"{host}:{port}"
                break
        except Exception:
            continue
    if not conn:
        print("[nat_team] 通达信服务器均不可达，深市退交易所快照", flush=True)
        return out
    today = _now_bj().strftime("%Y%m%d")
    try:
        for code in need:
            mkt = 1 if code.startswith(("5", "6")) else 0
            try:
                f = api.get_finance_info(mkt, code)
            except Exception:
                continue
            if not f:
                continue
            v = f.get("zongguben")
            d = _int_date(f.get("updated_date"))
            if v and v > 0 and "20200101" <= d <= today:
                out[code] = (float(v), d)
    finally:
        try:
            api.disconnect()
        except Exception:
            pass
    if out:
        print(f"[nat_team] pytdx 份额 {len(out)}/{len(need)} 只 @ {conn}", flush=True)
    return out


def _fetch_tdx_shares(need: List[str], hist: Dict[str, Any]) -> Dict[str, tuple]:
    """深市 ETF 总份额 → {code: (份额, 已校准到真实交易日的日期)}。

    eltdx（项目内置、连接池）与 pytdx（直连）各取一次：同一份协议、不同服务器，
    实测新鲜度会差一个交易日。两条候选都先用 _tdx_settle_date 把日期校准到
    真实交易日，再取校准后更晚的那条——既用上内置 eltdx，又不会被它滞后的
    日期标签拖住一天。全失败返回 {}，由上层退交易所快照。
    """
    cands: Dict[str, list] = {}
    for src in (_fetch_eltdx_shares(need), _fetch_pytdx_shares(need)):
        for code, (v, d) in (src or {}).items():
            day = _tdx_settle_date(hist, code, v, d) if d else ""
            if day:
                cands.setdefault(code, []).append((day, v))
    out: Dict[str, tuple] = {}
    for code, lst in cands.items():
        lst.sort(key=lambda x: x[0])
        day, v = lst[-1]
        out[code] = (v, day)
    if out:
        late = max(v[1] for v in out.values())
        print(f"[nat_team] 通达信深市份额 {len(out)}/{len(need)} 只，校准后最新至 {late}", flush=True)
    return out


def _tdx_settle_date(hist: Dict[str, Any], code: str, v: float, d: str) -> str:
    """用「份额值」反推这条快照真正属于哪个交易日。

    通达信的日期标签不可全信：实测 eltdx 服务器池的 finance 快照滞后一交易日，
    却把日期标成当日。若直接按标签落库，就等于把昨天的份额写进今天——当日
    深市净买入恒为 0，次日再把两天的变化一起灌进去（2026-12-11 的错标即此因）。

    做法：拿缓存当锚。值若与 d 日已有的相同 → d 可信；若与 d 之前最近一个有
    数据的交易日相同 → 说明是那天的旧数据，退回到那一天；都对不上才认 d。
    """
    def close(a: float, b: float) -> bool:
        return abs(a - b) <= max(1.0, abs(b) * 1e-6)

    cur = (hist.get(d) or {}).get(code)
    if cur is not None and close(cur, v):
        return d
    for pd_ in reversed([x for x in sorted(hist) if x < d]):
        pv = (hist.get(pd_) or {}).get(code)
        if pv is None:
            continue
        if close(pv, v):
            return pd_
        break       # 最近一个前日有值但不等 → 不是滞后标签，认 d
    return d


def _fetch_szse_shares(need: List[str]) -> Dict[str, float]:
    """深交所官方 ETF 基金份额快照（当前规模，单位:份），返回 {code: 份额}。

    akshare 1.18.22 的 fund_etf_scale_szse() 把 xlsx 的 bytes 直接丢给
    read_excel（应为 file-like），本地直接抛 TypeError，所以这里自己拉同一接口、
    用 BytesIO 包一层再解析。返回的是「当前」规模——因为深交所只提供最新快照，
    用于补最新数据日即可（历史深市数据已在缓存种子中）。
    """
    out: Dict[str, float] = {}
    try:
        import io
        import pandas as pd
        url = "https://fund.szse.cn/api/report/ShowReport"
        params = {"SHOWTYPE": "xlsx", "CATALOGID": "1000_lf", "TABKEY": "tab1",
                  "random": "0.07610353191740105"}
        headers = {"Referer": "https://fund.szse.cn/marketdata/fundslist/index.html",
                   "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                 "AppleWebKit/537.36 (KHTML, like Gecko) "
                                 "Chrome/120.0.0.0 Safari/537.36"}
        r = _retry(lambda: requests.get(url, params=params, headers=headers, timeout=30),
                   tries=2, gap=2)
        df = pd.read_excel(io.BytesIO(r.content), engine="openpyxl",
                           dtype={"基金代码": str})
        want = set(need)
        for _, row in df.iterrows():
            code = str(row.get("基金代码") or "").zfill(6)
            if code not in want:
                continue
            raw = str(row.get("当前规模(份)") or "").replace(",", "").strip()
            try:
                out[code] = float(raw)
            except Exception:
                pass
    except Exception as e:
        print(f"[nat_team] 深交所份额快照失败: {str(e)[:90]}", flush=True)
    return out


def _fetch_em_share(code: str) -> Optional[float]:
    secid = ("1." if code.startswith(("5", "6")) else "0.") + code
    url = ("https://push2.eastmoney.com/api/qt/stock/get?invt=2&fltt=2"
           "&fields=f57,f84&secid=" + secid)
    j = _retry(lambda: requests.get(
        url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
        timeout=15).json(), tries=2, gap=1)
    v = (j.get("data") or {}).get("f84")
    return float(v) if v is not None else None


def _fetch_nav() -> Dict[str, Dict[str, float]]:
    nav = _load(NAV_PATH, {})
    try:
        import akshare as ak
        for code, _, _, _ in TARGETS:
            try:
                df = _retry(lambda c=code: ak.fund_open_fund_info_em(
                    symbol=c, indicator="单位净值走势"), tries=2, gap=2)
                m = nav.setdefault(code, {})
                for _, row in df.iterrows():
                    ds = _int_date(row.get("净值日期"))
                    if ds:
                        try:
                            m[ds] = float(row.get("单位净值"))
                        except Exception:
                            pass
            except Exception:
                continue
        _save(NAV_PATH, nav)
    except Exception as e:
        print(f"[nat_team] 净值拉取失败: {str(e)[:80]}", flush=True)
    return nav


def _now_bj(now: Optional[datetime] = None) -> datetime:
    return now if now is not None else datetime.now(BJ_TZ)


def in_window(now: Optional[datetime] = None) -> bool:
    """当前（北京时间）是否落在允许的刷新窗口（早盘主抓 / 下午与晚间兜底）。"""
    hm = _now_bj(now).strftime("%H:%M")
    if WINDOW_START <= hm <= WINDOW_END:
        return True
    return any(lo <= hm <= hi for lo, hi in FALLBACK_RANGES)


def _expected_date(cache: Dict[str, Any], today: Optional[datetime] = None) -> str:
    """按 T+1 发布口径，今天「应该已经能拿到」的最新份额日期（YYYYMMDD）。

    = 今天之前的最后一个交易日。优先用缓存里的交易日历；日历缺失或
    过期（最新日距今 >14 天）时退化为「跳过周末」的工作日推算——
    节假日会多试几次窗口（有 ATTEMPT_GAP 节流），无害。
    """
    t = _now_bj(today).replace(tzinfo=None)
    cal = sorted(_trade_days(cache))
    if cal and cal[-1] >= (t - timedelta(days=14)).strftime("%Y%m%d"):
        prev = [d for d in cal if d < t.strftime("%Y%m%d")]
        if prev:
            return prev[-1]
    d = t - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.strftime("%Y%m%d")


def _covered_date(cache: Dict[str, Any]) -> str:
    """沪深两边都齐全的最新份额日期（YYYYMMDD）。

    深市 T+1 发布、天然比沪市晚一天。幂等若只看 max(shares)（由沪市推进），
    就会出现「沪市已到位 → 判定已刷新 → 深市那一天永远补不上」的死锁变种。
    这里要求某日 35 只全在，才算该日真正覆盖。
    """
    hist = cache.get("shares") or {}
    sz = [c for c, _, m, _ in TARGETS if m == "sz"]
    sh = [c for c, _, m, _ in TARGETS if m == "sh"]
    best = ""
    for d, row in hist.items():
        if d <= best or not isinstance(row, dict):
            continue
        if all(c in row for c in sz) and all(c in row for c in sh):
            best = d
    return best


def refresh(force: bool = False) -> Optional[Dict[str, Any]]:
    """按「数据日」幂等刷新份额+净值，清看板缓存。

    官方份额 T+1 发布，所以一天真正能拿到的新数据只有一次。幂等判断
    按「应有数据日」：已有份额日期 >= 上一个交易日才跳过，应有日期
    每天自然推进。⚠️ 不要写成 meta.last_date >= have——首次刷新后
    两者相等、have 不刷新就永不推进，会死锁成永远跳过（2026-12-04
    上线后数据停在 12-03 一周即此因）。数据未发布时靠 ATTEMPT_GAP
    节流重试，不空打源。force=true 无视窗口与幂等，用于手动补数。
    """
    global _BOARD_CACHE
    cache = _load(SHARES_PATH, {"shares": {}})
    # 用「沪深齐备日」而非 max(shares)：后者由沪市推进，会让滞后的深市永远补不上
    have = _covered_date(cache)
    if not force and not in_window():
        return None
    if not force:
        # 数据日幂等：已有数据已覆盖「应有数据日」才跳过
        if have and have >= _expected_date(cache):
            return None
        # 数据还没发布（have 落后）时节流重试，避免窗口内反复打源
        last_attempt = _load_meta().get("last_attempt", 0) or 0
        if time.time() - last_attempt < ATTEMPT_GAP:
            return None
    n = _fetch_shares_incremental(cache)
    _save(SHARES_PATH, cache)
    nav = _fetch_nav()
    new_date = max(cache.get("shares") or [""])
    _save_meta({"last_refresh": time.time(), "last_attempt": time.time(),
                "last_date": new_date})
    _BOARD_CACHE = {"at": 0.0, "data": None}
    print(f"[nat_team] 刷新完成：份额 +{n} 格，份额日期至 {new_date}", flush=True)
    return {"ok": True, "shares_added": n, "last_date": new_date, "nav_n": len(nav)}


def _meta_path() -> str:
    return os.path.join(ROOT, "data", "national_team_meta.json")


def _load_meta() -> Dict[str, Any]:
    return _load(_meta_path(), {})


def _save_meta(m: Dict[str, Any]) -> None:
    cur = _load_meta()
    cur.update(m)
    _save(_meta_path(), cur)


# ---------------------------------------------------------------- K线
def _fetch_kline(secid: str, tx_code: str, dates: List[str]) -> List[Optional[Dict]]:
    """东财日K，失败退腾讯；再失败用缓存补。dates 为 YYYYMMDD。"""
    global _KLINE_CACHE
    if _KLINE_CACHE is None:
        _KLINE_CACHE = _load(KLINE_PATH, {})
    cache = _KLINE_CACHE.setdefault("cat", {})
    key = secid
    m: Dict[str, list] = {}
    # 东财（按年分片）
    for y in sorted({d[:4] for d in dates}):
        url = ("https://push2his.eastmoney.com/api/qt/stock/kline/get"
               "?fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56"
               "&ut=7eea3edcaed734bea9cbfc24409ed989&klt=101&fqt=0&secid=%s"
               "&beg=%s0101&end=%s1231&smplmt=10000&lmt=200000" % (secid, y, y))
        try:
            ks = _retry(lambda: (requests.get(url, headers={
                "User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
                timeout=20).json().get("data") or {}).get("klines"), tries=2, gap=1)
            for line in ks or []:
                f = line.split(",")
                k = f[0].replace("-", "")
                if len(k) == 8 and k.isdigit():
                    m[k] = [round(float(f[1]), 3), round(float(f[3]), 3),
                            round(float(f[4]), 3), round(float(f[2]), 3)]  # o,h,l,c
        except Exception:
            pass
    # 腾讯兜底
    if not m:
        for y in sorted({d[:4] for d in dates}):
            url = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
                   "?param=%s,day,%d-01-01,%d-12-31,800,qfq" % (tx_code, int(y), int(y)))
            try:
                j = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20).json()
                rows = ((j.get("data") or {}).get(tx_code) or {})
                rows = rows.get("qfqday") or rows.get("day") or []
                for f in rows:
                    if len(f) >= 5 and "-" in str(f[0]):
                        k = str(f[0]).replace("-", "")
                        m[k] = [round(float(f[1]), 3), round(float(f[3]), 3),
                                round(float(f[4]), 3), round(float(f[2]), 3)]
            except Exception:
                pass
    # 回写缓存并合并
    sub = cache.setdefault(key, {})
    sub.update(m)
    out = []
    for d in dates:
        if d in m:
            o, h, l, c = m[d]
            out.append({"d": d, "o": o, "h": h, "l": l, "c": c})
        elif d in sub:
            o, h, l, c = sub[d]
            out.append({"d": d, "o": o, "h": h, "l": l, "c": c})
        else:
            out.append(None)
    return out


def _save_kline() -> None:
    if _KLINE_CACHE is not None:
        # 只留最近 3 年，防膨胀
        keep = set()
        for c in _KLINE_CACHE.get("cat", {}).values():
            keep.update(c.keys())
        for sec, sub in _KLINE_CACHE.get("cat", {}).items():
            _KLINE_CACHE["cat"][sec] = {k: v for k, v in sub.items() if k in keep}
        _save(KLINE_PATH, _KLINE_CACHE)


# ---------------------------------------------------------------- 计算
def _compute() -> Dict[str, Any]:
    cache = _load(SHARES_PATH, {"shares": {}})
    shares = cache.get("shares") or {}
    nav_data = _load(NAV_PATH, {})
    dates = sorted(d for d, m in shares.items() if m)
    if not dates:
        return {"ok": False, "error": "份额缓存为空，请先刷新"}

    # 逐标的净买卖序列
    daily: List[Dict[str, Any]] = []
    for code, name, mkt, cat in TARGETS:
        prev = None
        last_nav = None
        prev_nav = None
        for ds in dates:
            v = shares.get(ds, {}).get(code)
            if v is None:
                continue
            nn = nav_data.get(code, {}).get(ds)
            if nn is not None:
                prev_nav = last_nav
                last_nav = nn
            net = (v - prev) * last_nav if (prev is not None and last_nav is not None) else None
            # 份额折算（合并/拆分）：份额骤变且净值反向等比联动 → 非申赎，置 0
            if prev is not None and v != prev and net is not None and prev_nav and last_nav:
                rs = v / prev
                rn = last_nav / prev_nav
                if abs(rs - 1.0) > 0.30 and (rs - 1.0) * (rn - 1.0) < 0 and 0.6 < rs * rn < 1.6:
                    net = 0.0
            daily.append({"d": ds, "c": code, "n": name, "m": mkt, "cat": cat,
                          "s": v, "w": last_nav, "f": net})
            prev = v

    items_by: Dict[str, Dict[str, Dict]] = {}
    for it in daily:
        items_by.setdefault(it["d"], {})[it["c"]] = it
    all_dates = sorted({it["d"] for it in daily})

    # 沪深同步日：两市都发布到同一天才认，否则回退到共同交易日
    sh_have, sz_have = set(), set()
    for ds in all_dates:
        codes = set(items_by.get(ds, {}))
        if any(MKT_OF.get(c) == "sh" for c in codes):
            sh_have.add(ds)
        if any(MKT_OF.get(c) == "sz" for c in codes):
            sz_have.add(ds)
    common = sorted(sh_have & sz_have)
    cut = common[-1] if common else all_dates[-1]
    dates = [d for d in all_dates if d <= cut]
    if not dates:
        return {"ok": False, "error": "沪深份额无同步交易日"}
    today = dates[-1]

    # 每日合计 / 分类合计（亿元）
    date_total: Dict[str, float] = {}
    cat_total: Dict[str, Dict[str, float]] = {}
    for ds in dates:
        vals = [x for x in items_by.get(ds, {}).values() if x["f"] is not None]
        date_total[ds] = sum(x["f"] for x in vals) / 1e8
        per: Dict[str, float] = {}
        for x in vals:
            per[x["cat"]] = per.get(x["cat"], 0.0) + x["f"] / 1e8
        cat_total[ds] = per

    def _sum(days: List[str]) -> float:
        return round(sum(date_total.get(d, 0.0) for d in days), 2)

    kpis = {
        "today": _sum([today]),
        "week": _sum(dates[-5:]),
        "month": _sum(dates[-21:]),
        "halfyear": _sum(dates[-120:]),
        "year": _sum(dates[-242:]),
        "ytd": _sum([d for d in dates if d[:4] == today[:4]]),
    }

    # 2025-12-31 基线（倍量用）
    base_mv: Dict[str, float] = {}
    base_sh: Dict[str, float] = {}
    for code, _, _, _ in TARGETS:
        base_sh[code] = (shares.get("20251231", {}).get(code) or 0) / 1e8
        nv = None
        for ds in sorted(nav_data.get(code, {})):
            if ds <= "20251231":
                nv = nav_data[code][ds]
        base_mv[code] = (base_sh[code] * (nv or 0))

    # 分品种汇总（近一周 / 近一月）
    etfs: List[Dict[str, Any]] = []
    for code, name, mkt, cat in TARGETS:
        dd = {}
        prev_sh = None
        for ds in dates:
            it = items_by.get(ds, {}).get(code)
            if it:
                if prev_sh is not None:
                    dd[_fmt_date(ds)] = round((it["s"] - prev_sh) / 1e8, 4)
                prev_sh = it["s"]
        series = {}
        for ds in dates:
            it = items_by.get(ds, {}).get(code)
            series[_fmt_date(ds)] = round((it["f"] or 0) / 1e8, 3) if it else None
        wk = sum((items_by.get(d, {}).get(code, {}).get("f") or 0) for d in dates[-5:]) / 1e8
        mo = sum((items_by.get(d, {}).get(code, {}).get("f") or 0) for d in dates[-21:]) / 1e8
        td = (items_by.get(today, {}).get(code, {}).get("f") or 0) / 1e8
        it = items_by.get(today, {}).get(code, {})
        etfs.append({
            "c": code, "n": name, "m": "沪" if mkt == "sh" else "深", "cat": cat,
            "base": "汇金基础" if code in BASE23 else "救市新增",
            "today": round(td, 3), "week": round(wk, 3), "month": round(mo, 3),
            "last_share": round((it.get("s") or 0) / 1e8, 2),
            "last_nav": it.get("w") or 0,
            "s2025": round(base_sh.get(code, 0), 2),
            "dsh": dd, "series": series,
        })
    etfs.sort(key=lambda x: x["month"], reverse=True)

    # 同类指数归集
    cats: Dict[str, Dict[str, Any]] = {}
    for cat in sorted({c for _, _, _, c in TARGETS}):
        es = [e for e in etfs if e["cat"] == cat]
        cats[cat] = {
            "n": len(es),
            "today": round(sum(e["today"] for e in es), 3),
            "week": round(sum(e["week"] for e in es), 3),
            "month": round(sum(e["month"] for e in es), 3),
            "share": round(sum(e["last_share"] for e in es), 2),
            "mv2025": round(sum(e["s2025"] * (nav_data.get(e["c"], {}).get("20251231") or 0) for e in es), 2),
        }
    cat_order = sorted(cats, key=lambda c: cats[c]["month"], reverse=True)

    # 累计持仓市值（按日）
    last_seen: Dict[str, tuple] = {}
    mv_total: Dict[str, float] = {}
    for ds in dates:
        tot = 0.0
        for code, _, _, _ in TARGETS:
            it = items_by.get(ds, {}).get(code)
            if it and it.get("w"):
                last_seen[code] = (it["s"], it["w"])
            s, w = last_seen.get(code, (None, None))
            if s and w:
                tot += s * w
        mv_total[_fmt_date(ds)] = round(tot / 1e8, 1)

    # 明细矩阵（最近 HOT 日，含倍量）
    hot_dates = [_fmt_date(d) for d in dates[-HOT:]]
    matrix: List[Dict[str, Any]] = []
    for e in etfs:
        bz = e["s2025"] * 0.001 if e["s2025"] > 0 else None
        cells = []
        for d in hot_dates:
            v = e["series"].get(d)
            m = (e["dsh"].get(d) / bz) if (bz and e["dsh"].get(d) is not None) else None
            cells.append({"v": v, "m": round(m, 2) if m is not None else None})
        matrix.append({"c": e["c"], "n": e["n"], "m": e["m"], "cat": e["cat"],
                       "base": e["base"], "cells": cells})

    # 分类每日矩阵
    cat_matrix: List[Dict[str, Any]] = []
    for cat in cat_order:
        es = [e for e in etfs if e["cat"] == cat]
        mv25 = cats[cat]["mv2025"]
        cbz = mv25 * 0.001 if mv25 > 0 else None
        cells = []
        for d in hot_dates:
            v = round(sum(e["series"].get(d) or 0 for e in es), 3)
            m = (v / cbz) if (cbz and v is not None) else None
            cells.append({"v": v, "m": round(m, 2) if m is not None else None})
        cat_matrix.append({"cat": cat, "n": len(es), "cells": cells})

    # 指数K线联动（近 250 交易日，减少请求量）
    plot_dates = dates[-250:]
    kline: Dict[str, List] = {"中证全指": []}
    zz = _fetch_kline("1.000985", "sh000985", plot_dates)
    kline["中证全指"] = zz
    qd: Dict[str, List] = {"中证全指": [round(date_total.get(d, 0), 3) for d in plot_dates]}
    for cat, (secid, tx) in CAT_INDEX.items():
        kline[cat] = _fetch_kline(secid, tx, plot_dates)
        qd[cat] = [round(cat_total.get(d, {}).get(cat, 0), 3) for d in plot_dates]
    _save_kline()

    return {
        "ok": True,
        "asof": _fmt_date(today),
        "updated": _now_bj().strftime("%Y-%m-%d %H:%M"),
        "count": len(etfs),
        "kpis": kpis,
        "dates": [_fmt_date(d) for d in plot_dates],
        "date_total": [round(date_total.get(d, 0), 3) for d in plot_dates],
        "bars": [{"d": _fmt_date(d), "v": round(date_total.get(d, 0), 3)} for d in dates[-21:]],
        "mv_total": mv_total,
        "etfs": etfs,
        "cats": [{"cat": c, **cats[c]} for c in cat_order],
        "cat_matrix": cat_matrix,
        "matrix": matrix,
        "hot_dates": hot_dates,
        "kline": kline,
        "qd": qd,
        "kline_names": ["中证全指"] + list(CAT_INDEX.keys()),
        "disclaimer": "篮子为汇金系相关宽基 ETF（含 23 只基础持仓 + 救市新增），篮子≠汇金实际持仓；"
                      "全市场申赎无法反推汇金自身买卖。净买卖为份额口径估算，非盘中实时流量，不构成投资建议。",
    }


def _board_refresh_bg() -> None:
    """后台重算看板：有旧数据时先返回旧值，避免首屏阻塞 20s+。"""
    with _BOARD_LOCK:
        if _BOARD_REFRESHING["v"]:
            return
        _BOARD_REFRESHING["v"] = True

    def run():
        try:
            data = _compute()
            if data.get("ok"):
                ts = time.time()
                _save(BOARD_PATH, {"at": ts, "data": data})
                _BOARD_CACHE.update({"at": ts, "data": data})
        except Exception:
            pass
        finally:
            _BOARD_REFRESHING["v"] = False

    threading.Thread(target=run, daemon=True).start()


def board(force: bool = False) -> Dict[str, Any]:
    now = time.time()
    if not force:
        # 冷启动：先读磁盘快照，重启后首屏不再等 _compute（约 20~30s）
        if _BOARD_CACHE["data"] is None:
            disk = _load(BOARD_PATH, None)
            if isinstance(disk, dict) and disk.get("data"):
                _BOARD_CACHE.update({"at": float(disk.get("at") or 0), "data": disk["data"]})
        if _BOARD_CACHE["data"]:
            age = now - _BOARD_CACHE["at"]
            if age < BOARD_TTL:
                return _BOARD_CACHE["data"]
            stale = dict(_BOARD_CACHE["data"])
            stale["stale"] = True
            stale["cache_age_sec"] = int(max(0, age))
            _board_refresh_bg()
            return stale
    try:
        data = _compute()
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}
    _BOARD_CACHE.update({"at": now, "data": data})
    try:
        _save(BOARD_PATH, {"at": now, "data": data})
    except Exception:
        pass
    return data


def status() -> Dict[str, Any]:
    cache = _load(SHARES_PATH, {"shares": {}})
    sh = cache.get("shares") or {}
    meta = _load_meta()
    sz = [c for c, _, m, _ in TARGETS if m == "sz"]
    deep_date = max((d for d, row in sh.items()
                     if isinstance(row, dict) and all(c in row for c in sz)), default="")
    return {
        "ok": True,
        "days": len(sh),
        "last_date": max(sh) if sh else "",
        "covered_date": _covered_date(cache),
        "deep_date": deep_date,
        "nav_days": len(_load(NAV_PATH, {})),
        "targets": len(TARGETS),
        "base23": len(BASE23),
        "last_refresh": meta.get("last_refresh", 0),
        "schedule": "每交易日 08:00~10:00 主抓（16:00~16:59/23:00~23:59 兜底，北京时间）· 按应有数据日幂等",
        "window": WINDOW_START + "~" + WINDOW_END,
        "fallback": list(FALLBACK_TIMES),
        "in_window": in_window(),
        "publish_lag": "T+1：深市份额次日发布，故沪深齐备日通常比沪市最新日晚一个交易日",
        "mode": "自动定时 + 手动补数（🔄 按钮 force 刷新）",
        "source": "沪市=上交所逐日 · 深市=通达信 zongguben（带份额日期）· 兜底 深交所快照/东财 f84",
    }


def selfcheck() -> None:
    ok = lambda c, m: print(("  OK  " if c else " FAIL ") + m)
    sh = _load(SHARES_PATH, {"shares": {}}).get("shares") or {}
    ok(len(sh) > 200, f"份额种子缓存 {len(sh)} 交易日")
    ok(len(TARGETS) >= 30, f"标的篮子 {len(TARGETS)} 只")
    ok(len(BASE23) == 23, "汇金基础口径 23 只")
    ok(len({c for c, _, _, _ in TARGETS}) == len(TARGETS), "标的代码无重复")
    ok(all(c in KEEP for c in BASE23), "基础口径均在篮子内")
    d = board()
    ok(bool(d.get("ok")), f"看板计算成功（{d.get('asof', d.get('error'))}）")
    if d.get("ok"):
        ok(len(d["etfs"]) == len(TARGETS), f"分品种 {len(d['etfs'])} 行")
        ok(len(d["hot_dates"]) == HOT, f"明细矩阵 {len(d['hot_dates'])} 列")
        ok(set(d["kpis"]) == {"today", "week", "month", "halfyear", "year", "ytd"}, "6 项 KPI 齐全")
        ok(all(k in d["kline"] for k in d["kline_names"]), f"K线 {len(d['kline_names'])} 类齐全")
        ok("篮子≠汇金实际持仓" in d["disclaimer"], "免责口径标注在")


if __name__ == "__main__":
    print("=== national_team selfcheck ===")
    selfcheck()
