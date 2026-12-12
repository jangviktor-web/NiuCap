"""连板梯队 + 情绪周期（蒸馏 easy-stock 超短连板 / 复用 #95 市场情绪周期）

- 今日涨停：复用 moves.detect_moves（零新增采集，与 /api/moves 同源）。
- 连板天数：只对「今日涨停子集」取近 12 日 K 线（get_kline，腾讯/新浪），
  全市场 ~5500 只逐只取数不可行 → 只算涨停子集（几十~一百只）。
- 按交易日对齐：周末/节假日不误判连板（easy-stock 的 trading_calendar 踩过的坑）。
- 性能（2026-12-12 重构）：
  实测冷启动 ≈ 40s，其中拉全市场快照 22s、逐只 K 线 17s。用户不该盯着空白
  等 40s，所以改成三层：
    ① 结果持久化到 data/limitup_cache.json（连板天数）+ limitup_ladder.json
       （完整响应），进程重启后秒读；
    ② 接口 stale-while-revalidate：有旧数据先返回并标注数据时间，后台线程刷新；
    ③ 真·冷启动（新装机/换交易日）返回 computing + progress（阶段 + 已等待
       秒数），前端显示进度条轮询补满。
  另外 K 线取数由串行改 4 并发，17s → 约 5s。
- 情绪周期：#95 market_phase 已做 6 阶段，本模块只取快照注入，不重造。
"""

import json
import os
import time
import threading
import datetime as _dt
from typing import Any, Callable, Dict, List, Optional

import datasource as ds
import moves as mvs

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CACHE_FILE = os.path.join(_ROOT, "data", "limitup_cache.json")
_LADDER_FILE = os.path.join(_ROOT, "data", "limitup_ladder.json")

# 按交易日缓存：date -> {"board_days": {code:int}, "yest": {code:float}, "ts":float}
_LIMIT_CACHE: Dict[str, Any] = {}
# 完整 API 响应缓存：{"date": "...", "ts": float, "data": {...}}
_LADDER_MEM: Dict[str, Any] = {}
_CACHE_LOCK = threading.Lock()
_DISK_LOADED = False

# 计算状态（给前端做进度条）：只在单飞线程里写
_STATE: Dict[str, Any] = {
    "running": False, "phase": "", "started": 0.0, "done": 0, "total": 0,
    "date": "", "err": None, "last_start": 0.0,
}
_MIN_REFRESH_GAP = 20.0     # 两次重算最小间隔（秒），避免 30s 轮询把线程堆起来
_KLINE_WORKERS = 4          # K 线并发数：实测 4 并发稳定，再高容易触发上游限流
_KEEP_DAYS = 8              # 磁盘只保留最近 8 个交易日，防文件无限涨
_LAST_SAVE = 0.0            # 完整响应落盘节流


def _limit_pct(code: str) -> float:
    c = code.replace("sh", "").replace("sz", "").replace("bj", "")
    if code.startswith("bj"):
        return 30.0
    if c.startswith(("300", "301", "302", "688", "689")):
        return 20.0
    return 10.0


def _is_st(name: str) -> bool:
    return "ST" in (name or "").upper()


def _trading_day(d: _dt.date) -> bool:
    """是否 A 股交易日：跳过周末 + 法定休市日（节假日表见 holidays.py）。

    2026-12-12 修复：旧实现只跳周末，国庆/春节等工作日休市仍被当成交易日，
    连板页会拿上一交易日的快照硬标成「今天」。
    """
    if d.weekday() >= 5:
        return False
    try:
        import holidays as hol
        return not hol.is_market_holiday(d.isoformat())
    except Exception:
        return True


def _recent_trading_day(d: _dt.date, span: int = 20) -> _dt.date:
    """从 d 往前回溯到最近一个交易日（含 d 本身）。"""
    cur = d
    for _ in range(span):
        if _trading_day(cur):
            return cur
        cur -= _dt.timedelta(days=1)
    return d


def _today_str() -> str:
    return _dt.date.today().isoformat()


def target_date() -> str:
    """本次该展示的数据日：交易日=今天，非交易日=最近交易日。"""
    today = _dt.date.today()
    return (_recent_trading_day(today) if not _trading_day(today) else today).isoformat()


def _count_board_days(pcts: List[float], lim: float) -> int:
    """从最新一日往前数连续达到涨停幅度的天数（pcts 由旧到新）。"""
    days = 0
    for p in reversed(pcts):
        if p >= lim - 0.5:  # 容差半个百分点
            days += 1
        else:
            break
    return days


# ---------------------------------------------------------------- 磁盘持久化

def _atomic_write(path: str, obj: Any) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def _prune(d: Dict[str, Any]) -> Dict[str, Any]:
    if len(d) <= _KEEP_DAYS:
        return d
    keep = sorted(d.keys())[-_KEEP_DAYS:]
    return {k: d[k] for k in keep}


def _load_disk() -> None:
    """懒加载磁盘缓存（进程启动后第一次取数时读一次）。"""
    global _DISK_LOADED
    if _DISK_LOADED:
        return
    _DISK_LOADED = True
    try:
        if os.path.exists(_CACHE_FILE):
            with open(_CACHE_FILE, encoding="utf-8") as f:
                obj = json.load(f)
            if isinstance(obj, dict):
                _LIMIT_CACHE.update(obj)
        if os.path.exists(_LADDER_FILE):
            with open(_LADDER_FILE, encoding="utf-8") as f:
                obj = json.load(f)
            if isinstance(obj, dict) and obj.get("data"):
                _LADDER_MEM[obj.get("date") or ""] = obj
    except Exception as e:                      # noqa: BLE001
        print(f"[limitup] 读磁盘缓存失败（忽略，重算）：{type(e).__name__}: {e}")


def _save_disk() -> None:
    try:
        with _CACHE_LOCK:
            obj = _prune(dict(_LIMIT_CACHE))
        _atomic_write(_CACHE_FILE, obj)
    except Exception as e:                      # noqa: BLE001
        print(f"[limitup] 写磁盘缓存失败（忽略）：{type(e).__name__}: {e}")


def _save_ladder(date: str, data: Dict[str, Any]) -> None:
    try:
        payload = {"date": date, "ts": time.time(), "data": data}
        with _CACHE_LOCK:
            _LADDER_MEM[date] = payload
        _atomic_write(_LADDER_FILE, payload)
    except Exception as e:                      # noqa: BLE001
        print(f"[limitup] 写梯队缓存失败（忽略）：{type(e).__name__}: {e}")


def ladder_cache(date: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """上次算好的完整响应（内存 → 磁盘）。用于 SWR 秒开。"""
    _load_disk()
    d = date or target_date()
    with _CACHE_LOCK:
        hit = _LADDER_MEM.get(d)
    if not hit:
        return None
    return hit


def get_cached(date: Optional[str] = None) -> Optional[Dict[str, Any]]:
    _load_disk()
    return _LIMIT_CACHE.get(date or target_date())


def is_stale(cached: Optional[Dict[str, Any]], date: str) -> bool:
    """缓存是否需要在后台重算。

    口径：缓存 ts 晚于该交易日 15:05（或日期已翻篇）→ 收盘数据齐全，算新；
    当日 15:05 前算的 = 盘中快照，收盘后要重算；没有缓存 = stale。
    """
    if not cached:
        return True
    ts = float(cached.get("ts") or 0)
    if ts <= 0:
        return True
    dt = _dt.datetime.fromtimestamp(ts)
    try:
        d = _dt.date.fromisoformat(date)
    except ValueError:
        return True
    if dt.date() > d:
        return False
    if dt.date() < d:
        return True
    return (dt.hour, dt.minute) < (15, 5)


# ---------------------------------------------------------------- 计算

def _local_closes(codes: List[str], date: str, span: int = 12) -> Dict[str, List[float]]:
    """从本地 daily_bars 批量取最近 span 根收盘价（一次 SQL，毫秒级）。

    为什么加这一层：网络逐只取 12 根 K 线实测 1.7s/只，38 只 = 64s；本地库
    已有 5613 只到最近交易日的日线（每日收盘落库），同一个计算 <1s。
    只接受「最后一根正好是目标交易日」的序列——停牌股最后一条早于目标日，
    拿它算连板会把停牌前当成连续涨停，宁可回退网络。
    """
    if not codes:
        return {}
    try:
        import sqlite3
        import store
    except Exception:
        return {}
    start = (_dt.date.fromisoformat(date) - _dt.timedelta(days=90)).isoformat()
    ph = ",".join("?" * len(codes))
    sql = ("SELECT code, date, close FROM daily_bars "
           "WHERE code IN (%s) AND date <= ? AND date >= ? ORDER BY code, date" % ph)
    seq: Dict[str, List[Any]] = {}
    try:
        conn = sqlite3.connect(store.DB_PATH, timeout=20.0)
        try:
            for code, d, close in conn.execute(sql, list(codes) + [date, start]):
                if close and close > 0:
                    seq.setdefault(code, []).append((d, float(close)))
        finally:
            conn.close()
    except Exception as e:                      # noqa: BLE001
        print(f"[limitup] 本地日线读取失败（回退网络）：{type(e).__name__}: {e}")
        return {}
    out: Dict[str, List[float]] = {}
    for code, arr in seq.items():
        if len(arr) < 2 or arr[-1][0] != date:
            continue                            # 停牌 / 未落库 → 交给网络
        out[code] = [x[1] for x in arr[-span:]]
    return out


def _compute_board_days(limit_codes: List[Dict[str, Any]], date: str,
                        progress: bool = False,
                        workers: int = _KLINE_WORKERS) -> Dict[str, Any]:
    """对涨停子集算连板天数 + 昨日反馈。

    取数顺序：本地 daily_bars（毫秒）→ 缺失的逐只走网络（线程池并发）。
    每只 ~0.45s 且腾讯有 0.4s 全局节流，并发只能省掉等待、不能突破节流，
    所以「本地优先」才是真正的加速手段（64s → <1s）。
    """
    board_days: Dict[str, int] = {}
    yest: Dict[str, float] = {}
    codes = [it["code"] for it in limit_codes]
    local = _local_closes(codes, date)
    if progress:
        with _CACHE_LOCK:
            _STATE["done"] = len(local)

    def one(it: Dict[str, Any]):
        code = it["code"]
        closes = local.get(code)
        if not closes:
            try:
                kl = ds.get_kline(code, "1d", count=12, use_cache=True)
            except Exception:
                kl = []
            closes = [r["close"] for r in kl]
        pcts: List[float] = []
        for i in range(1, len(closes)):
            prev, cur = closes[i - 1], closes[i]
            if prev > 0:
                pcts.append((cur - prev) / prev * 100.0)
        lim = 5.0 if _is_st(it.get("name", "")) else _limit_pct(code)
        bd = _count_board_days(pcts, lim)
        yp = round(pcts[-2], 2) if len(pcts) >= 2 else None
        return code, bd, yp

    # ① 本地有日线的（绝大多数）：同步算，毫秒级
    for it in limit_codes:
        if it["code"] in local:
            code, bd, yp = one(it)
            board_days[code] = bd
            if yp is not None:
                yest[code] = yp
    if progress:
        with _CACHE_LOCK:
            _STATE["done"] = len(board_days)

    # ② 本地缺的（停牌/未落库/新上市）：走网络，线程池并发
    miss = [it for it in limit_codes if it["code"] not in local]
    if workers > 1 and len(miss) > 4:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(one, it) for it in miss]
            for f in as_completed(futs):
                try:
                    code, bd, yp = f.result()
                except Exception:
                    continue
                board_days[code] = bd
                if yp is not None:
                    yest[code] = yp
                if progress:
                    with _CACHE_LOCK:
                        _STATE["done"] += 1
    else:
        for it in miss:
            try:
                code, bd, yp = one(it)
            except Exception:
                continue
            board_days[code] = bd
            if yp is not None:
                yest[code] = yp
            if progress:
                with _CACHE_LOCK:
                    _STATE["done"] += 1
    return {"board_days": board_days, "yest": yest, "ts": time.time()}


def progress() -> Dict[str, Any]:
    with _CACHE_LOCK:
        st = dict(_STATE)
    running = bool(st["running"])
    waited = round(time.time() - st["started"], 1) if (running and st["started"]) else 0.0
    return {"running": running, "phase": st["phase"], "done": st["done"],
            "total": st["total"], "waited": waited, "err": st["err"],
            "date": st["date"]}


def compute_async(rows_fn: Callable[[], List[Dict[str, Any]]], limit: int = 200,
                  date: Optional[str] = None, force: bool = False) -> bool:
    """后台单飞重算。rows_fn 放到线程里调，接口不再被 22s 的全市场拉取阻塞。"""
    d = date or target_date()
    now = time.time()
    with _CACHE_LOCK:
        if _STATE["running"]:
            return False
        if not force and now - float(_STATE["last_start"] or 0) < _MIN_REFRESH_GAP:
            return False
        _STATE.update(running=True, phase="拉取全市场行情快照", started=now,
                      done=0, total=0, date=d, err=None, last_start=now)
    threading.Thread(target=_run_compute, args=(rows_fn, limit, d),
                     daemon=True, name="limitup-compute").start()
    return True


def _run_compute(rows_fn: Callable[[], List[Dict[str, Any]]], limit: int, date: str) -> None:
    err = None
    try:
        # 启动瞬间多个预热线程会抢同一份行情快照：MarketCache.ensure() 在别的
        # 线程 loading 时直接返回空列表。这里重试等待，别把「别人的 22s」判成失败。
        rows: List[Dict[str, Any]] = []
        for _ in range(12):
            try:
                rows = rows_fn() or []
            except Exception:
                rows = []
            if rows:
                break
            with _CACHE_LOCK:
                _STATE["phase"] = "等待行情快照就绪"
            time.sleep(3)
        if not rows:
            raise RuntimeError("行情快照为空（上游未就绪）")
        with _CACHE_LOCK:
            _STATE["phase"] = "识别涨停股"
        zt = mvs.detect_moves(rows, amount_min=0).get("buckets", {}).get("涨停", [])[:limit]
        with _CACHE_LOCK:
            _STATE["total"] = len(zt)
            _STATE["phase"] = "逐只取 K 线算连板"
        c = _compute_board_days(zt, date, progress=True)
        with _CACHE_LOCK:
            _LIMIT_CACHE[date] = c
        _save_disk()
        print(f"[limitup] {date} 连板算完：{len(c['board_days'])} 只，"
              f"耗时 {time.time() - _STATE['started']:.1f}s")
    except Exception as e:                      # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
        print(f"[limitup] 计算失败：{err}")
    finally:
        with _CACHE_LOCK:
            _STATE["running"] = False
            _STATE["err"] = err
            _STATE["phase"] = "失败" if err else "完成"
            if err:
                _STATE["last_start"] = 0.0      # 失败后允许下一次请求立刻重试


def ensure_cached(rows: List[Dict[str, Any]], limit: int = 200) -> Dict[str, Any]:
    """兼容旧调用：同步确保连板缓存就绪（接口已改走 compute_async，这里留给自检/脚本）。"""
    date = target_date()
    cached = get_cached(date)
    if cached and cached.get("board_days"):
        return cached
    zt = mvs.detect_moves(rows, amount_min=0).get("buckets", {}).get("涨停", [])[:limit]
    cached = _compute_board_days(zt, date)
    with _CACHE_LOCK:
        _LIMIT_CACHE[date] = cached
    _save_disk()
    return cached


def build_ladder(rows: List[Dict[str, Any]], limit: int = 200,
                 board_cache: Optional[Dict[str, Any]] = None,
                 background: bool = True) -> Dict[str, Any]:
    """今日涨停 + 连板梯队分组 + 连板率。情绪周期由调用方注入 phase。"""
    raw_date = _today_str()
    today = _dt.date.fromisoformat(raw_date)
    # 非交易日（周末/节假日）回退到最近交易日：行情快照本来就是上一交易日的
    # 收盘数据，硬标成今天会误导；回退后 date 用真实数据日，并标记 fallback。
    fallback = not _trading_day(today)
    date = _recent_trading_day(today).isoformat() if fallback else raw_date
    cache = board_cache if board_cache is not None else get_cached(date)
    if cache is None and not background:
        zt0 = mvs.detect_moves(rows, amount_min=0).get("buckets", {}).get("涨停", [])[:limit]
        cache = _compute_board_days(zt0, date)

    res = mvs.detect_moves(rows, amount_min=0)
    zt = res["buckets"].get("涨停", [])[:limit]
    board_days = (cache or {}).get("board_days", {})
    yest = (cache or {}).get("yest", {})

    ladder = {"首板": [], "2连板": [], "3连板": [], "4+连板": []}
    max_height = 0
    for it in zt:
        d = board_days.get(it["code"])
        if d is None:
            d = 0 if cache is not None else 1  # 缓存未就绪默认首板；无缓存首跑也算首板
        if d <= 0:
            d = 1
        max_height = max(max_height, d)
        key = ("首板" if d <= 1 else "2连板" if d == 2
               else "3连板" if d == 3 else "4+连板")
        e = dict(it)
        e["board_days"] = d
        e["yest_pct"] = yest.get(it["code"], None)
        ladder[key].append(e)

    n_lb = sum(len(v) for k, v in ladder.items() if k != "首板")
    rate = round(n_lb / len(zt), 3) if zt else None
    computing = cache is None and background
    return {"date": date, "trading_day": True, "涨停": zt, "ladder": ladder,
            "rate": rate, "max_height": max_height, "computing": computing,
            "phase": None, "fallback": fallback,
            "fallback_from": raw_date if fallback else None}


def save_ladder_response(data: Dict[str, Any]) -> None:
    """把一次完整的接口响应存盘（供下次重启秒开）。只存稳定的业务字段。

    节流：盘中 30s 轮询会反复触发，最多每 5 分钟写一次盘（收盘那次一定会写，
    因为 fresh 判定只有收盘后才成立）。
    """
    if not data or data.get("ok") is False:
        return
    global _LAST_SAVE
    now = time.time()
    if now - _LAST_SAVE < 300:
        return
    _LAST_SAVE = now
    keep = {k: v for k, v in data.items()
            if k not in ("progress", "stale", "computing", "cached_at", "cache_age_sec",
                         "from_cache")}
    _save_ladder(str(data.get("date") or target_date()), keep)


# ---------------------------------------------------------------- 预热

def warm_up(rows_fn: Optional[Callable[[], List[Dict[str, Any]]]] = None) -> Dict[str, Any]:
    """预热入口：收盘后/服务启动时把当日连板算好并落盘。

    rows_fn 为 None 时用 datasource 自己拉全市场（不依赖 app.MARKET，避免循环 import）。
    """
    date = target_date()
    cached = get_cached(date)
    if cached and not is_stale(cached, date):
        return {"ok": True, "skipped": True, "reason": "当日缓存已是最新", "date": date}
    if rows_fn is None:
        def rows_fn():                          # noqa: F811
            return ds.pool_rows("all") or []
    started = compute_async(rows_fn, 200, date, force=True)
    return {"ok": True, "started": started, "date": date}


def warm_up_if_due() -> bool:
    """收盘后（>=15:10）或非交易日时调用；当日已算过则跳过。给调度器每分钟问一次。"""
    now = _dt.datetime.now()
    if _trading_day(now.date()) and (now.hour, now.minute) < (15, 10):
        return False
    date = target_date()
    cached = get_cached(date)
    if cached and not is_stale(cached, date):
        return False
    return bool(warm_up().get("started"))


def selfcheck() -> int:
    """ponytail: 连板天数判定的最小自检。"""
    fails = 0

    def rec(name, ok, detail=""):
        nonlocal fails
        if not ok:
            fails += 1
            print(f"  ❌ {name} {detail}")
        else:
            print(f"  ✅ {name}")

    # _limit_pct 边界
    rec("科创板 20%", _limit_pct("sh688001") == 20.0)
    rec("创业板 20%", _limit_pct("sz300750") == 20.0)
    rec("北交所 30%", _limit_pct("bj830799") == 30.0)
    rec("主板 10%", _limit_pct("sh600519") == 10.0)
    rec("ST 识别", _is_st("ST 某某") is True)
    # 连板计数（纯函数）：由旧到新 [8,9,10.2,10.0] → 末二连板(今日+昨日)，前日 9% 破 = 2
    rec("连板计数 末二连板", _count_board_days([8.0, 9.0, 10.2, 10.0], 10.0) == 2,
        f"得 {_count_board_days([8.0,9.0,10.2,10.0],10.0)}")
    rec("连板计数 断板归零", _count_board_days([9.0, 10.5, -2.0, 10.2], 10.0) == 1,
        f"得 {_count_board_days([9.0,10.5,-2.0,10.2],10.0)}")
    # 交易日历：周末非交易日
    import datetime as _d
    rec("周末非交易日", _trading_day(_d.date(2026, 10, 3)) is False)  # 周六
    rec("工作日交易日", _trading_day(_d.date(2026, 9, 28)) is True)  # 周一
    # stale 判定：当日 14:00 算的 → 收盘后应重算；次日算的 → 新鲜
    d0 = "2026-12-11"
    ts_intraday = _dt.datetime(2026, 12, 11, 14, 0).timestamp()
    ts_after = _dt.datetime(2026, 12, 11, 15, 30).timestamp()
    ts_next = _dt.datetime(2026, 12, 12, 9, 0).timestamp()
    rec("盘中缓存收盘后算 stale", is_stale({"ts": ts_intraday}, d0) is True)
    rec("收盘后缓存算新", is_stale({"ts": ts_after}, d0) is False)
    rec("次日缓存算新", is_stale({"ts": ts_next}, d0) is False)
    rec("无缓存 stale", is_stale(None, d0) is True)
    return fails


if __name__ == "__main__":
    print("limitup selfcheck:")
    n = selfcheck()
    print("FAIL" if n else "OK")
