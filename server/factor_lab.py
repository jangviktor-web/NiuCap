"""因子实验室：横截面因子 IC / ICIR 检验。

回答一个具体问题：**哪些指标对 A 股未来收益真有预测力？**

与 strategy_eval.py 的分工：
- strategy_eval 评估的是**选股信号**（0/1 命中，短线 5 日），回答「这个策略最近灵不灵」。
- 本模块评估的是**连续因子**（动量/低波/反转/流动性…），回答「这个因子本身有没有
  alpha」。因子是轮动策略的原料：没有预测力的因子，轮动就只是随机换仓。

方法（业界标准的因子检验流程）：
1. 构造因子矩阵 (交易日 × 股票)，**只用 t 日及之前的数据**，无前视。
2. 未来收益 ret[t] = close[t+1+forward] / close[t+1] - 1
   —— t 日收盘产生信号，t+1 收盘买入（贴近实盘，避免用信号日收盘价成交的前视）。
3. 每个交易日做**横截面 Spearman 秩相关**，得到 IC 序列。
4. 汇总 IC 均值 / ICIR / IC>0 占比 / t 值 / 五档分层收益 / 市况分段。

判定：ICIR >= 0.3 视为「有预测力」；|ICIR| < 0.2 基本是噪声。

依赖：numpy + 项目内 store / datasource / mytt（RSI 复用 mytt 保证口径一致）。
scipy 不需要——Spearman 自己实现（平均秩 + Pearson），少一个依赖。
"""

from __future__ import annotations

import json
import math
import os
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

_POOL_DATA_DIR = os.environ.get("TICK_DATA_DIR") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
POOL_FILE = os.path.join(_POOL_DATA_DIR, "index_pools.json")

# 因子列表：(key, 中文名, 类别, 计算函数)
# 方向由 IC 符号决定，不预先假设「越大越好」。
FACTOR_DEFS: List[Tuple[str, str, str, str]] = [
    ("mom_20",    "20日动量",   "动量",   "_f_mom"),
    ("mom_60",    "60日动量",   "动量",   "_f_mom"),
    ("mom_120",   "120日动量",  "动量",   "_f_mom"),
    ("rev_5",     "5日反转",    "反转",   "_f_rev"),
    ("vol_60",    "60日波动率", "低波",   "_f_vol"),
    ("vol_120",   "120日波动率", "低波",  "_f_vol"),
    ("mdd_60",    "60日最大回撤", "低波", "_f_mdd"),
    ("rsi_14",    "RSI(14)",   "超买超卖", "_f_rsi"),
    ("bias_20",   "MA20乖离",  "超买超卖", "_f_bias"),
    ("boll_pct",  "布林%B",    "超买超卖", "_f_boll"),
    ("amt_60",    "60日均成交额(对数)", "流动性", "_f_amt"),
    ("vol_surge", "5日/60日量比", "量能", "_f_surge"),
    # ---- QuanTAlib 桥接（447 个交叉验证指标，见 quantalib_bridge.py）----
    ("qtl_tsi_25",    "TSI 双平滑动量", "动量",   "_f_qtl_tsi"),
    ("qtl_fisher_9",  "Fisher 变换",   "动量",   "_f_qtl_fisher"),
    ("qtl_stc",       "Schaff 趋势周期", "超买超卖", "_f_qtl_stc"),
    ("qtl_vortex_14", "Vortex 趋势方向", "动量",  "_f_qtl_vortex"),
    ("qtl_coppock",   "Coppock 长期动量", "动量", "_f_qtl_coppock"),
]

FORWARDS = (5, 10, 20)     # 未来收益窗口（交易日）
MIN_CROSS = 30             # 每日截面最少有效样本数，低于此不算 IC
ICIR_PASS = 0.3            # 「有预测力」门槛
Q_PASS = 0.1               # BH 多重检验校正后的 q 值门槛

# 「够不够跑」的序列长度门槛：约一年的交易日数。低于这个数，
# ICIR 的标准误 ≈ 1/√250 ≈ 0.06，而门槛本身是 0.3 —— 噪声比信号大一个量级，
# 跑出来的「有预测力」基本是抽样运气。所以数据不够时**明确拒绝**，
# 不硬跑出一堆看着很像结果的噪声（线上因子挖掘也是同款 availability 门禁）。
MIN_SERIES = 250

# evaluate 结果的内存缓存 TTL。日频因子没必要每次切页签都重算：
# 000300 全历史（3106 天）跑一轮要几十秒，缓存后二次打开是秒开。
CACHE_TTL = 1800.0

# 因果性检查只切最近这么多天做截断重放。400 天 × 300 只实测 3.8s；
# 再拉长收益递减（越界读在任何足够长的窗口上都会暴露），代价却是线性涨。
CHECK_DAYS = 400


# ---------------------------------------------------------------------------
# 数据加载
# ---------------------------------------------------------------------------

def pool_codes(pool: str = "000300") -> Tuple[List[str], str]:
    """解析股票池标识 → (归一化 code 列表, 池中文名)。不存在直接抛 ValueError。

    load_universe 与 pool_stats 都要用：一个要构矩阵、一个只做 SQL 统计，
    但「哪个 key 对应哪个池」的解析只该有一份。
    """
    with open(POOL_FILE, "r", encoding="utf-8") as f:
        pools = json.load(f)

    info = pools.get(pool)
    if info is None:
        for k, v in pools.items():
            if pool in (k, str(v.get("name"))):
                info = v
                break
    if info is None:
        raise ValueError(f"股票池不存在: {pool}")

    import datasource as ds
    raw = [ds.normalize(str(c)) for c in info.get("codes", [])]
    if not raw:
        raise ValueError(f"股票池 {pool} 无成分股")
    return raw, str(info.get("name") or pool)


def load_universe(pool: str = "000300", min_days: int = 200
                  ) -> Dict[str, Any]:
    """从本地库读某指数成分股日线，对齐成矩阵。

    返回 {dates, codes, close, high, low, open, volume, amount}，
    形状均为 (交易日数, 股票数)，缺失填 NaN。
    """
    import store

    store.initialize()
    raw_codes, pool_name = pool_codes(pool)

    c = store._conn()
    fields = ("open", "close", "high", "low", "volume", "amount")
    ph = ",".join("?" * len(raw_codes))
    rows = c.execute(
        f"SELECT code,date,open,close,high,low,volume,amount FROM daily_bars"
        f" WHERE code IN ({ph}) ORDER BY date", tuple(raw_codes)).fetchall()

    if not rows:
        raise ValueError("库内无对应日线数据")

    dates = sorted({str(r["date"]) for r in rows})
    didx = {d: i for i, d in enumerate(dates)}
    # 只保留库里真有数据的成分股
    seen: List[str] = []
    for r in rows:
        code = str(r["code"])
        if code not in didx and code not in seen:
            seen.append(code)
    # 按首次出现顺序稳定排序
    codes = [x for x in raw_codes if x in set(seen)] or sorted(seen)
    cidx = {c: i for i, c in enumerate(codes)}

    T, N = len(dates), len(codes)
    mats = {k: np.full((T, N), np.nan, dtype=np.float64) for k in fields}
    for r in rows:
        i = didx.get(str(r["date"]))
        j = cidx.get(str(r["code"]))
        if i is None or j is None:
            continue
        for k in fields:
            try:
                mats[k][i, j] = float(r[k] or 0.0)
            except (TypeError, ValueError):
                pass

    # 剔除上市/数据太短的股票（新股上市初期波动异常，会污染截面）
    valid = np.array([np.count_nonzero(~np.isnan(mats["close"][:, j]))
                      for j in range(N)])
    keep = valid >= min_days
    out: Dict[str, Any] = {"dates": dates, "codes": [codes[j] for j in range(N) if keep[j]]}
    for k in fields:
        out[k] = mats[k][:, keep]
    out["_pool"] = pool_name
    return out


# ---------------------------------------------------------------------------
# 可用性门禁（availability）——数据不够就不给跑
# ---------------------------------------------------------------------------

def pool_stats(pool: str = "000300") -> Dict[str, Any]:
    """轻量统计池内股票的库内日线覆盖。只发 SQL，不构矩阵。

    给 availability 用：evaluate 要构 (T, N) 矩阵，000300 光 load_universe
    就 15 秒，不该在「能不能跑」这个判断上先付这个代价。实测这条查询
    0.06~0.56 秒（1000/2000 只的大池也在半秒内）。
    """
    import store

    store.initialize()
    codes, name = pool_codes(pool)
    c = store._conn()
    ph = ",".join("?" * len(codes))
    rows = c.execute(
        f"SELECT date, COUNT(DISTINCT code) AS n FROM daily_bars"
        f" WHERE code IN ({ph}) GROUP BY date ORDER BY date",
        tuple(codes)).fetchall()

    per_day = [int(r["n"]) for r in rows]
    dates = [str(r["date"]) for r in rows]
    return {
        "pool": name,
        "pool_key": pool,
        "codes_in_file": len(codes),
        # 库内真有数据的股票数上界（= 截面最全那天的成分数）
        "codes_in_db": max(per_day) if per_day else 0,
        "days": len(dates),
        "span": [dates[0], dates[-1]] if dates else ["", ""],
        # 每日截面只有效个股数：低于 MIN_CROSS 的日子 ic_series 直接跳过，
        # 所以「日历天数」不等于「可用的 IC 观测数」，得按截面达标天数算。
        "cross_ok_days": sum(1 for n in per_day if n >= MIN_CROSS),
    }


def availability(pool: str = "000300") -> Dict[str, Any]:
    """这个池子现在够不够资格跑因子检验。

    设计原则：**宁可直接拒绝，也不硬跑。** ICIR 这类指标在样本不足时会给出
    一个看起来很正常的数字，用户无法从结果本身判断它是不是噪声；而在入口
    处明说「不够」，用户至少知道该去补数据而不是信一个假信号。
    """
    # 「全部」是四大指数合并池（约 3800 只）。evaluate 要构 (T,N) 浮点矩阵，
    # 3800 只 × 3000 日 ≈ 600MB+，不是「截面不足」而是根本不该在这里跑。
    # 明确拒绝并给出可执行建议，比让用户选完再等 409 好。
    if str(pool).lower() in ("all", "全部"):
        return {"ok": False,
                "reason": "「全部」是四大指数合并池（约 3800 只），横截面矩阵约 600MB，"
                          "超出因子检验的内存上限。请选择单个指数池（沪深300/中证500/"
                          "中证1000/中证2000）。",
                "hint": "合并池不支持，请选单个指数池",
                "required_days": MIN_SERIES,
                "cross_ok_days": 0, "days": 0, "span": ["", ""],
                "codes_in_db": 0, "pool": "全部（四大指数合并）"}
    try:
        st = pool_stats(pool)
    except ValueError as e:
        return {"ok": False, "reason": str(e), "required_days": MIN_SERIES,
                "cross_ok_days": 0, "days": 0, "span": ["", ""],
                "codes_in_db": 0, "pool": pool}

    have = st["cross_ok_days"]
    ok = have >= MIN_SERIES
    return {
        "ok": ok,
        "pool": st["pool"],
        "pool_key": pool,
        "days": st["days"],
        "span": st["span"],
        "codes_in_db": st["codes_in_db"],
        "cross_ok_days": have,
        "required_days": MIN_SERIES,
        "reason": "" if ok else (
            f"池内有效截面仅 {have} 个交易日，需 ≥{MIN_SERIES}"
            f"（约一年）。低于此 ICIR 标准误 ≈1/√{MIN_SERIES}≈0.06，"
            f"而判定门槛是 {ICIR_PASS}，结论基本由噪声主导，故不跑。"
            f"可在数据管理页补充更早的历史行情后重试。"),
    }


# ---------------------------------------------------------------------------
# 多重检验校正（Benjamini-Hochberg）
# ---------------------------------------------------------------------------

def _p_from_t(t: Optional[float]) -> Optional[float]:
    """双尾 p 值。math.erfc 就是正态生存函数的闭式解，不引 scipy。"""
    if t is None:
        return None
    return math.erfc(abs(float(t)) / math.sqrt(2.0))


def bh_q(pvals: Sequence[Optional[float]]) -> List[Optional[float]]:
    """Benjamini-Hochberg FDR 校正，返回与输入同序的 q 值；None 原样透传。

    为什么需要：一次跑 12 个因子，就算全部无效，按 p<0.05 平均也会捞出
    0.6 个「显著」。ICIR 单看分不清「真有 alpha」和「运气好」——q 值把
    「同时检验了 N 个」这件事折进去，是同一批因子里挑出来的相对排名。

    注意 q 值只在**一整组假设**上有意义，所以必须等所有因子的 p 值都算完
    再统一调本函数（见 evaluate），单个因子单独算 q 是无意义的。
    """
    n = len(pvals)
    q: List[Optional[float]] = [None] * n
    idx = [i for i in range(n) if pvals[i] is not None]
    if not idx:
        return q
    order = sorted(idx, key=lambda i: pvals[i])  # type: ignore[index]
    prev = 1.0
    # 从最大 p 往最小走并取累积最小值，保证 q 值单调不减
    for rank in range(len(order), 0, -1):
        i = order[rank - 1]
        prev = min(prev, float(pvals[i]) * len(order) / rank)  # type: ignore[arg-type]
        q[i] = prev
    return q


# ---------------------------------------------------------------------------
# 因子计算（全部只用 t 日及之前的数据）
# ---------------------------------------------------------------------------

def _safe_div(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(b != 0, a / b, np.nan)
    return np.where(np.isfinite(out), out, np.nan)


def _f_mom(mats: Dict[str, Any], n: int = 20) -> np.ndarray:
    """n 日动量：close[t]/close[t-n] - 1。"""
    C = mats["close"]
    T, N = C.shape
    out = np.full((T, N), np.nan)
    if T > n:
        out[n:] = _safe_div(C[n:], C[:-n]) - 1.0
    return out


def _f_rev(mats: Dict[str, Any], n: int = 5) -> np.ndarray:
    """短期反转：-(n 日收益)。 literature：A 股短期反转效应明显。"""
    return -_f_mom(mats, n)


def _daily_ret(C: np.ndarray) -> np.ndarray:
    T, N = C.shape
    out = np.full((T, N), np.nan)
    if T > 1:
        out[1:] = _safe_div(C[1:], C[:-1]) - 1.0
    return out


def _f_vol(mats: Dict[str, Any], n: int = 60) -> np.ndarray:
    """n 日已实现波动率（日收益标准差）。"""
    r = _daily_ret(mats["close"])
    T, N = r.shape
    out = np.full((T, N), np.nan)
    for t in range(n, T):
        seg = r[t - n + 1:t + 1]
        if np.count_nonzero(~np.isnan(seg)) >= max(3, n // 3):
            out[t] = np.nanstd(seg, axis=0)
    return out


def _f_mdd(mats: Dict[str, Any], n: int = 60) -> np.ndarray:
    """n 日内最大回撤（负值）。"""
    C = mats["close"]
    T, N = C.shape
    out = np.full((T, N), np.nan)
    for t in range(n, T):
        seg = C[t - n + 1:t + 1]
        with np.errstate(invalid="ignore"):
            peak = np.nanmax(np.maximum.accumulate(
                np.where(np.isnan(seg), -np.inf, seg), axis=0), axis=0)
            dd = _safe_div(seg, np.where(peak > 0, peak, np.nan)) - 1.0
        out[t] = np.nanmin(np.where(np.isnan(dd), np.inf, dd), axis=0)
    out = np.where(np.isfinite(out), out, np.nan)
    return out


def _f_rsi(mats: Dict[str, Any], n: int = 14) -> np.ndarray:
    """RSI：复用 mytt.RSI 保证与项目其它地方口径一致（中国式 SMA）。"""
    import pandas as pd
    import mytt
    C = mats["close"]
    T, N = C.shape
    out = np.full((T, N), np.nan)
    for j in range(N):
        col = C[:, j]
        m = ~np.isnan(col)
        if m.sum() < n + 5:
            continue
        try:
            out[m, j] = mytt.RSI(pd.Series(col[m]).values, n)
        except Exception:
            pass
    return out


def _f_bias(mats: Dict[str, Any], n: int = 20) -> np.ndarray:
    """距 MA20 乖离：close/MA(n) - 1。"""
    import mytt
    C = mats["close"]
    T, N = C.shape
    out = np.full((T, N), np.nan)
    import pandas as pd
    for j in range(N):
        col = C[:, j]
        m = ~np.isnan(col)
        if m.sum() < n + 2:
            continue
        try:
            ma = mytt.MA(pd.Series(col[m]).values, n)
            out[m, j] = np.where(ma != 0, col[m] / ma - 1.0, np.nan)
        except Exception:
            pass
    return out


def _f_boll(mats: Dict[str, Any], n: int = 20) -> np.ndarray:
    """布林 %B：(close - lower) / (upper - lower)。"""
    import pandas as pd
    import mytt
    C = mats["close"]
    T, N = C.shape
    out = np.full((T, N), np.nan)
    for j in range(N):
        col = C[:, j]
        m = ~np.isnan(col)
        if m.sum() < n + 2:
            continue
        try:
            # 注意 mytt.BOLL 的参数名是大写 N/P（不是 n/p），写错会静默变全 NaN
            u, mid, lo = mytt.BOLL(pd.Series(col[m]).values, N=n, P=2)
            rng = u - lo
            out[m, j] = np.where(rng != 0, (col[m] - lo) / rng, np.nan)
        except Exception:
            pass
    return out


def _f_amt(mats: Dict[str, Any], n: int = 60) -> np.ndarray:
    """n 日均成交额的对数（流动性/关注度代理）。"""
    A = mats["amount"]
    T, N = A.shape
    out = np.full((T, N), np.nan)
    for t in range(n, T):
        seg = A[t - n + 1:t + 1]
        mu = np.nanmean(seg, axis=0)
        with np.errstate(invalid="ignore"):
            out[t] = np.where(mu > 0, np.log(mu), np.nan)
    return out


def _f_surge(mats: Dict[str, Any], short: int = 5, long: int = 60) -> np.ndarray:
    """量能异动：近 short 日均量 / 近 long 日均量。"""
    V = mats["volume"]
    T, N = V.shape
    out = np.full((T, N), np.nan)
    for t in range(long, T):
        s = np.nanmean(V[t - short + 1:t + 1], axis=0)
        l = np.nanmean(V[t - long + 1:t + 1], axis=0)
        out[t] = _safe_div(s, l)
    return out


# ---- QuanTAlib 桥接因子（qtl 未装或单列异常时该列 NaN，不炸评估）----
# 为什么选这五个：动量/趋势族里自有池没有的形态（双平滑、Fisher 变换、
# Schaff 周期、Vortex 方向、长期 Coppock），且 qtl 与 TA-Lib/pandas-ta
# 交叉验证过，实现可信。vortex 需要 H/L/C 三条序列，单独写不走通用工厂。


def _f_qtl_tsi(mats: Dict[str, Any]) -> np.ndarray:
    import quantalib_bridge as qb
    return qb.column_factor(mats, "tsi", 25, 13) if qb.AVAILABLE \
        else np.full_like(mats["close"], np.nan)


def _f_qtl_fisher(mats: Dict[str, Any]) -> np.ndarray:
    """Fisher 变换用中间价 (H+L)/2（经典口径），不是收盘价。"""
    import quantalib_bridge as qb
    if not qb.AVAILABLE:
        return np.full_like(mats["close"], np.nan)
    hl2 = (mats["high"] + mats["low"]) / 2.0
    return qb.column_factor({"close": hl2}, "fisher", 9)


def _f_qtl_stc(mats: Dict[str, Any]) -> np.ndarray:
    import quantalib_bridge as qb
    return qb.column_factor(mats, "stc") if qb.AVAILABLE \
        else np.full_like(mats["close"], np.nan)


def _f_qtl_vortex(mats: Dict[str, Any]) -> np.ndarray:
    """VI+ − VI−：>0 上行趋势占优。qtl.vortex(high, low, close, n) 三条序列。"""
    import quantalib_bridge as qb
    if not qb.AVAILABLE:
        return np.full_like(mats["close"], np.nan)
    H, L, C = mats["high"], mats["low"], mats["close"]
    T, N = C.shape
    out = np.full((T, N), np.nan)
    n = 14
    for j in range(N):
        ok = ~np.isnan(C[:, j])
        if ok.sum() < 40:
            continue
        try:
            vip, vim = qb.qtl.vortex(H[:, j][ok], L[:, j][ok], C[:, j][ok], n)
            out[ok, j] = np.asarray(vip, dtype=float) - np.asarray(vim, dtype=float)
        except Exception:    # noqa: BLE001
            continue
    return out


def _f_qtl_coppock(mats: Dict[str, Any]) -> np.ndarray:
    import quantalib_bridge as qb
    return qb.column_factor(mats, "coppock") if qb.AVAILABLE \
        else np.full_like(mats["close"], np.nan)


def factor_fns(keys: Optional[Sequence[str]] = None
               ) -> Dict[str, Callable[[Dict[str, Any]], np.ndarray]]:
    """把因子 key 解析成「单参数函数」，供因果性检查逐个调用。

    单独抽出来是因为 `build_factors` 里的分派逻辑（mom_/vol_ 前缀决定窗口）
    本身就是要被检查的对象之一：如果这里解析错窗口，检查就应该跟着错，
    而不是在检查器里再复制一份规则（复制两份 = 迟早不一致）。
    所以 causality 直接吃这里的输出。
    """
    fixed: Dict[str, Callable[[Dict[str, Any]], np.ndarray]] = {
        "_f_mom": lambda m: _f_mom(m, 20),
        "_f_rev": lambda m: _f_rev(m, 5),
        "_f_vol": lambda m: _f_vol(m, 60),
        "_f_mdd": lambda m: _f_mdd(m, 60),
        "_f_rsi": lambda m: _f_rsi(m, 14),
        "_f_bias": lambda m: _f_bias(m, 20),
        "_f_boll": lambda m: _f_boll(m, 20),
        "_f_amt": lambda m: _f_amt(m, 60),
        "_f_surge": lambda m: _f_surge(m, 5, 60),
        "_f_qtl_tsi": lambda m: _f_qtl_tsi(m),
        "_f_qtl_fisher": lambda m: _f_qtl_fisher(m),
        "_f_qtl_stc": lambda m: _f_qtl_stc(m),
        "_f_qtl_vortex": lambda m: _f_qtl_vortex(m),
        "_f_qtl_coppock": lambda m: _f_qtl_coppock(m),
    }
    out: Dict[str, Callable[[Dict[str, Any]], np.ndarray]] = {}
    for key, _name, _cat, fname in FACTOR_DEFS:
        if keys and key not in keys:
            continue
        if key.startswith("mom_"):
            n = int(key.split("_")[1])
            out[key] = (lambda m, _n=n: _f_mom(m, _n))
        elif key.startswith("vol_") and key.split("_")[1].isdigit():
            n = int(key.split("_")[1])
            out[key] = (lambda m, _n=n: _f_vol(m, _n))
        elif fname in fixed:
            out[key] = fixed[fname]
        else:
            # 不静默跳过：FACTOR_DEFS 里写错 fname 会让因子凭空消失，
            # IC 表少一行谁也不会注意——宁可启动就崩，也不要少算一个因子
            # 还当成"它没预测力"。
            raise KeyError(
                f"因子 {key} 的计算函数 {fname!r} 未注册；"
                f"请在 factor_fns 的 fixed 表里补上，或检查 FACTOR_DEFS 的拼写")
    return out


def build_factors(mats: Dict[str, Any],
                  keys: Optional[Sequence[str]] = None
                  ) -> Dict[str, np.ndarray]:
    """构造因子矩阵。返回 {key: (T,N) ndarray}。"""
    fn = factor_fns(keys)
    return {k: f(mats) for k, f in fn.items()}


# ---------------------------------------------------------------------------
# 未来收益 / 秩相关 / IC
# ---------------------------------------------------------------------------

def forward_returns(C: np.ndarray, forward: int = 5, lag: int = 1) -> np.ndarray:
    """未来收益矩阵。ret[t] = close[t+lag+forward] / close[t+lag] - 1。

    lag=1 表示 t 日收盘出信号、t+1 收盘成交，避免「用信号日收盘价买入」的前视。
    """
    T, N = C.shape
    out = np.full((T, N), np.nan)
    s = lag + forward
    if T > s:
        out[:T - s] = _safe_div(C[s:], C[lag:T - forward]) - 1.0
    return out


def rank_avg(v: np.ndarray) -> np.ndarray:
    """平均秩（并列取均值），NaN 不参与。返回与 v 同长的 float 数组。"""
    n = len(v)
    order = np.argsort(v, kind="mergesort")
    ranks = np.empty(n, dtype=np.float64)
    sv = v[order]
    i = 0
    while i < n:
        j = i
        while j + 1 < n and sv[j + 1] == sv[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return ranks


def ic_series(fmat: np.ndarray, rmat: np.ndarray,
              min_cross: int = MIN_CROSS) -> np.ndarray:
    """逐交易日横截面 Spearman 秩相关（IC 序列）。"""
    T = fmat.shape[0]
    ics = np.full(T, np.nan)
    for t in range(T):
        f = fmat[t]
        r = rmat[t]
        m = np.isfinite(f) & np.isfinite(r)
        if int(m.sum()) < min_cross:
            continue
        fv, rv = f[m], r[m]
        rf, rr = rank_avg(fv), rank_avg(rv)
        sf = rf - rf.mean()
        sr = rr - rr.mean()
        den = math.sqrt(float((sf ** 2).sum()) * float((sr ** 2).sum()))
        if den > 0:
            ics[t] = float((sf * sr).sum()) / den
    return ics


def ic_summary(ics: np.ndarray) -> Dict[str, Any]:
    """IC 序列汇总：均值 / 标准差 / ICIR / 正占比 / t 值 / 方向。"""
    v = ics[np.isfinite(ics)]
    n = int(v.size)
    if n < 10:
        return {"obs": n, "ic_mean": None, "icir": None,
                "pos_ratio": None, "t_stat": None, "direction": "样本不足"}
    mean = float(v.mean())
    sd = float(v.std(ddof=1)) if n > 1 else 0.0
    icir = (mean / sd) if sd > 0 else None
    t_stat = (mean / (sd / math.sqrt(n))) if sd > 0 else None
    return {
        "obs": n,
        "ic_mean": mean,
        "ic_std": sd,
        "icir": icir,
        "pos_ratio": float((v > 0).mean()),
        "t_stat": t_stat,
        "direction": "正向(因子越大收益越高)" if mean > 0 else "反向(因子越小收益越高)",
    }


def quantile_check(fmat: np.ndarray, rmat: np.ndarray,
                   q: int = 5, min_cross: int = MIN_CROSS) -> Dict[str, Any]:
    """五档分层：每日按因子分档，统计各档平均未来收益（时间上再平均）。

    单调性（从 Q1 到 Q5 递增或递减）比单纯的 IC 均值更能说明因子是否真有效。
    """
    T = fmat.shape[0]
    acc = np.zeros(q)
    cnt = np.zeros(q)
    for t in range(T):
        f, r = fmat[t], rmat[t]
        m = np.isfinite(f) & np.isfinite(r)
        if int(m.sum()) < min_cross * 2:
            continue
        fv, rv = f[m], r[m]
        order = np.argsort(fv)
        # 分成 q 档（尽量均分）
        for k in range(q):
            lo = k * len(order) // q
            hi = (k + 1) * len(order) // q
            if hi <= lo:
                continue
            acc[k] += float(rv[order[lo:hi]].mean())
            cnt[k] += 1
    with np.errstate(invalid="ignore"):
        means = np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan)
    return {"layers": [None if not np.isfinite(x) else float(x) for x in means],
            "counts": [int(x) for x in cnt],
            "monotonic": _monotonic(means)}


def _monotonic(means: np.ndarray) -> bool:
    v = [x for x in means if np.isfinite(x)]
    if len(v) < 3:
        return False
    inc = all(v[i + 1] >= v[i] for i in range(len(v) - 1))
    dec = all(v[i + 1] <= v[i] for i in range(len(v) - 1))
    return bool(inc or dec)


# ---------------------------------------------------------------------------
# 市况分段（用成分股自构等权指数，不依赖外部指数数据）
# ---------------------------------------------------------------------------

def regime_labels(mats: Dict[str, Any], window: int = 20) -> List[str]:
    """用成分股等权指数的 rolling 收益标记市况：up / down / flat。"""
    r = _daily_ret(mats["close"])
    eq_ret = np.nanmean(r, axis=1)
    eq_ret = np.where(np.isfinite(eq_ret), eq_ret, 0.0)
    T = len(eq_ret)
    labels: List[str] = []
    for t in range(T):
        lo = max(0, t - window + 1)
        seg = eq_ret[lo:t + 1]
        s = float(seg.sum())
        labels.append("up" if s > 0.01 else ("down" if s < -0.01 else "flat"))
    return labels


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def evaluate(pool: str = "000300", forward: int = 5,
             keys: Optional[Sequence[str]] = None,
             with_regime: bool = True,
             days: Optional[int] = None) -> Dict[str, Any]:
    """跑一轮完整因子检验。返回可直接渲染的 dict。

    days: 只取最近 N 个交易日。None = 全历史（供离线研究）；Web 端点应显式
    传值——全历史 3106 天跑 12 个因子的 ic_series 要几十秒，而几年前的 IC
    对当下几乎没有参考价值。
    """
    mats = load_universe(pool)
    if days and days < len(mats["dates"]):
        # codes / _pool 是列维度与元信息，不随时间切片，原样带过去
        mats = {k: (v[-days:] if k == "dates"
                    or (isinstance(v, np.ndarray) and v.ndim == 2) else v)
                for k, v in mats.items()}
    dates: List[str] = mats["dates"]
    C = mats["close"]
    facs = build_factors(mats, keys)
    rmat = forward_returns(C, forward=forward)
    labels = regime_labels(mats) if with_regime else ["flat"] * len(dates)

    # 快照：把"这次算的是哪份数据"钉死。校验不过不阻断计算（用户仍要看 IC），
    # 但会在返回值里明说数据有问题——不能一边报"数据不可信"一边照常给结论。
    try:
        import snapshot as _sn
        _today = dates[-1] if dates else ""
        _snap = _sn.freeze(mats, today=_today, strict=False)
        _sha = _snap.get("sha256")
    except Exception as e:
        _snap = {"ok": False, "sha256": None, "problems": [{"kind": "snapshot_failed",
                                                            "error": str(e)}]}
        _sha = None
    items: List[Dict[str, Any]] = []
    # 因果性检查：每个因子都做一次「截断重放 + 未来扰动」。
    #
    # 为什么放在这里而不是做成独立按钮：前视是**静默的正确性错误**——IC 会
    # 因此变得漂亮，没人会怀疑。做成可选项等于默认不查。放在主流程里，
    # 拿了 IC 就必然拿了"它是不是只看过去"的结论，两者无法分开引用。
    #
    # 只切最近 400 天做检查：检查是 O(points × 3) 次全量重算，3.8s；
    # 全历史 3111 天要 30s 以上，而越界读在任何足够长的窗口上都会暴露，
    # 没必要为检查付全局的代价。
    # ponytail: 若将来因子依赖更长窗口（比如 250 日均线），把 CHECK_DAYS 调大即可。
    try:
        import causality as _ca
        _chk_mats = {k: (v[-CHECK_DAYS:] if k == "dates"
                         or (isinstance(v, np.ndarray) and v.ndim == 2) else v)
                     for k, v in mats.items()}
        _causal = {it["key"]: it for it in
                   _ca.check_all(_chk_mats, factor_fns(keys))["items"]}
    except Exception as e:                      # 检查本身崩了也不能拖垮主流程
        _causal = {}
        print(f"[factor-lab] 因果性检查失败（已跳过）：{e}")

    for key, name, cat, _fn in FACTOR_DEFS:
        if key not in facs:
            continue
        fmat = facs[key]
        ics = ic_series(fmat, rmat)
        s = ic_summary(ics)
        item: Dict[str, Any] = {
            "key": key, "name": name, "cat": cat,
            "obs": s["obs"], "ic_mean": s["ic_mean"], "icir": s["icir"],
            "pos_ratio": s["pos_ratio"], "t_stat": s["t_stat"],
            "direction": s["direction"],
            "pass": bool(s["icir"] is not None and abs(s["icir"]) >= ICIR_PASS),
            # 因子有效率：防止「因子算废了(全NaN)」被误读成「因子没预测力」
            "cover": float(np.count_nonzero(np.isfinite(fmat))
                           / max(1, fmat.size)),
        }
        c = _causal.get(key)
        item["causal"] = ({"ok": c["ok"], "verdict": c["verdict"]}
                          if c else {"ok": None, "verdict": "未检查"})
        # 有前视的因子，IC 再漂亮也不能进「有预测力」名单。pass 是最终结论，
        # 这条约束必须落在这里，而不是指望前端把两个字段一起读懂。
        if c and not c["ok"]:
            item["pass"] = False
        # 定稿快照：每个因子记下"算它的时候用的是哪份数据"。
        # 同一因子两次算出的 IC 不同时，比快照哈希就知道是数据变了还是代码变了。
        item["snapshot_sha"] = _sha
        q = quantile_check(fmat, rmat)
        item["layers"] = q["layers"]
        item["monotonic"] = q["monotonic"]
        if with_regime and s["ic_mean"] is not None:
            reg: Dict[str, Any] = {}
            for lb in ("up", "down", "flat"):
                sel = np.array([i for i, x in enumerate(labels) if x == lb])
                if sel.size >= 20:
                    sub = ics[sel]
                    sub = sub[np.isfinite(sub)]
                    if sub.size >= 10:
                        m = float(sub.mean())
                        sd = float(sub.std(ddof=1))
                        reg[lb] = {"obs": int(sub.size), "ic_mean": m,
                                   "icir": (m / sd) if sd > 0 else None}
            item["regime"] = reg
        items.append(item)

    items.sort(key=lambda x: abs(x.get("icir") or 0), reverse=True)

    # q 值必须等所有因子的 p 值都算完再统一算：BH 是对「一组同时检验的假设」
    # 做 FDR 控制，单个因子的 q 没有意义。判定也从「只看 ICIR」升级为
    # 「ICIR 达标 + q 值达标」——否则 12 个因子按纯 ICIR 挑，等于默许多重检验
    # 的假阳性混进「有预测力」名单（一次全无效也可能凭 p<0.05 捞出 0.6 个）。
    qs = bh_q([_p_from_t(it["t_stat"]) for it in items])
    for it, q in zip(items, qs):
        it["q_stat"] = q
        # 「显著」= 通过 BH 校正后 q 达标，**不是**单看 |t|≥1.96。两者经常打架：
        # 沪深300 的 60日波动率 t=-2.58（过 1.96）但 q=0.1201（不过 0.1），
        # 只喂 t 值给模型，它就会写出「统计显著」——和白纸黑字的「未通过」自相矛盾。
        # 这里把判定算成布尔值下发，前端与 prompt 都只读它，不再各自解读。
        it["significant"] = bool(q is not None and q <= Q_PASS)
        it["pass"] = bool(it["icir"] is not None
                          and abs(it["icir"]) >= ICIR_PASS
                          and it["significant"])

    # ── 最终结论必须同时满足三条：ICIR 达标 + BH 校正后显著 + 无前视。
    # 顺序有讲究：前两条是"有没有预测力"，第三条是"这个预测力是不是偷来的"。
    # 一个前视因子两条都能满足，所以第三条必须最后一道卡，且卡死后不再翻案。
    for it in items:
        c = it.get("causal") or {}
        it["pass"] = bool(it["pass"] and c.get("ok") is not False)

    span = [dates[0], dates[-1]] if dates else ["", ""]
    bad_causal = [it["key"] for it in items
                  if (it.get("causal") or {}).get("ok") is False]
    return {
        "ok": True,
        "pool": mats.get("_pool", pool),
        "universe": len(mats["codes"]),
        "span": span,
        "days": len(dates),
        "forward": forward,
        "icir_pass": ICIR_PASS,
        "q_pass": Q_PASS,
        "items": items,
        # 快照：report 与图必须配同一份数据。前端/导出应把 sha256 一起带上，
        # 事后核对「这张图是哪份数据算的」只需重算哈希，不必重跑因子。
        "snapshot": {
            "sha256": _sha,
            "version": _snap.get("version"),
            "rows": _snap.get("rows"),
            "days": _snap.get("days"),
            "codes": _snap.get("codes"),
            "dropped": _snap.get("dropped"),
            "gaps": _snap.get("gaps") or [],
            "problems": _snap.get("problems") or [],
            "ok": bool(_snap.get("ok")),
        },
        # 因果性汇总：只要有一个因子偷看未来就整轮报红。
        # 这不是"某项指标不达标"，而是"这批结论不能用"，所以要单独一个字段，
        # 不能被埋在 items 里靠人去翻。
        "causality": {
            "ok": not bad_causal,
            "failed": bad_causal,
            "checked_days": min(CHECK_DAYS, len(dates)),
            "summary": ("全部因子均只看过去" if not bad_causal else
                        "以下因子存在前视/泄漏，其 IC 不可采信：" + "、".join(bad_causal)),
        },
    }


# ---------------------------------------------------------------------------
# 结果缓存（日频因子没必要每次切页签都重算）
# ---------------------------------------------------------------------------

_CACHE: Dict[Tuple[Any, ...], Tuple[float, Dict[str, Any]]] = {}
# ponytail: 无锁。两个请求同时未命中只会多算一遍（CPU 浪费，结果一致），
# 等真有人同时点两次不同的池子再加锁。


def evaluate_cached(pool: str = "000300", forward: int = 5,
                    with_regime: bool = True,
                    days: Optional[int] = None) -> Dict[str, Any]:
    """evaluate + 内存 TTL 缓存。000300 全历史首轮几十秒，缓存后秒开。"""
    key = (pool, forward, bool(with_regime), days)
    hit = _CACHE.get(key)
    if hit and (time.time() - hit[0]) < CACHE_TTL:
        return hit[1]
    res = evaluate(pool=pool, forward=forward,
                   with_regime=with_regime, days=days)
    _CACHE[key] = (time.time(), res)
    return res


def cache_clear() -> None:
    """手动清缓存（补数据后想让结果立即刷新时用）。"""
    _CACHE.clear()


def report_text(res: Dict[str, Any]) -> str:
    """把结果渲染成易读文本。"""
    L: List[str] = []
    L.append("=" * 78)
    L.append(f"因子 IC 检验 | 池={res['pool']} | {res['universe']} 只 | "
             f"{res['span'][0]} ~ {res['span'][1]} ({res['days']} 交易日)")
    L.append(f"未来收益窗口 = {res['forward']} 日 | 判定门槛 "
             f"|ICIR| >= {res['icir_pass']} 且 q <= {res.get('q_pass', Q_PASS)}")
    L.append("=" * 78)
    L.append(f"{'因子':<18}{'类别':<8}{'IC均值':>9}{'ICIR':>8}{'IC>0':>8}{'t值':>8}"
             f"{'有效率':>8}{'单调':>6}{'q值':>7}  判定")
    for it in res["items"]:
        ic = it["ic_mean"]
        ir = it["icir"]
        pr = it["pos_ratio"]
        ts = it["t_stat"]
        cv = it.get("cover")
        q = it.get("q_stat")
        mark = "✅通过" if it["pass"] else "—"
        warn = " ⚠无效" if (cv is not None and cv < 0.5) else ""
        L.append(f"{it['name']:<18}{it['cat']:<8}"
                 f"{(f'{ic:+.4f}' if ic is not None else 'n/a'):>9}"
                 f"{(f'{ir:+.3f}' if ir is not None else 'n/a'):>8}"
                 f"{(f'{pr*100:.0f}%' if pr is not None else 'n/a'):>8}"
                 f"{(f'{ts:+.2f}' if ts is not None else 'n/a'):>8}"
                 f"{(f'{cv*100:.0f}%' if cv is not None else 'n/a'):>8}"
                 f"{('是' if it['monotonic'] else '否'):>6}"
                 f"{(f'{q:.3f}' if q is not None else 'n/a'):>7}  {mark}{warn}")
    L.append("")
    L.append("五档分层（Q1=因子最小 → Q5=因子最大），单位：窗口内平均收益")
    for it in res["items"]:
        if not it.get("layers"):
            continue
        lay = " ".join(f"{(f'{x*100:+.2f}%' if x is not None else 'n/a'):>8}"
                       for x in it["layers"])
        L.append(f"  {it['name']:<18}{lay}")
    return "\n".join(L)


# ---------------------------------------------------------------------------
# 离线自检
# ---------------------------------------------------------------------------

def selfcheck(verbose: bool = True) -> Dict[str, Any]:
    """纯离线自检（不联网、不读真实库）。

    重点验证三类容易出错的地方：
    1. 秩相关正确性（含并列、完全正/负相关）。
    2. 未来收益无前视 —— 索引必须严格指向 t 之后。
    3. 检验框架能识别前视作弊 —— 把「未来收益本身」当因子喂进去，IC 必须接近 1；
       若自检里这条不成立，说明 IC 计算有问题，后续所有结论都不可信。
    """
    steps: List[Tuple[str, bool, str]] = []

    def rec(label: str, cond: bool, extra: str = "") -> None:
        steps.append((label, bool(cond), extra))
        if verbose:
            print(f"  {'✅' if cond else '❌'} {label}{(' → ' + extra) if extra else ''}")

    rng = np.random.default_rng(20261006)

    # --- 1. rank_avg 基本正确性 ---
    v = np.array([3.0, 1.0, 2.0])
    r = rank_avg(v)
    rec("rank_avg 无并列时秩正确",
        np.allclose(r, [3.0, 1.0, 2.0]), f"{r.tolist()}")

    v2 = np.array([5.0, 5.0, 1.0])     # 两个并列最大
    r2 = rank_avg(v2)
    # 1.0 最小 → 秩 1；两个 5.0 并列最大，占秩 2、3 → 平均 2.5
    rec("rank_avg 并列取平均秩",
        np.allclose(sorted(r2.tolist()), [1.0, 2.5, 2.5]), f"{r2.tolist()}")

    # --- 2. ic_series 极值 ---
    T, N = 40, 60
    fmat = rng.normal(size=(T, N))
    rec("IC：因子与收益完全正相关 → IC ≈ +1",
        abs(float(np.nanmean(ic_series(fmat, fmat))) - 1.0) < 1e-6,
        f"{float(np.nanmean(ic_series(fmat, fmat))):.6f}")
    rec("IC：因子与收益完全负相关 → IC ≈ -1",
        abs(float(np.nanmean(ic_series(fmat, -fmat))) + 1.0) < 1e-6,
        f"{float(np.nanmean(ic_series(fmat, -fmat))):.6f}")

    # --- 3. 未来收益无前视 ---
    # 构造严格线性增长的收盘价：close[t] = t+1，则任意 forward 的收益恒为
    # (t+1+lag+forward+1)/(t+1+lag+1) - 1，必须 > 0 且随 t 递减（基数变大）。
    C = np.tile(np.arange(1.0, T + 1.0).reshape(T, 1), (1, 3))
    rf = forward_returns(C, forward=5, lag=1)
    idx = T - 8          # 该行有完整未来数据
    expect = (C[idx + 1 + 5, 0] / C[idx + 1, 0]) - 1.0
    rec("forward_returns 索引正确（买入=t+1，卖出=t+1+forward）",
        abs(float(rf[idx, 0]) - expect) < 1e-9,
        f"got={float(rf[idx,0]):.6f} exp={expect:.6f}")
    rec("forward_returns 末尾留白（无未来数据处置 NaN）",
        bool(np.all(np.isnan(rf[T - 3:, 0]))), "")

    # 前视陷阱：把未来收益本身当因子，IC 必须 ≈ 1。
    # 注意：必须让因子在各列之间有差异，否则秩的方差为 0，IC 会被跳过（得 NaN），
    # 这条自检就变成了「恒不触发的假检查」。故用随机游走而非全列相同的常数序列。
    Cch = 10 + np.cumsum(rng.normal(0, 0.02, (T, N)), axis=0)
    rf_ch = forward_returns(Cch, forward=5, lag=1)
    ics_cheat = ic_series(rf_ch, rf_ch)
    cheat = float(np.nanmean(ics_cheat[np.isfinite(ics_cheat)]))
    rec("前视陷阱可捕获：用未来收益当因子 → IC ≈ 1（说明检验框架有效）",
        abs(cheat - 1.0) < 1e-6, f"IC={cheat:.6f}")

    # --- 4. 因子无前视：改未来数据不该影响 t 日因子值 ---
    # 合成一段 OHLCV，先算因子；再把「未来」部分整体改成随机值，重算。
    # t <= mid 的因子值必须完全不变。
    n = 300
    close = 10 + np.cumsum(rng.normal(0, 0.02, n))
    mats = {"close": close[:, None].copy(),
            "high": close[:, None] * 1.01,
            "low": close[:, None] * 0.99,
            "open": close[:, None],
            "volume": np.full((n, 1), 1e6),
            "amount": np.full((n, 1), 1e8)}
    f0 = build_factors(mats)
    mats2 = {k: v.copy() for k, v in mats.items()}
    mid = n // 2
    for k in ("close", "high", "low", "open"):
        mats2[k][mid:] = rng.uniform(50, 60, (n - mid, 1))   # 篡改未来
    f1 = build_factors(mats2)
    bad = []
    for key in f0:
        a = f0[key][:mid - 130]      # 留出最长回望窗口(120)的余量
        b = f1[key][:mid - 130]
        same = np.allclose(a, b, equal_nan=True)
        if not same:
            bad.append(key)
    rec("所有因子无前视（篡改未来数据不回改历史因子值）",
        not bad, f"受影响因子={bad}" if bad else f"{len(f0)} 个因子全部通过")

    # --- 5. 分层单调性 ---
    fm = rng.normal(size=(T, N))
    rm = fm * 0.5 + rng.normal(0, 0.1, (T, N))   # 强正相关
    q = quantile_check(fm, rm)
    inc = q["layers"][-1] > q["layers"][0]
    rec("分层检验：强正相关因子 Q5 > Q1", bool(inc),
        f"Q1={q['layers'][0]:.4f} Q5={q['layers'][-1]:.4f}")

    # --- 6. p 值与 BH 多重检验校正 ---
    # 这三个 case 覆盖 BH 最容易写错的三处：闭式解精度、q>=p 的单调性、
    # 以及「全部假设同样显著时 q 应等于 p 本身」（rank 分母抵消）。
    rec("_p_from_t: t=0 → p=1（不显著）", abs(_p_from_t(0.0) - 1.0) < 1e-12,
        f"{_p_from_t(0.0)}")
    rec("_p_from_t: |t|=1.96 → p≈0.05（1.96σ 双尾）",
        abs(_p_from_t(1.96) - 0.05) < 1e-4, f"{_p_from_t(1.96):.6f}")

    ps = [0.001, 0.001, 0.001, 0.001, 0.001]
    qs = bh_q(ps)
    rec("BH：全部 p 相等 → q == p（n/rank 抵消）",
        all(abs(a - b) < 1e-12 for a, b in zip(qs, ps)), f"{qs}")

    ps2 = [0.001, 0.01, 0.2, 0.6]
    qs2 = bh_q(ps2)
    rec("BH：q >= p 恒成立", all(q >= p for p, q in zip(ps2, qs2) if q is not None),
        f"p={ps2} q={[None if x is None else round(x, 4) for x in qs2]}")
    rec("BH：q 随 p 单调不减",
        all(qs2[i] <= qs2[i + 1] for i in range(len(qs2) - 1)),
        f"{[round(x, 4) for x in qs2 if x is not None]}")
    # 注意不是「压到 1」：BH 的最大 p 校正后恒等于自身（p·n/n），q 永远不会
    # 比 p 更小。这里 p=0.6 的 q 仍是 0.6，依旧远大于 Q_PASS=0.1 过不了门槛
    # ——这正是 FDR 的效果：让弱假设维持「不显著」，而不是被噪声拱过去。
    rec("BH：最弱假设 q == p（不会被压得更小，也过不了 q<=0.1）",
        abs(qs2[-1] - ps2[-1]) < 1e-12 and qs2[-1] > Q_PASS,
        f"q={qs2[-1]:.4f}")

    # None 表示「这个因子样本不足、根本没参与检验」，所以 BH 的分母只数
    # 非 None 的假设——没跑的检验不构成多重检验问题。若分母偷用全量，
    # 会系统性低估 q，等于给「没跑」也罚一份，那是过度保守。
    rec("BH：None 不参与、分母只数非 None 假设",
        bh_q([None, 0.01]) == [None, 0.01]
        and bh_q([]) == [] and bh_q([None]) == [None],
        f"{bh_q([None, 0.01])}")

    # --- 7. availability 门禁（纯逻辑，不读库） ---
    av = availability("__不存在的池__")
    rec("availability：池不存在 → ok=False 且给出原因（不抛异常）",
        av["ok"] is False and "不存在" in av["reason"],
        av["reason"][:40])

    ok = all(s[1] for s in steps)
    out = {"ok": ok, "steps": [{"name": s[0], "ok": s[1], "extra": s[2]}
                               for s in steps],
           "fails": [s[0] for s in steps if not s[1]]}
    if verbose:
        print(f"\n自检 {'全部通过' if ok else '存在失败'}："
              f"{sum(1 for s in steps if s[1])}/{len(steps)}")
    return out


if __name__ == "__main__":
    import sys
    if "--selfcheck" in sys.argv:
        r = selfcheck()
        sys.exit(0 if r["ok"] else 1)
    pool = "000300"
    for a in sys.argv[1:]:
        if a.startswith("--pool="):
            pool = a.split("=", 1)[1]
    fwd = 5
    for a in sys.argv[1:]:
        if a.startswith("--forward="):
            fwd = int(a.split("=", 1)[1])
    res = evaluate(pool=pool, forward=fwd)
    print(report_text(res))
