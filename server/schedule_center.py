"""交易日自动更新中心：统一设定每个模块在交易日的自动刷新时间并自动触发。

为什么要有它（而不是继续各模块各养一个 daemon 线程）：
  之前 12 个模块各自 `while True: sleep(60)` 判自己的时间点，时间散落在
  环境变量、config、常量里，管理员既看不到全貌、也改不动某一项；
  而且每个线程都各自判断交易日、各自记 meta，重启补跑语义还不一致。

  现在收敛成一张**唯一的时间表**：
    · 每个模块一条 Job（id / 名称 / 默认时间 / 重试窗口 / 动作 / 说明）；
    · 一个线程每 20 秒醒一次，按表判断「今天是不是交易日、到点没、今天成功没」；
    · 到点就丢进线程池执行，成功记 last_ok（当天不再触发），失败在窗口内
      按 retry 间隔自动重试，错过窗口标 missed，次日自然重新开始；
    · 时间与开关可在后台「自动更新」面板逐项修改（存 meta：sched.<id>.at / .on），
      改完立即生效，无需重启。

三个关键决定（沿用 scheduler.py 的取舍）：
  1. 状态存 meta 表而不是内存 —— 服务重启后仍知道「今天哪些跑过」，漏跑能补。
  2. 用「时间点 + 日期字符串」判断，不用时间差 —— 休眠/时钟漂移不漏不重。
  3. 旧模块自带的 daemon 调度在中心启动后自动让位（各 start_daily* 开头
     检查 schedule_center.managed()），避免同一任务两处同时触发。
"""
from __future__ import annotations

import datetime as _dt
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional, Tuple

TICK_SECONDS = 20          # 巡检间隔：20 秒足够覆盖分钟级精度，又不会空转太多
MAX_WORKERS = 2            # 并发上限：长任务（落库/体检）与短任务互不堵死，又不抢满 CPU
_PREFIX = "sched."

_lock = threading.Lock()
_thread: Optional[threading.Thread] = None
_stop = threading.Event()
_pool: Optional[ThreadPoolExecutor] = None
_running: Dict[str, float] = {}      # job id -> 开始时间戳
_last_day: str = ""                  # 上次判定交易日的日期（用于日志去重）


# ============================================================ 动作实现
# 每个动作返回 {"ok": bool, "msg": str, "skip"?: bool, "pending"?: bool}
#   ok=True            成功（或幂等跳过）→ 记 last_ok，当天不再触发
#   ok=False,pending   上游未发布/数据未就绪 → 窗口内继续重试，页面显示「待发布」
#   ok=False           失败 → 窗口内按 retry 间隔重试

def _act_global_am() -> Dict[str, Any]:
    return _do_global("am")


def _act_global_pm() -> Dict[str, Any]:
    return _do_global("pm")


def _do_global(slot: str) -> Dict[str, Any]:
    """全球领先信号：抓海外源 → 按板块聚合 →（可选）AI 提炼中文要点。"""
    import global_signal as gs
    import store as st
    today = _dt.date.today().isoformat()
    key = gs._K_OK_AM if slot == "am" else gs._K_OK_PM
    if st.meta_get(key, "") == today:
        return {"ok": True, "skip": True, "msg": "今日该时段已抓取，跳过"}
    st.meta_set(gs._K_TRY, f"{today}:{slot}")
    p = gs.run_daily(do_ai=gs._ai_on())
    st.meta_set(key, today)
    meta = p.get("meta") or {}
    return {"ok": True,
            "msg": f"板块 {len(p.get('sectors') or [])} · 故事 {meta.get('stories', 0)} · "
                   f"耗时 {meta.get('elapsed_s', 0)}s"}


def _act_bars() -> Dict[str, Any]:
    """全市场日线落库（复用 scheduler.run_now：锁、状态、预热都走同一套）。"""
    import config
    import scheduler as sch
    import store as st
    today = _dt.date.today().isoformat()
    if _bars_done_after_close(sch, st, today):
        return {"ok": True, "skip": True, "msg": "今日收盘落库已成功，跳过"}
    scope = str(config.get("TICK_SYNC_BARS_SCOPE") or "all")
    count = int(config.get("TICK_SYNC_BARS_COUNT") or 250)
    r = sch.run_now(scope, count)
    if r.get("ok"):
        return {"ok": True,
                "msg": f"成功 {r.get('synced')}/{r.get('total')} 只 · "
                       f"{r.get('bars')} 条 · 耗时 {r.get('elapsed')}s"}
    return {"ok": False, "msg": r.get("error") or r.get("note") or "落库失败"}


def _bars_done_after_close(sch, st, today: str) -> bool:
    """今日是否已做过「收盘后」的落库。

    盘中手动补一次（10:00）也会让 scheduler 记 last_ok=今天，但那时日线
    是盘中快照；不区分的话 15:35 的定时落库会被误判成「已完成」而跳过。
    判据：结果时间戳（K_LAST_RESULT 以 'YYYY-MM-DD HH:MM:SS' 开头）在 15:05 之后。
    """
    if st.meta_get(sch.K_LAST_OK, "") != today:
        return False
    res = st.meta_get(sch.K_LAST_RESULT, "") or ""
    try:
        t = _dt.datetime.strptime(res[:19], "%Y-%m-%d %H:%M:%S")
        if t.date().isoformat() == today and (t.hour, t.minute) < (15, 5):
            return False
    except Exception:
        pass
    return True


def _act_etf_flow() -> Dict[str, Any]:
    """ETF 资金流每日采集（收盘后快照 + 份额序列）。"""
    import etf_flow as ef
    if not is_trading_day():
        return {"ok": True, "skip": True, "msg": "非交易日不采集（避免复制上一交易日金额）"}
    st0 = ef.collect_status()
    if st0.get("today_done"):
        return {"ok": True, "skip": True, "msg": "今日已采集，跳过"}
    rec = ef.collect()
    if rec:
        return {"ok": True,
                "msg": f"采集 {rec.get('date')} · {len(rec.get('rows') or [])} 只 · "
                       f"份额 {rec.get('shares_n', 0)} 只"}
    st1 = ef.collect_status()
    if st1.get("today_done"):
        return {"ok": True, "msg": "今日已采集"}
    return {"ok": False,
            "msg": "未采到（上游为空或尚未到采集时点 15:15），稍后自动重试"}


def _act_limitup() -> Dict[str, Any]:
    """连板梯队预热（后台计算并落盘，供页面秒开）。"""
    import limitup as lp
    date = lp.target_date()
    cached = lp.get_cached(date)
    if cached and not lp.is_stale(cached, date):
        return {"ok": True, "skip": True, "msg": f"{date} 连板缓存已是最新"}
    r = lp.warm_up()
    if r.get("started"):
        return {"ok": True, "msg": f"已触发后台计算（{date}）"}
    if r.get("skipped"):
        return {"ok": True, "skip": True, "msg": r.get("reason") or "已是最新"}
    # 已在计算中（单飞返回 False）——当作已触发，下一轮不会再进来
    return {"ok": True, "skip": True, "msg": "连板计算已在进行中"}


def _act_sector_verify() -> Dict[str, Any]:
    """板块舆情收盘对账：用收盘实际涨跌回验当日舆情方向准确率。"""
    import sector_verify as sv
    r = sv.run_verify(hours=24, why="自动更新中心")
    if not r.get("ok"):
        return {"ok": False, "msg": r.get("reason") or "对账失败"}
    sm = r.get("summary") or {}
    acc = sm.get("acc")
    acc_txt = f"{acc * 100:.0f}%" if acc is not None else "—"
    if sm.get("counted"):
        return {"ok": True,
                "msg": f"方向板块 {sm.get('n_dir', 0)} · 命中 {sm.get('hits', 0)} · "
                       f"准确率 {acc_txt}"}
    return {"ok": True, "skip": True,
            "msg": f"试跑未计入（非交易日/未收盘）：方向板块 {sm.get('n_dir', 0)}"}


def _act_review() -> Dict[str, Any]:
    """每日复盘固化：数据 + 温度/仓位派生字段 +（可选）AI 解读。"""
    import review
    if not is_trading_day():
        return {"ok": True, "skip": True, "msg": "非交易日不固化（复盘按交易日存档）"}
    rec = review.capture()
    if rec:
        dd = rec.get("data") or {}
        return {"ok": True,
                "msg": f"已固化 {rec.get('date')} · 板块 {len(dd.get('sectors') or [])} · "
                       f"AI {'有' if rec.get('ai') else '无'}"}
    return {"ok": False,
            "msg": "未固化（等待当日日线落库 / 涨跌分布就绪），稍后自动重试"}


def _act_national() -> Dict[str, Any]:
    """国家队 ETF 申赎追踪：份额（沪/深）+ 净值刷新。"""
    import national_team as nt
    rec = nt.refresh()
    if rec:
        return {"ok": True,
                "msg": f"份额至 {rec.get('last_date')} · 沪深齐备至 {rec.get('covered_date')} · "
                       f"+{rec.get('shares_added', 0)} 格 · 净值 {rec.get('nav_n', 0)} 只"}
    stt = nt.status()
    have = stt.get("covered_date") or ""
    exp = stt.get("expected_date") or ""
    if have and exp and have >= exp:
        return {"ok": True, "skip": True, "msg": f"已齐备至 {have}（应有 {exp}），无需刷新"}
    return {"ok": False, "pending": True,
            "msg": f"沪深齐备至 {have or '—'}，应有 {exp or '—'}"
                   f"（上游 T+1 尚未发布或不在窗口内），稍后自动重试"}


def _act_strategy_eval() -> Dict[str, Any]:
    """策略体检缓存预热（数据判脏：只有日线更新过才真算）。"""
    import store as st
    import strategy_eval as se
    today = _dt.date.today().isoformat()
    if st.meta_get(se.K_PW_OK, "") == today:
        return {"ok": True, "skip": True, "msg": "今日已预热过，跳过"}
    due = se.prewarm_due()
    if not due.get("due"):
        return {"ok": True, "skip": True, "msg": f"无需重算：{due.get('reason', '')}"}
    r = se.prewarm(why=f"自动更新中心（{due.get('reason', '')}）")
    if r.get("ok"):
        return {"ok": True, "msg": f"已启动预热（{due.get('reason', '')}）"}
    note = str(r.get("note") or "")
    if "已有预热在跑" in note or "已预热过" in note:
        return {"ok": True, "skip": True, "msg": note}
    return {"ok": False, "msg": note or "预热未能启动"}


def _act_bullbear() -> Dict[str, Any]:
    """牛熊温度日序列落库（上游画像收盘后重算，滞后时窗口内重试）。"""
    import bullbear as bb
    r = bb.run_once()
    res = str(r.get("result") or "")
    msg = str(r.get("message") or "")
    if r.get("ok"):
        return {"ok": True, "msg": f"{res}: {msg}"}
    if res == "pending":
        return {"ok": False, "pending": True, "msg": msg}
    if res == "noop" and "未到" in msg:
        # 还没到模块自己的检查时点（如 16:45）：不是成功也不是失败，等窗口内重试
        return {"ok": False, "pending": True, "msg": msg}
    return {"ok": False, "msg": f"{res}: {msg}"}


def _act_sector_audit() -> Dict[str, Any]:
    """板块舆情规则巡检（只报告不改词表）+ 顺手跑 AI 优化提议。"""
    import sector_audit as sa
    r = sa.run_audit(hours=24, why="自动更新中心")
    if not r.get("ok"):
        return {"ok": False, "msg": r.get("reason") or "巡检失败"}
    sm = r.get("summary") or {}
    # AI 优化提议：只落待审文件，失败不影响巡检本身
    try:
        import sentiment_optimizer as so
        so.run_daily(hours=24)
    except Exception as e:                       # noqa: BLE001
        print(f"[schedule] 舆情 AI 优化提议失败（不影响巡检）：{type(e).__name__}: {e}")
    return {"ok": True,
            "msg": f"巡检 {sm.get('items', 0)} 条 / {sm.get('sectors', 0)} 板块 · "
                   f"{sm.get('findings', 0)} 个疑点（高危 {sm.get('high', 0)}）"}


# ============================================================ 时间表（单一来源）
# at       默认执行时间（HH:MM，北京时间）
# min_at   允许的最早时间：模块内部有「收盘后 / 数据就绪」校验，设更早只会空转
# window   到点后多少分钟内仍算「可执行/可重试」；超过则今日记「已错过」
# retry    失败/待发布后的重试间隔（分钟）
JOBS: List[Dict[str, Any]] = [
    {
        "id": "national_morning", "name": "国家队 ETF · 早间补数", "group": "盘前",
        "at": "09:10", "min_at": "09:05", "window": 30, "retry": 10,
        "desc": "深交所份额 T+1 上午发布：补前一日沪深齐备缺口。",
        "action": _act_national,
    },
    {
        "id": "global_am", "name": "全球领先信号 · 早盘", "group": "盘前",
        "at": "09:15", "min_at": "09:00", "window": 60, "retry": 10,
        "desc": "抓海外隔夜消息 → 板块聚合 → AI 中文要点，赶在 09:30 开盘前备好。",
        "action": _act_global_am,
    },
    {
        "id": "global_pm", "name": "全球领先信号 · 午间", "group": "午间",
        "at": "12:45", "min_at": "12:30", "window": 60, "retry": 10,
        "desc": "覆盖上午才出的海外消息（美联储讲话 / OPEC / 盘前财报），13:00 开盘前完成。",
        "action": _act_global_pm,
    },
    {
        "id": "etf_flow", "name": "ETF 资金流采集", "group": "收盘后",
        "at": "15:20", "min_at": "15:15", "window": 120, "retry": 15,
        "desc": "收盘后采 ETF 份额与资金快照，一天一次；盘中东财限流不采。",
        "action": _act_etf_flow,
    },
    {
        "id": "bars", "name": "全市场日线落库", "group": "收盘后",
        "at": "15:35", "min_at": "15:05", "window": 300, "retry": 20,
        "desc": "全市场日线写入本地库（约 3800 只），是宽度/复盘/体检的共同数据底座。",
        "action": _act_bars,
    },
    {
        "id": "limitup", "name": "连板梯队预热", "group": "收盘后",
        "at": "15:35", "min_at": "15:10", "window": 180, "retry": 10,
        "desc": "收盘后后台算好当日连板梯队并落盘，页面秒开。",
        "action": _act_limitup,
    },
    {
        "id": "sector_verify", "name": "板块舆情对账", "group": "收盘后",
        "at": "15:40", "min_at": "15:00", "window": 90, "retry": 15,
        "desc": "用收盘板块涨跌回验当日 24h 舆情方向准确率，产出错因与建议。",
        "action": _act_sector_verify,
    },
    {
        "id": "review", "name": "每日复盘固化", "group": "收盘后",
        "at": "15:50", "min_at": "15:10", "window": 240, "retry": 10,
        "desc": "生成当日复盘存档（梯队 / 板块 / 龙虎榜 / 温度与仓位），等日线落库就绪后固化。",
        "action": _act_review,
    },
    {
        "id": "national_close", "name": "国家队 ETF · 收盘刷新", "group": "收盘后",
        "at": "16:05", "min_at": "16:00", "window": 55, "retry": 15,
        "desc": "收盘后拉沪市份额与全部 ETF 净值；深市通常要等次日早间补数。",
        "action": _act_national,
    },
    {
        "id": "strategy_eval", "name": "策略体检预热", "group": "盘后",
        "at": "16:35", "min_at": "16:00", "window": 300, "retry": 20,
        "desc": "全市场 120 天策略体检缓存（数据判脏，无更新则跳过；单次约 4 分钟）。",
        "action": _act_strategy_eval,
    },
    {
        "id": "bullbear", "name": "牛熊温度落库", "group": "盘后",
        "at": "16:50", "min_at": "16:45", "window": 300, "retry": 10,
        "desc": "落当日牛熊温度与六维雷达到日序列；上游画像滞后时每 10 分钟重试。",
        "action": _act_bullbear,
    },
    {
        "id": "sector_audit", "name": "板块舆情巡检", "group": "盘后",
        "at": "21:00", "min_at": "15:30", "window": 170, "retry": 20,
        "desc": "近 24h 快讯按板块巡检词表疑点（只报告不改词表）+ AI 优化提议。",
        "action": _act_sector_audit,
    },
]

_BY_ID: Dict[str, Dict[str, Any]] = {j["id"]: j for j in JOBS}

#: 盘中实时类刷新（不由时间表触发，按缓存 TTL 自动滚动），给页面展示用
INTRADAY_NOTE = ("盘中 09:30–11:30 / 13:00–15:00：行情快照按 TTL 自动刷新"
                 "（个股快照 3 秒、全市场股票池 3 分钟）、快讯 30 秒滚动；"
                 "这类是「读取即刷新」，不需要定时任务。")


# ============================================================ 基础读写

def _now() -> _dt.datetime:
    return _dt.datetime.now()


def _today(now: Optional[_dt.datetime] = None) -> str:
    return (now or _now()).date().isoformat()


def _ts() -> str:
    return _now().strftime("%Y-%m-%d %H:%M:%S")


def _hm(text: str) -> Optional[Tuple[int, int]]:
    try:
        hh, mm = str(text).strip().split(":")
        hh, mm = int(hh), int(mm)
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return hh, mm
    except Exception:
        pass
    return None


def _at_of(job: Dict[str, Any], meta: Dict[str, str]) -> Tuple[int, int]:
    """生效时间：meta 覆盖 > 默认。脏值回落默认。"""
    raw = meta.get(_PREFIX + job["id"] + ".at", "")
    return _hm(raw) or _hm(job["at"]) or (15, 30)


def _enabled_of(job: Dict[str, Any], meta: Dict[str, str]) -> bool:
    raw = meta.get(_PREFIX + job["id"] + ".on", "")
    if raw == "0":
        return False
    if raw == "1":
        return True
    return True                     # 默认全开：自动更新是部署后的默认行为


def is_trading_day(now: Optional[_dt.datetime] = None) -> bool:
    """今天是不是交易日（本地节假日表优先，零网络请求）。

    · 周末 → False（调休补班日交易所也不开市）
    · 法定休市日 → False（holidays 表覆盖 2026/2027）
    · 表覆盖年份内的工作日 → True
    · 表外年份 → 回落到指数数据判定（scheduler.is_trading_day），按日缓存
    """
    t = now or _now()
    d = t.date()
    if d.weekday() >= 5:
        return False
    ymd = d.isoformat()
    try:
        import holidays as hol
        if hol.is_market_holiday(ymd):
            return False
        if ymd[:4] in ("2026", "2027"):
            return True
    except Exception:
        pass
    try:
        import store as st
        cached = st.meta_get(f"sched.day.{ymd}", "")
        if cached in ("1", "0"):
            return cached == "1"
        import scheduler as sch
        r = sch.is_trading_day(t)
        if r is None:
            return True             # 判不出来按交易日处理（项目惯例：宁可白跑）
        st.meta_set(f"sched.day.{ymd}", "1" if r else "0")
        return bool(r)
    except Exception:
        return True


# ============================================================ 判定

def _decide(job: Dict[str, Any], now: _dt.datetime, meta: Dict[str, str],
            trading: bool) -> str:
    """纯函数：给定任务/当前时间/meta/是否交易日，返回该做什么。

    返回值：off / nontrading / done / wait / missed / retry_wait / run
    单独拆出来是为了 selfcheck 能不碰网络、不真跑任务地验证全部分支。
    """
    jid = job["id"]
    if not _enabled_of(job, meta):
        return "off"
    if not trading:
        return "nontrading"
    today = now.date().isoformat()
    if meta.get(f"{_PREFIX}{jid}.last_ok", "") == today:
        return "done"
    hh, mm = _at_of(job, meta)
    t_at = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if now < t_at:
        return "wait"
    if now > t_at + _dt.timedelta(minutes=int(job.get("window") or 60)):
        return "missed"
    lt = meta.get(f"{_PREFIX}{jid}.last_try", "")
    if lt:
        try:
            t_lt = _dt.datetime.strptime(lt, "%Y-%m-%d %H:%M:%S")
            if t_lt.date().isoformat() == today:
                if (now - t_lt).total_seconds() < int(job.get("retry") or 10) * 60:
                    return "retry_wait"
        except Exception:
            pass
    return "run"


def _is_running(jid: str) -> bool:
    with _lock:
        return jid in _running


def _pool_get() -> ThreadPoolExecutor:
    global _pool
    with _lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=MAX_WORKERS,
                                       thread_name_prefix="sched-job")
        return _pool


def _submit(job: Dict[str, Any], manual: bool = False) -> None:
    jid = job["id"]
    with _lock:
        if jid in _running:
            return
        _running[jid] = time.time()
    _pool_get().submit(_run_job, job, manual)


def _run_job(job: Dict[str, Any], manual: bool = False) -> None:
    import store as st
    jid = job["id"]
    tag = "手动" if manual else "自动"
    t0 = time.time()
    try:
        st.meta_set(f"{_PREFIX}{jid}.last_try", _ts())
        st.meta_set(f"{_PREFIX}{jid}.last_status", "running")
        st.meta_set(f"{_PREFIX}{jid}.last_result", f"{_ts()} 运行中…（{tag}）")
        try:
            res = job["action"]() or {}
        except Exception as e:                    # noqa: BLE001
            res = {"ok": False, "msg": f"{type(e).__name__}: {e}"}
        ok = bool(res.get("ok"))
        msg = str(res.get("msg") or "")
        today = _dt.date.today().isoformat()
        elapsed = round(time.time() - t0, 1)
        if ok and not manual:
            st.meta_set(f"{_PREFIX}{jid}.last_ok", today)
            status = "skip" if res.get("skip") else "ok"
        elif ok:
            # 手动执行成功不记「今日已完成」：盘中手动补一次不该把收盘后的
            # 定时任务压掉（如 10:00 手动落库/预热，15:35 仍需按表执行）。
            # 定时到点会再跑一遍，各模块动作本身按日幂等，重复调用很快跳过。
            status = "manual"
        elif res.get("pending"):
            status = "pending"
        else:
            status = "fail"
        st.meta_set(f"{_PREFIX}{jid}.last_status", status)
        st.meta_set(f"{_PREFIX}{jid}.last_result",
                    f"{_ts()} {tag} · {msg}" + (f" · {elapsed}s" if elapsed >= 1 else ""))
        print(f"[schedule] {jid} {'✅' if ok else '⚠'} {msg}（{tag}，{elapsed}s）")
    finally:
        with _lock:
            _running.pop(jid, None)


# ============================================================ 巡检循环

def _tick(now: Optional[_dt.datetime] = None) -> None:
    import store as st
    global _last_day
    now = now or _now()
    today = now.date().isoformat()
    trading = is_trading_day(now)
    if _last_day != today:
        _last_day = today
        print(f"[schedule] 新的一天 {today}："
              f"{'交易日，按时间表自动更新' if trading else '非交易日，全部跳过'}")
    if not trading:
        return
    meta = st.meta_all(_PREFIX)
    for job in JOBS:
        jid = job["id"]
        if _is_running(jid):
            continue
        action = _decide(job, now, meta, trading)
        if action == "run":
            _submit(job)
        elif action == "missed":
            if meta.get(f"{_PREFIX}{jid}.missed", "") != today:
                st.meta_set(f"{_PREFIX}{jid}.missed", today)
                st.meta_set(f"{_PREFIX}{jid}.last_status", "missed")
                st.meta_set(f"{_PREFIX}{jid}.last_result",
                            f"{_ts()} 已错过执行窗口（{job['at']} 起 {job.get('window')} 分钟内未完成），次日重新开始")
                print(f"[schedule] {jid} 已错过今日窗口，跳过")


def _loop() -> None:
    # 启动后先等 15 秒：让行情池/数据库/配置先就绪
    if _stop.wait(15):
        return
    while not _stop.is_set():
        try:
            _tick()
        except Exception as e:                    # noqa: BLE001
            print(f"[schedule] tick 异常（忽略，下一轮重试）：{type(e).__name__}: {e}")
        if _stop.wait(TICK_SECONDS):
            break


def start() -> bool:
    """幂等启动自动更新中心。"""
    global _thread
    with _lock:
        if _thread is not None and _thread.is_alive():
            return False
        _stop.clear()
        _thread = threading.Thread(target=_loop, daemon=True, name="schedule-center")
        _thread.start()
    print(f"[schedule] 交易日自动更新中心已启动：{len(JOBS)} 个模块，"
          f"交易日 {JOBS[0]['at']} ~ {JOBS[-1]['at']} 自动触发（后台可逐项改时间/开关）")
    return True


def stop() -> None:
    _stop.set()


def managed() -> bool:
    """中心是否在运行（旧模块的 daemon 调度据此让位，避免重复触发）。"""
    return _thread is not None and _thread.is_alive()


# ============================================================ 对外状态 / 配置

def _next_text(job: Dict[str, Any], now: _dt.datetime, meta: Dict[str, str]) -> str:
    """估算下一次触发时间（跳过周末与法定休市日）。"""
    if not _enabled_of(job, meta):
        return "已停用"
    hh, mm = _at_of(job, meta)
    tgt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if tgt <= now:
        tgt += _dt.timedelta(days=1)
    for _ in range(30):
        try:
            import holidays as hol
            hol_ok = not hol.is_market_holiday(tgt.date().isoformat())
        except Exception:
            hol_ok = True
        if tgt.weekday() < 5 and hol_ok:
            break
        tgt += _dt.timedelta(days=1)
    return tgt.strftime("%m-%d %H:%M")


def _phase(job: Dict[str, Any], now: _dt.datetime, meta: Dict[str, str],
           trading: bool) -> Tuple[str, str]:
    jid = job["id"]
    today = now.date().isoformat()
    at = _at_of(job, meta)
    at_txt = f"{at[0]:02d}:{at[1]:02d}"
    if not _enabled_of(job, meta):
        return "off", "已停用"
    if not trading:
        return "nontrading", "非交易日"
    if _is_running(jid):
        return "running", "运行中"
    if meta.get(f"{_PREFIX}{jid}.last_ok", "") == today:
        stt = meta.get(f"{_PREFIX}{jid}.last_status", "")
        if stt == "skip":
            return "skip", "今日已跳过（无需更新）"
        return "done", "今日已完成"
    t_at = now.replace(hour=at[0], minute=at[1], second=0, microsecond=0)
    if now < t_at:
        return "wait", f"等待 {at_txt}"
    if now > t_at + _dt.timedelta(minutes=int(job.get("window") or 60)):
        return "missed", "今日已错过窗口"
    stt = meta.get(f"{_PREFIX}{jid}.last_status", "")
    if stt == "pending":
        lt = meta.get(f"{_PREFIX}{jid}.last_try", "")
        nxt = ""
        try:
            t_lt = _dt.datetime.strptime(lt, "%Y-%m-%d %H:%M:%S")
            nxt = (t_lt + _dt.timedelta(minutes=int(job.get("retry") or 10))).strftime("%H:%M")
        except Exception:
            pass
        return "pending", "待上游发布" + (f" · {nxt} 重试" if nxt else "")
    if stt == "fail":
        lt = meta.get(f"{_PREFIX}{jid}.last_try", "")
        nxt = ""
        try:
            t_lt = _dt.datetime.strptime(lt, "%Y-%m-%d %H:%M:%S")
            nxt = (t_lt + _dt.timedelta(minutes=int(job.get("retry") or 10))).strftime("%H:%M")
        except Exception:
            pass
        return "fail", "失败" + (f" · {nxt} 重试" if nxt else "")
    if stt == "running":
        return "running", "运行中"
    if stt == "manual":
        return "due", "已手动执行 · 到点仍会按表执行"
    return "due", "到点，即将触发"


def state() -> Dict[str, Any]:
    """给后台面板看的全量状态（只读，不触发任何任务）。"""
    import store as st
    now = _now()
    today = now.date().isoformat()
    try:
        meta = st.meta_all(_PREFIX)
    except Exception:
        meta = {}
    trading = is_trading_day(now)
    items: List[Dict[str, Any]] = []
    for job in JOBS:
        jid = job["id"]
        at = _at_of(job, meta)
        at_txt = f"{at[0]:02d}:{at[1]:02d}"
        phase, phase_text = _phase(job, now, meta, trading)
        items.append({
            "id": jid,
            "name": job["name"],
            "group": job.get("group", ""),
            "desc": job.get("desc", ""),
            "at": at_txt,
            "default_at": job["at"],
            "custom": at_txt != job["at"],
            "min_at": job.get("min_at", "00:00"),
            "window": int(job.get("window") or 60),
            "retry": int(job.get("retry") or 10),
            "enabled": _enabled_of(job, meta),
            "running": _is_running(jid),
            "phase": phase,
            "phase_text": phase_text,
            "done_today": meta.get(f"{_PREFIX}{jid}.last_ok", "") == today,
            "last_ok": meta.get(f"{_PREFIX}{jid}.last_ok", ""),
            "last_try": meta.get(f"{_PREFIX}{jid}.last_try", ""),
            "last_status": meta.get(f"{_PREFIX}{jid}.last_status", ""),
            "last_result": meta.get(f"{_PREFIX}{jid}.last_result", ""),
            "next": _next_text(job, now, meta),
        })
    items.sort(key=lambda x: x["at"])
    done = sum(1 for x in items if x["done_today"])
    return {
        "now": now.strftime("%Y-%m-%d %H:%M:%S"),
        "timezone": "Asia/Shanghai",
        "today": today,
        "trading_day": trading,
        "managed": managed(),
        "jobs": items,
        "summary": {"total": len(items),
                    "enabled": sum(1 for x in items if x["enabled"]),
                    "done_today": done},
        "intraday_note": INTRADAY_NOTE,
    }


def configure(jid: str, at: Optional[str] = None,
              enabled: Optional[bool] = None) -> Dict[str, Any]:
    """修改某个模块的执行时间 / 开关（存 meta，立即生效）。"""
    import store as st
    job = _BY_ID.get(jid)
    if not job:
        raise KeyError(f"未知任务 {jid}")
    if at is not None:
        at = str(at).strip()
        if len(at) == 4 and at[1] == ":":
            at = "0" + at              # "9:05" → "09:05"
        hm = _hm(at)
        if not hm:
            raise ValueError("时间格式应为 HH:MM（24 小时制）")
        lo = _hm(job.get("min_at") or "00:00")
        if lo and hm < lo:
            raise ValueError(f"「{job['name']}」不得早于 {job['min_at']}："
                             f"模块内部有收盘/数据就绪校验，设更早只会空转")
        at_txt = f"{hm[0]:02d}:{hm[1]:02d}"
        if at_txt == job["at"]:
            st.meta_del(_PREFIX + jid + ".at")     # 与默认一致就不留覆盖
        else:
            st.meta_set(_PREFIX + jid + ".at", at_txt)
    if enabled is not None:
        if bool(enabled):
            st.meta_del(_PREFIX + jid + ".on")
        else:
            st.meta_set(_PREFIX + jid + ".on", "0")
    return state()


def reset(jid: str) -> Dict[str, Any]:
    """还原某模块的时间与开关到默认。"""
    import store as st
    if jid not in _BY_ID:
        raise KeyError(f"未知任务 {jid}")
    st.meta_del(_PREFIX + jid + ".at")
    st.meta_del(_PREFIX + jid + ".on")
    return state()


def trigger(jid: str) -> Dict[str, Any]:
    """立即执行某个模块（不等定时；成功会记 last_ok，当天不再自动触发）。"""
    job = _BY_ID.get(jid)
    if not job:
        raise KeyError(f"未知任务 {jid}")
    if _is_running(jid):
        return {"ok": False, "running": True, "note": "该任务正在运行中，请稍候"}
    _submit(job, manual=True)
    return {"ok": True, "running": True, "note": f"已在后台开始：{job['name']}"}


# ============================================================ 自检

def selfcheck() -> int:
    """纯逻辑自检：判定分支 / 配置校验 / 时间表完整性（不碰网络、不跑任务）。"""
    import store as st
    fails: List[str] = []

    def ok(cond: bool, good: str, bad: str) -> None:
        if cond:
            print(f"  ✅ {good}")
        else:
            print(f"  ❌ {bad}")
            fails.append(bad)

    print("[1] 时间表完整性")
    ids = [j["id"] for j in JOBS]
    ok(len(ids) == len(set(ids)), f"{len(ids)} 个任务 id 唯一", "任务 id 有重复")
    bad_jobs = [j["id"] for j in JOBS if not _hm(j.get("at") or "")
                or not callable(j.get("action")) or not j.get("name")]
    ok(not bad_jobs, "每个任务都有名称/合法时间/可执行动作",
       f"配置不完整的任务：{bad_jobs}")
    bad_min = [j["id"] for j in JOBS if _hm(j.get("min_at") or "00:00")
               and _hm(j["at"]) < _hm(j["min_at"])]
    ok(not bad_min, "默认时间均不早于模块允许的最早时间",
       f"默认时间早于 min_at：{bad_min}")

    print("\n[2] 判定分支（注入 now / meta，不真跑）")
    job = _BY_ID["review"]
    T = "2026-12-25"                     # 周五，交易日
    D = _dt.datetime
    meta: Dict[str, str] = {}
    ok(_decide(job, D(2026, 12, 25, 15, 0), meta, True) == "wait", "未到点 → wait", "未到点应 wait")
    ok(_decide(job, D(2026, 12, 25, 15, 55), meta, True) == "run", "到点 → run", "到点应 run")
    ok(_decide(job, D(2026, 12, 25, 15, 55), meta, False) == "nontrading",
       "非交易日 → nontrading", "非交易日应 nontrading")
    ok(_decide(job, D(2026, 12, 25, 20, 30), meta, True) == "missed",
       "超出重试窗口 → missed", "超出窗口应 missed")
    meta2 = {f"{_PREFIX}review.last_ok": T}
    ok(_decide(job, D(2026, 12, 25, 16, 0), meta2, True) == "done",
       "今日已成功 → done", "今日已成功应 done")
    meta3 = {f"{_PREFIX}review.last_try": "2026-12-25 15:52:00",
             f"{_PREFIX}review.last_status": "fail"}
    ok(_decide(job, D(2026, 12, 25, 15, 56), meta3, True) == "retry_wait",
       "重试间隔内 → retry_wait", "重试间隔内应 retry_wait")
    ok(_decide(job, D(2026, 12, 25, 16, 3), meta3, True) == "run",
       "超过重试间隔 → run", "超过重试间隔应 run")
    meta4 = {f"{_PREFIX}review.on": "0"}
    ok(_decide(job, D(2026, 12, 25, 16, 0), meta4, True) == "off",
       "关闭开关 → off", "关闭后应 off")
    meta5 = {f"{_PREFIX}review.at": "16:10"}
    ok(_at_of(job, meta5) == (16, 10), "meta 覆盖时间生效 16:10", "覆盖时间未生效")
    ok(_at_of(job, {f"{_PREFIX}review.at": "99:99"}) == _hm(job["at"]),
       "脏时间回落默认", "脏时间未回落")
    meta6 = {f"{_PREFIX}review.last_ok": "2026-12-24"}
    ok(_decide(job, D(2026, 12, 25, 16, 0), meta6, True) == "run",
       "昨天成功不算今天 → run", "隔天应重新 run")

    print("\n[3] 交易日判定（本地节假日表，零网络）")
    ok(is_trading_day(D(2026, 12, 26, 10, 0)) is False, "周六 → 非交易日", "周六应非交易日")
    ok(is_trading_day(D(2026, 10, 1, 10, 0)) is False, "国庆 10-01 → 非交易日",
       "法定假日应非交易日")
    ok(is_trading_day(D(2026, 12, 25, 10, 0)) is True, "周五 12-25 → 交易日",
       "工作日应交易日")

    print("\n[4] 配置校验（先快照生产配置，跑完原样还原，绝不留痕）")
    saved = {k: st.meta_get(_PREFIX + "review." + k)
             for k in ("at", "on")}

    def _restore() -> None:
        for fld, v in saved.items():
            key = _PREFIX + "review." + fld
            if v is None:
                st.meta_del(key)
            else:
                st.meta_set(key, v)

    try:
        st.meta_del(_PREFIX + "review.at")
        st.meta_del(_PREFIX + "review.on")
        try:
            configure("review", at="14:00")
            ok(False, "", "早于 min_at 应被拒绝")
        except ValueError:
            ok(True, "早于模块允许时间被拒", "")
        try:
            configure("nope", at="15:00")
            ok(False, "", "未知任务应抛 KeyError")
        except KeyError:
            ok(True, "未知任务被拒", "")
        r = configure("review", at="16:05", enabled=False)
        it = next(x for x in r["jobs"] if x["id"] == "review")
        ok(it["at"] == "16:05" and not it["enabled"], "改时间+停用生效",
           f"配置未生效：{it['at']} enabled={it['enabled']}")
        r = reset("review")
        it = next(x for x in r["jobs"] if x["id"] == "review")
        ok(it["at"] == _BY_ID["review"]["at"] and it["enabled"], "还原默认生效",
           f"还原失败：{it['at']} enabled={it['enabled']}")
    finally:
        _restore()
    leftover = [k for k in (_PREFIX + "review.at", _PREFIX + "review.on")
                if st.meta_get(k) != saved.get(k.rsplit(".", 1)[1])]
    ok(not leftover, "生产配置已原样还原", f"配置未还原：{leftover}")

    print("\n[5] state() 可读")
    s = state()
    ok(len(s.get("jobs") or []) == len(JOBS) and "summary" in s,
       f"state() 返回 {len(s.get('jobs') or [])} 个任务", "state() 结构不完整")

    print("\n" + "=" * 50)
    if fails:
        print(f"❌ {len(fails)} 项未通过")
        return 1
    print("✅ 全部通过")
    return 0


if __name__ == "__main__":
    import sys
    sys.path.insert(0, __file__.rsplit("/", 2)[0] + "/server")
    raise SystemExit(selfcheck())
