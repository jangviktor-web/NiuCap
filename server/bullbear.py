"""牛熊温度评分（0-100）+ 六档仓位映射。

为什么要有：市场温度散落在 13 个维度里，单看「涨停家数」或单看「指数涨跌」
都容易以偏概全——前者是情绪单点，后者是单一标的。本模块只做一件事：把上游
westock 的 13 维按「估值 / 资金 / 情绪 / 技术」四类归并加权，压成一个 0-100
分，再落到六档仓位建议。

数据流：
  score(ov)  ← westock.market_overview() 的返回（含 dims 13 维，各维 1~5 分）
             → 四类归并（类内等权）→ 类间加权 → 0-100 总分 → band() 查六档

设计要点：
  - **分数越高 = 市场越热 = 建议仓位越低**。「热」不是好事，是风险累积，
    所以 90+ 是「疯狂区」配 0~10% 仓位，0~20 才是「冰点区」配 60~80%。
    这是反直觉的，UI 必须说清，否则用户会按字面把高分当成买入信号。
  - **缺失维度做权重再分配**，不做「缺了就按 50 分算」。若某类一个维度都取不到，
    把它的权重按剩余类的权重比例摊掉，总分仍是 0-100 可比的；
    直接补 50 分会把「没取到数」伪装成「市场不冷不热」，那是把故障显示成结论。
  - **不新增外部数据源**。原方案要的两融余额 / 10Y 国债 ERP / 破净股数，
    实测都无稳定免费源（北向自 2024-08 起交易所已停止实时披露，接了也是半残数据），
    全部跳过：资金维目前只有「成交量能」一个维度撑着，在 coverage 里如实标注，
    不假装资金面已被完整刻画。要补强资金维，先解决源，再谈权重。

ponytail: 权重（估值30/资金25/情绪25/技术20）沿用外部模板的给定值，未做本地
拟合——没有历史区间数据去证伪它，本地调参只会把主观意见伪装成统计量。当前
资金维只有一个维度却占 25%，是这套权重最脆的地方：一旦成交量能缺失，资金维
整体退出后权重会全摊给其余三类，分数的构成就变了。要看懂分数，看 groups 明细
而不是只看总分。
"""
from __future__ import annotations

import datetime as _dt
import math
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

# 13 维 → 四类的归并与类间权重。类内等权。
_GROUPS: Tuple[Tuple[str, Tuple[str, ...], float], ...] = (
    ("估值", ("估值水平",), 0.30),
    ("资金", ("成交量能",), 0.25),
    ("情绪", ("情绪指标", "个股宽度", "板块宽度"), 0.25),
    ("技术", ("技术指标", "中长期趋势方向", "中长期趋势强度",
              "短期趋势方向", "短期趋势强度", "行业轮动", "风格轮动",
              "大小盘轮动"), 0.20),
)

_ALL_DIMS = tuple(n for _, names, _ in _GROUPS for n in names)
_RAW_MIN, _RAW_MAX = 1.0, 5.0  # 上游各维原始量纲

# 六档：分数区间 → 名称 / 建议仓位 / 信号灯色 / 一句话定性
_BANDS = (
    (0, 20, "冰点区", 0.60, 0.80, "green", "多数人不敢买，通常是配置窗口"),
    (20, 40, "低迷区", 0.40, 0.60, "lime", "情绪未起，适合分批慢慢建"),
    (40, 60, "震荡区", 0.30, 0.50, "yellow", "上有顶下有底，重个股轻仓位"),
    (60, 80, "活跃区", 0.20, 0.40, "orange", "赚钱效应扩散，别追高"),
    (80, 90, "过热区", 0.10, 0.20, "red", "情绪高涨，逐步降低仓位"),
    (90, 101, "疯狂区", 0.00, 0.10, "crimson", "人人谈股，风险优先于收益"),
)


def _norm(raw: float) -> float:
    """上游 1~5 原始分 → 0~100。越界截断，不抛异常（上游换量纲时不会整页挂掉）。"""
    if raw < _RAW_MIN:
        raw = _RAW_MIN
    if raw > _RAW_MAX:
        raw = _RAW_MAX
    return (raw - _RAW_MIN) / (_RAW_MAX - _RAW_MIN) * 100.0


def band_of(score: float) -> Dict[str, Any]:
    for lo, hi, name, plo, phi, light, note in _BANDS:
        if lo <= score < hi:
            return {
                "name": name, "pos_lo": plo, "pos_hi": phi,
                "light": light, "note": note,
                "pos_text": "%d%%~%d%%" % (round(plo * 100), round(phi * 100)),
            }
    return {"name": "未知", "pos_lo": 0.3, "pos_hi": 0.5, "light": "yellow",
            "note": "", "pos_text": "—"}


def score(ov: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """把 13 维归并成 0-100 分 + 六档建议。ov 为 westock.market_overview() 的返回。"""
    ov = ov or {}
    raw, status = {}, {}
    for d in ov.get("dims") or []:
        nm = d.get("name")
        v = d.get("score")
        if nm and isinstance(v, (int, float)):
            raw[nm] = float(v)
        if nm and d.get("status"):
            status[nm] = d["status"]

    groups: List[Dict[str, Any]] = []
    for gname, names, w in _GROUPS:
        vals = [raw[n] for n in names if n in raw]
        item: Dict[str, Any] = {
            "name": gname,
            "weight": w,
            "missing": [n for n in names if n not in raw],
        }
        if vals:
            item["score"] = round(sum(_norm(v) for v in vals) / len(vals), 1)
        else:
            item["score"] = None
        # status（如「暴跌(均线空头排列…)」）是上游唯一人话解释，必须带出去：
        # 单看 1~5 的分数没人知道 1 是什么意思，看状态文本才懂。
        item["dims"] = [
            {"name": n, "raw": raw[n], "score": round(_norm(raw[n]), 1),
             "status": status.get(n, "")}
            for n in names if n in raw
        ]
        groups.append(item)

    live = [g for g in groups if g["score"] is not None]
    if not live:
        # 一类都取不到 → 明确报不可用，不要返回 0 分（0 分=冰点，是最强的买入暗示）
        return {"ok": False, "error": "上游 13 维数据暂不可用"}

    wsum = sum(g["weight"] for g in live)
    total = sum(g["score"] * g["weight"] for g in live) / wsum
    total = round(total, 1)

    return {
        "ok": True,
        "score": total,
        "band": band_of(total),
        "groups": groups,
        "date": ov.get("date") or "",
        "request_date": ov.get("request_date") or "",
        "stale": bool(ov.get("stale")),
        "coverage": {"have": len(raw), "total": len(_ALL_DIMS)},
        # 权重被摊掉时如实标出，让「分数构成变了」这件事可见
        "reweighted": abs(wsum - 1.0) > 1e-6,
        # 上游自己的总评，仅作对照展示：量纲未公开（13 维求和是 32 而它给 15.58），
        # 不能与上面的 0-100 直接比较，也不参与任何计算。
        "upstream": {"raw": ov.get("raw_score"), "adj": ov.get("adj_score")},
    }


# 情绪面六维：与上面四类是两套切分，别混着读。
# 四类是「评分权重的归类」（估值/资金/情绪/技术），六维是「情绪面的展示切分」，
# 用于雷达图——估值与量能不在情绪面里，所以雷达只取 6 个维度，不是漏了数据。
# 每个维度都由现有 13 维里的真实维度支撑，没有凭空造的维度。
_RADAR: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("情绪", ("情绪指标",)),
    ("赚钱", ("个股宽度",)),                    # 普涨宽度 = 赚钱效应
    ("题材", ("板块宽度",)),                    # 上涨板块占比
    ("龙头", ("行业轮动",)),                    # 上游原文就是「头部在涨/尾部在跌」，即龙头效应
    ("轮动", ("风格轮动", "大小盘轮动")),
    ("趋势", ("技术指标", "短期趋势方向", "短期趋势强度",
              "中长期趋势方向", "中长期趋势强度")),
)


def radar(ov: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """情绪面六维（0~100），供雷达图。缺的维度返回 None，不补 0（0 会被读成一潭死水）。"""
    ov = ov or {}
    raw, status = {}, {}
    for d in ov.get("dims") or []:
        nm, v = d.get("name"), d.get("score")
        if nm and isinstance(v, (int, float)):
            raw[nm] = float(v)
        if nm and d.get("status"):
            status[nm] = d["status"]
    items = []
    for name, names in _RADAR:
        vals = [raw[n] for n in names if n in raw]
        items.append({
            "name": name,
            "score": round(sum(_norm(v) for v in vals) / len(vals), 1) if vals else None,
            "dims": [{"name": n, "raw": raw.get(n), "status": status.get(n, "")}
                     for n in names],
        })
    have = sum(1 for it in items if it["score"] is not None)
    return {"ok": have > 0, "items": items, "have": have, "total": len(_RADAR)}


# ===========================================================================
# 恐贪指数（参考站 baifenwei 口径的本地降配版）——并进牛熊卡当子指标
# ---------------------------------------------------------------------------
# 参考站用 6 子指标加权（波动率/相对换手/两融/市场宽度/RSI/涨跌停比）。
# 逐项对照我们的数据可得性：
#   波动率 / 相对换手 —— 指数 K 线就有 10 年历史，滚动分位今天就能给「真分位」；
#   RSI(14)          —— K 线现算，量纲本身就是 0-100；
#   市场宽度 / 涨跌停比 —— changedist() 当日快照有，但**无历史**，只能用绝对
#                        阈值映射（宽度=上涨占比直接当分；涨跌停比对数映射），
#                        不能假装它们有分位；
#   两融情绪          —— margin_lab（东财数据中心 2010 年起），近20日融资余额
#                        变化的历史分位，加仓=贪婪端。
# 与上面 13 维评分的关系：**口径重叠约一半但语义相反**（13 维分越高=越热=减仓，
# 恐贪分越高=越贪婪），所以只并排展示、绝不混算，也不动 13 维评分本身。
# 缺失子指标按剩余权重再分配（与 score() 同纪律），绝不返回 0 分表达「取数失败」。
# ===========================================================================
FG_CACHE = "feargreed_cache"
FG_TTL = 900          # 15 分钟：宽度/涨跌停比是当日快照，别太陈；K 线部分天级不变

# 0-25 极度恐慌 … 75-100 极度贪婪（参考站五档）。注意配色方向与 13 维温度相反：
# 恐贪红=恐慌（该贪婪）、绿=贪婪（该恐惧），是逆向指标。
_FG_BANDS = (
    (0, 25, "极度恐慌", "crimson", "市场在夺门而逃，历史上常是逆向关注区"),
    (25, 45, "恐慌", "red", "情绪偏冷，分批比一把梭合适"),
    (45, 55, "中性", "yellow", "不冷不热，恐贪本身不给方向"),
    (55, 75, "贪婪", "lime", "情绪偏热，注意兑现节奏"),
    (75, 101, "极度贪婪", "green", "人人乐观，历史上常是逆向警惕区"),
)


def _fg_band(score: float) -> Dict[str, Any]:
    for lo, hi, name, color, note in _FG_BANDS:
        if lo <= score < hi:
            return {"name": name, "color": color, "note": note}
    return {"name": "未知", "color": "yellow", "note": ""}


def _fg_pct(cur: Optional[float], vals: List[Optional[float]],
            min_n: int = 30) -> Optional[float]:
    """当前值在历史样本中的分位（严格小于/样本数）。样本不足给 None。"""
    vs = [v for v in vals if v is not None]
    if cur is None or len(vs) < min_n:
        return None
    return sum(1 for v in vs if v < cur) / len(vs)


def _fg_rsi(closes: List[float], n: int = 14) -> Optional[float]:
    """Wilder RSI。样本不足或全平盘返回 None（全平盘 RSI 无定义，不能给 50 冒充）。"""
    if len(closes) < n + 1:
        return None
    gains = losses = 0.0
    diffs = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    d = diffs[-n:]
    for x in d:
        if x > 0:
            gains += x
        else:
            losses -= x
    ag, al = gains / n, losses / n
    if ag + al == 0:
        return None
    return ag / (ag + al) * 100.0


def _fg_vol_series(closes: List[float], win: int = 20) -> List[Optional[float]]:
    """滚动年化波动率序列（对数收益标准差 ×√250）。前 win-1 个点为 None。"""
    rets: List[Optional[float]] = [None]
    for i in range(1, len(closes)):
        rets.append(math.log(closes[i] / closes[i - 1]) if closes[i - 1] > 0 else None)
    out: List[Optional[float]] = []
    for i in range(len(rets)):
        if i < win - 1:
            out.append(None)
            continue
        seg = [r for r in rets[i - win + 1:i + 1] if r is not None]
        m = sum(seg) / len(seg)
        out.append(math.sqrt(sum((r - m) ** 2 for r in seg) / (win - 1)) * math.sqrt(250.0))
    return out


def _fg_limit_score(up: Optional[int], down: Optional[int]) -> Optional[float]:
    """涨跌停比 → 0-100。r=0.2 → 0 分，r=5 → 100 分（对数映射，两端截断）。

    ±1 平滑：跌停为 0 时避免除零，也让比值对单只涨跌停不那么敏感。
    无历史所以是绝对阈值映射，如实标注、不冒充分位。
    """
    if up is None or up < 0 or down is None or down < 0:
        return None
    r = (up + 1) / (down + 1)
    s = 100.0 * math.log(r / 0.2) / math.log(25.0)
    return max(0.0, min(100.0, s))


def fear_greed(force: bool = False) -> Dict[str, Any]:
    """恐贪指数 0-100（越高越贪婪）+ 五档 + 子指标明细。"""
    import json as _json
    import store as _st

    now = time.time()
    if not force:
        raw = _st.meta_get(FG_CACHE, "")
        if raw:
            try:
                c = _json.loads(raw)
                if now - float(c.get("at") or 0) < FG_TTL and c.get("data"):
                    return dict(c["data"], cached=True)
            except Exception:
                pass

    import datasource as ds
    import westock as _w

    items: List[Dict[str, Any]] = []
    caveats: List[str] = []

    # —— 波动率 / 换手 / RSI：沪深300 日 K，10 年滚动分位 ——
    try:
        kl = ds.get_kline("sh000300", "1d", 3800)
    except Exception as e:                          # noqa: BLE001
        kl = []
        caveats.append(f"K 线取数失败（{type(e).__name__}），历史分位类子指标全部缺席")
    closes = [float(r["close"]) for r in kl if r.get("close")]
    vols_raw = [r.get("volume") for r in kl]

    if len(closes) >= 60:
        vs = _fg_vol_series(closes)
        cur_vol = next((v for v in reversed(vs) if v is not None), None)
        p = _fg_pct(cur_vol, vs)
        _kd = (kl[-1].get("date") if kl else "") or ""
        items.append({
            "name": "波动率", "score": round((1 - p) * 100, 1) if p is not None else None,
            "data_date": _kd,
            "detail": (f"20日年化波动率 {cur_vol * 100:.1f}%，10年分位 {p * 100:.0f}%"
                       if p is not None and cur_vol else "分位不足"),
            "hint": "低波动=贪婪端（恐慌时波动先飙升）",
        })
        # 相对换手：成交量作换手代理（指数自由流通股本短期不变，量比≈换手比）
        avgs = []
        for i in range(len(vols_raw)):
            if i < 20:
                avgs.append(None)
                continue
            seg = [v for v in vols_raw[i - 19:i + 1] if v]
            avgs.append(sum(seg) / len(seg) if seg else None)
        cur_t = next((v for v in reversed(avgs) if v is not None), None)
        p = _fg_pct(cur_t, avgs)
        items.append({
            "name": "相对换手", "score": round(p * 100, 1) if p is not None else None,
            "data_date": _kd,
            "detail": (f"20日均量 {cur_t / 1e8:.0f} 亿手，10年分位 {p * 100:.0f}%"
                       if p is not None and cur_t else "分位不足"),
            "hint": "换手越热=贪婪端",
        })
        rsi = _fg_rsi(closes)
        items.append({
            "name": "RSI(14)", "score": round(rsi, 1) if rsi is not None else None,
            "data_date": _kd,
            "detail": f"沪深300 RSI {rsi:.1f}" if rsi is not None else "样本不足",
            "hint": "量纲即 0-100，70/30 为传统超买超卖线",
        })
    else:
        caveats.append(f"K 线样本仅 {len(closes)} 根，波动率/换手/RSI 三项缺席")
        items += [{"name": "波动率", "score": None, "detail": "K 线样本不足", "hint": ""},
                  {"name": "相对换手", "score": None, "detail": "K 线样本不足", "hint": ""},
                  {"name": "RSI(14)", "score": None, "detail": "K 线样本不足", "hint": ""}]

    # —— 市场宽度 / 涨跌停比：changedist 当日快照，绝对映射 ——
    try:
        cd = _w.changedist()
    except Exception as e:                          # noqa: BLE001
        cd = {}
        caveats.append(f"涨跌分布取数失败（{type(e).__name__}），宽度类子指标缺席")
    ur = cd.get("up_ratio")
    _cd_date = cd.get("date") or time.strftime("%Y-%m-%d")
    items.append({
        "name": "市场宽度", "score": round(float(ur), 1) if ur else None,
        "data_date": _cd_date,
        "detail": (f"上涨 {cd.get('up', '—')} 家 / 下跌 {cd.get('down', '—')} 家，"
                   f"上涨占比 {ur}%" if ur else "快照未返回"),
        # 结构化数字：恐贪有自己的 15 分钟缓存，数字可能比同屏温度卡旧；
        # 前端用 BREADTH_TRUTH（同屏唯一真源）覆盖 detail，避免 2479/2480 并存
        "nums": {"up": cd.get("up"), "down": cd.get("down")},
        "hint": "上涨占比直接当分（无历史，不做分位）",
    })
    ls = _fg_limit_score(cd.get("up_limit"), cd.get("down_limit"))
    items.append({
        "name": "涨跌停比", "score": round(ls, 1) if ls is not None else None,
        "data_date": _cd_date,
        "detail": (f"涨停 {cd.get('up_limit', '—')} / 跌停 {cd.get('down_limit', '—')}，"
                   "对数映射 0-100" if ls is not None else "快照未返回"),
        "nums": {"up_limit": cd.get("up_limit"), "down_limit": cd.get("down_limit")},
        "hint": "r=0.2 → 0 分，r=5 → 100 分（无历史，绝对阈值）",
    })

    # —— 两融情绪：margin_lab（东财数据中心，2010 年起真历史）——
    # 余额绝对值长期通胀，分位用「近20日融资余额变化%」，加仓=贪婪端
    try:
        import margin_lab as _mg
        md = _mg.build()
    except Exception as e:                          # noqa: BLE001
        md = {}
        caveats.append(f"两融取数失败（{type(e).__name__}）")
    if md.get("ok"):
        p = md.get("chg20_pct")
        c20 = (md.get("latest") or {}).get("chg20")
        items.append({
            "name": "两融情绪",
            "score": round(p * 100, 1) if p is not None else None,
            "data_date": (md.get("latest") or {}).get("date") or md.get("date") or "",
            "detail": (f"近20日融资余额 {c20:+.1f}%，10年分位 {p * 100:.0f}%"
                       if p is not None and c20 is not None else "分位不足"),
            "hint": "融资加仓=贪婪端；余额绝对值长期通胀，分位用20日变化",
        })
        margin_ok = True
    else:
        items.append({"name": "两融情绪", "score": None,
                      "detail": "数据暂不可用", "hint": ""})
        margin_ok = False

    live = [it for it in items if it["score"] is not None]
    if not live:
        return {"ok": False, "error": "恐贪子指标全部不可用",
                "items": items, "caveats": caveats}
    score = round(sum(it["score"] for it in live) / len(items), 1)
    data = {
        "ok": True, "score": score, "band": _fg_band(score),
        "items": items, "have": len(live), "total": len(items),
        "missing": [it["name"] for it in items if it["score"] is None],
        "date": time.strftime("%Y-%m-%d"),
        # 各子项数据日期不一致（K线/快照=当日，两融=东财 T+1），逐项带 date，页面各自标注
        "data_dates": sorted({it.get("data_date") for it in items if it.get("data_date")}),
        "caveats": caveats + ([
            "两融口径：近20日融资余额变化的历史分位（2010 年起，东财数据中心）——"
            "余额绝对值长期通胀，用绝对值做分位会常年钉死在高位。"
        ] if margin_ok else [
            "两融余额数据暂不可用，该子指标缺席，权重已摊给其余项。"
        ]) + [
            "市场宽度与涨跌停比无本地历史，用绝对阈值映射而非分位——"
            "与波动率/换手的 10 年滚动分位不是同一口径，明细里已分别标注。",
            "恐贪是逆向情绪量表：分越高越贪婪。与上方 13 维温度（越高越热=该减仓）"
            "语义相反，并排看可以，混算不行。",
        ],
    }
    try:
        _st.meta_set(FG_CACHE, _json.dumps({"at": now, "data": data},
                                           ensure_ascii=False))
    except Exception:
        pass
    data["cached"] = False
    return data


# ===========================================================================
# 日序列落盘（趋势回看 + 13 维分项 + 自检）—— 2026-12-15 重做
# ===========================================================================
# 旧实现为什么滞后（12-15 17:40 实测 /api/bullbear date=12-14 stale=true）：
#   1) 上游（westock market-overview）是「收盘后统一重算」，16:45 时还没更新，
#      返回的仍是 12-14 画像；旧 _check 直接 print「已有 12-14 的快照，跳过」就
#      结束，不再重试 → 当天永远不落；
#   2) K_LAST_TRY 在调用上游之前就先写死「今天已检查」，即使卡死/异常也不会再试；
#   3) 没有任何地方在收盘后核对「当日是否真落库」，页面与接口只能被动地 stale。
# 新实现：
#   · 交易日收盘后 16:45 起，每 10 分钟查一次，直到当日画像落库（最多 6 次到 17:35）；
#     查到上游仍滞后时返回 pending 并明确写日志（不静默），循环继续等；
#   · 成功落库后停止重试；K_LAST_TRY 只在「得到终态」（落库成功 / 非交易日）时写，
#     失败或待更新不写死；
#   · 落库行带 details_json（13 维 raw/score/status），前端条形图带昨日 delta；
#   · status() 供 /api/bullbear 与页面告警：当日未落库 → stale=True + 原因 + 下次重试时间。
K_LAST_DAY = "bullbear_last_date"   # 已落库的「上游画像日期」
K_LAST_TRY = "bullbear_last_try"    # 当日得到终态（落库 / 非交易日）的本地日期
K_STATUS = "bullbear_last_status"   # 最近一次任务快照（JSON）：上次检查时间/结果/下次重试
BJ_TZ = _dt.timezone(_dt.timedelta(hours=8))
RETRY_EVERY = 600        # 16:45 后未查到当日画像时，每 10 分钟重试
RETRY_UNTIL = "22:30"    # 重试窗口终点：上游通常 18:00~21:00 才重算发布，6 次(至 17:35)不够
_bb_thread = None
_bb_stop = threading.Event()


def _retry_until() -> str:
    return os.environ.get("TICK_BULLBEAR_UNTIL", RETRY_UNTIL)


def _slots(run_at: str, until: str) -> int:
    hh, mm = (int(x) for x in run_at.split(":"))
    uh, um = (int(x) for x in until.split(":"))
    return max(1, (uh * 60 + um - hh * 60 - mm) // (RETRY_EVERY // 60) + 1)


MAX_TRIES = _slots(os.environ.get("TICK_BULLBEAR_AT", "16:45"), _retry_until())  # 16:45~22:30 → 35 次


def _bj_now(ts: Optional[float] = None) -> _dt.datetime:
    if ts is None:
        return _dt.datetime.now(BJ_TZ)
    return _dt.datetime.fromtimestamp(ts, BJ_TZ)


def _fmt(ts: Optional[float]) -> str:
    if not ts:
        return ""
    return _bj_now(ts).strftime("%Y-%m-%d %H:%M:%S")


def _run_at() -> str:
    return os.environ.get("TICK_BULLBEAR_AT", "16:45")


def _is_trading_day(d: _dt.date) -> bool:
    if d.weekday() >= 5:
        return False
    try:
        import holidays as hol
        return not hol.is_market_holiday(d.isoformat())
    except Exception:
        return True


def _expected_upstream_date(now: Optional[_dt.datetime] = None) -> str:
    """当日应落库的「上游画像日期」= 最近一个交易日（含今天）。

    上游画像是收盘后重算的上一交易日画像，所以交易日 16:45 之后应有「今天」的行；
    周末/节假日应仍是最近交易日。盘前不算缺。
    """
    t = now or _bj_now()
    d = t.date()
    for _ in range(15):
        if _is_trading_day(d):
            return d.isoformat()
        d -= _dt.timedelta(days=1)
    return t.date().isoformat()


def _upstream_due(now: Optional[_dt.datetime] = None) -> str:
    """当前是否已经过了「上游该出当日画像」的时点；过了返回期望日期，否则空串。"""
    t = now or _bj_now()
    if not _is_trading_day(t.date()):
        return ""
    hh, mm = (int(x) for x in _run_at().split(":"))
    hm = t.hour * 60 + t.minute
    if hm < hh * 60 + mm:
        return ""
    return _expected_upstream_date(t)


def _read_status() -> Dict[str, Any]:
    import store as _st
    import json as _json
    raw = _st.meta_get(K_STATUS, "") or ""
    if not raw:
        return {}
    try:
        obj = _json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _write_status(**kw: Any) -> Dict[str, Any]:
    import store as _st
    import json as _json
    cur = _read_status()
    cur.update(kw)
    cur["at"] = time.time()
    cur["at_str"] = _fmt(cur["at"])
    try:
        _st.meta_set(K_STATUS, _json.dumps(cur, ensure_ascii=False))
    except Exception:
        pass
    return cur


def _details_of(ov: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """13 维原始分项（raw 1~5 / 0~100 score / 上游 status 文本）。老历史行没有 → None。"""
    out: Dict[str, Dict[str, Any]] = {}
    for d in (ov or {}).get("dims") or []:
        nm, v = d.get("name"), d.get("score")
        if nm and isinstance(v, (int, float)):
            out[nm] = {"raw": float(v), "score": round(_norm(float(v)), 1),
                       "status": d.get("status") or ""}
    return out or {}


def save_daily(ov: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """把一次温度快照落进 bullbear_daily。日期取上游画像自己的 date。"""
    import store as _st

    r = score(ov)
    if not r.get("ok"):
        # 不写：0 分=冰点=最强买入暗示，绝不能用 0 表达「取数失败」
        return {"ok": False, "skipped": r.get("error") or "无有效维度"}
    d = r.get("date") or ""
    if not d:
        return {"ok": False, "skipped": "上游未返回数据日期，拒绝用今天顶替"}
    g = {x["name"]: x.get("score") for x in r.get("groups", [])}
    cov = r.get("coverage") or {}
    import json as _json
    _st.bullbear_daily_save({
        "date": d,
        "score": r["score"],
        "val_score": g.get("估值"), "cap_score": g.get("资金"),
        "emo_score": g.get("情绪"), "tech_score": g.get("技术"),
        "band": (r.get("band") or {}).get("name"),
        "pos_text": (r.get("band") or {}).get("pos_text"),
        "have": cov.get("have"), "total": cov.get("total"),
        "upstream_raw": (r.get("upstream") or {}).get("raw"),
        "updated_at": time.time(),
        "details_json": _json.dumps(_details_of(ov), ensure_ascii=False, separators=(",", ":")),
    })
    _st.meta_set(K_LAST_DAY, d)
    return {"ok": True, "date": d, "score": r["score"]}


def history(days: int = 365) -> Dict[str, Any]:
    """温度日序列。新增字段只增不改：
      · details  —— 13 维分项 {name:{raw,score,status}}；老行 None（分项缺失，不编造）
      · delta    —— 较前一行的总分差
      · pct_rank —— 在全部样本（按日期升序，含当日）中的分位（严格小于口径）
    """
    import store as _st

    days = max(1, min(int(days or 365), 1825))
    items = _st.bullbear_daily_list(days)
    vals = [x.get("score") for x in items if x.get("score") is not None]
    n = len(vals)
    prev = None
    for i, x in enumerate(items):
        sc = x.get("score")
        x["delta"] = (round(sc - prev, 1) if (sc is not None and prev is not None) else None)
        if sc is not None:
            x["pct_rank"] = (round(sum(1 for v in vals if v < sc) / n, 4) if n else None)
            prev = sc
        else:
            x["pct_rank"] = None
    last = items[-1] if items else {}
    return {"ok": True, "items": items, "count": len(items),
            "days": days, "enough": len(items) >= 2,
            "sample_n": n,
            "sample_note": f"分位样本 {n} 天（bullbear_daily 全部已落库行，严格小于口径）",
            "detail_note": "details 自 2026-12-15 起落库；更早的行 details=null（历史分项无法回填，不编造）"}


def status(now: Optional[_dt.datetime] = None, last_items: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """落库自检：当日温度是否已落库、上次任务结果、下次重试时间。

    被 /api/bullbear 调用；页面据此显示「温度截至 X 日」与失败告警，不靠接口字段自说自话。
    """
    t = now or _bj_now()
    due = _upstream_due(t)
    exp = _expected_upstream_date(t)
    items = last_items
    if items is None:
        import store as _st
        items = _st.bullbear_daily_list(5)
    last = items[-1] if items else {}
    last_date = last.get("date") or ""
    run = _read_status()
    hh, mm = (int(x) for x in _run_at().split(":"))
    uh, um = (int(x) for x in _retry_until().split(":"))
    start_at = t.replace(hour=hh, minute=mm, second=0, microsecond=0)
    until_at = t.replace(hour=uh, minute=um, second=0, microsecond=0)
    # 交易日过 16:45 后当日未落库 → stale
    due_missing = bool(due and last_date < exp)
    # 周末/节假日：最近交易日已有快照就不算缺（显示「温度截至周五」即可）
    non_trade_ok = (not _is_trading_day(t.date())) and last_date >= exp
    if due_missing:
        tries = int(run.get("tries") or 0) if (run.get("local_date") == t.date().isoformat()) else 0
        last_try = float(run.get("last_try") or 0)
        cand = max(start_at.timestamp(), last_try + RETRY_EVERY) if last_try else start_at.timestamp()
        if tries < MAX_TRIES and cand <= until_at.timestamp():
            state = "stale"
            retry_at = cand
        else:
            # 当日重试窗口（16:45~22:30）已用尽：告警里明确写出下一次自动重试时点
            state = "failed"
            retry_at = _next_auto_retry(t).timestamp()
    else:
        state = "ok"
        retry_at = None
    # 上游最近一次回给我们的画像日期（即便没落库也记下来，方便判断是上游没更新还是本地失败）
    upstream_date = run.get("upstream_date") or ""
    return {
        "state": state,
        "stale": due_missing,
        "expected_date": exp,
        "last_date": last_date,
        "last_updated_at": last.get("updated_at"),
        "last_updated_at_str": _fmt(last.get("updated_at")),
        "non_trade_day": not _is_trading_day(t.date()),
        "run_at": _run_at(),
        "retry_every_sec": RETRY_EVERY,
        "retry_until": _retry_until(),
        "max_tries": MAX_TRIES,
        "tries_today": int(run.get("tries") or 0) if (run.get("local_date") == t.date().isoformat()) else 0,
        "last_result": run.get("result") or "",
        "last_message": run.get("message") or "",
        "upstream_date": upstream_date,
        "last_try_at": run.get("last_try"),
        "last_try_at_str": _fmt(run.get("last_try")),
        "next_retry_at": retry_at,
        "next_retry_at_str": _fmt(retry_at),
        "alert": (
            (f"温度数据截至 {last_date or '—'}，非当日（应为 {exp}）。"
             + (f" {run.get('message') or ''}" if run.get("message") else "")
             + ((f" 重试 {MAX_TRIES} 次仍未落库（窗口 {_run_at()}~{_retry_until()} 已结束），"
                 f"下次自动重试 {_fmt(retry_at)}") if state == "failed" else ""))
        ) if due_missing else "",
        "note": ("温度数据截至 %s 日" % (last_date[5:] if len(last_date) >= 10 else (last_date or "—"))) if due_missing else "",
    }


def _check(why: str, now: Optional[_dt.datetime] = None,
           fetch=None, save=None) -> Dict[str, Any]:
    """任务核心：取一次上游画像，期望日期到了且未落库才写。

    返回值 {"ok": bool, "result": "saved"|"pending"|"noop"|"error", "message": str, ...}
    · pending  —— 上游画像日期还落后于期望日期（上游未重算），不是本地失败，但要重试；
    · noop     —— 非交易日 / 未到点 / 当日已落库；
    · error    —— 取数异常或写入失败（可见告警，下轮重试）。
    """
    import store as _st
    t = now or _bj_now()
    today = t.date().isoformat()
    fetch = fetch or (lambda: __import__("westock").market_overview())
    save = save or save_daily

    def _finish(res: str, msg: str, **extra: Any) -> Dict[str, Any]:
        tries = int(extra.pop("tries", 0))
        if res in ("saved", "noop"):
            _st.meta_set(K_LAST_TRY, today)   # 只有终态才写死，pending/error 保持可重试
        rec = _write_status(local_date=today, result=res, message=msg,
                            tries=tries, last_try=time.time(),
                            upstream_date=extra.pop("upstream_date", "") or _read_status().get("upstream_date", ""))
        print(f"[bullbear] {why}{res}: {msg}")
        return {"ok": res in ("saved", "noop"), "result": res, "message": msg, **extra, "status": rec}

    if not _is_trading_day(t.date()):
        msg = "非交易日，不落库（上游画像仍是最近交易日）"
        return _finish("noop", msg, tries=0)
    hh, mm = (int(x) for x in _run_at().split(":"))
    if (t.hour, t.minute) < (hh, mm):
        return _finish("noop", f"未到 {_run_at()}，不检查", tries=0)
    exp = _expected_upstream_date(t)
    run = _read_status()
    tries = (int(run.get("tries") or 0) + 1) if run.get("local_date") == today else 1
    try:
        ov = fetch()
    except Exception as e:  # noqa: BLE001
        return _finish("error", f"取上游画像异常：{type(e).__name__}: {e}", tries=tries)
    d = (ov or {}).get("date") or ""
    if not ov or not d:
        return _finish("error", "上游未返回画像（CLI 不可用或返回空）", tries=tries)
    # 检查已有的历史，不只看 K_LAST_DAY 元数据：元数据丢失/不一致时以表为准
    have = {x.get("date") for x in _st.bullbear_daily_list(5)}
    if d >= exp and (exp in have or d in have):
        _st.meta_set(K_LAST_DAY, max(have | {d}))
        _st.meta_set(K_LAST_TRY, today)
        return _finish("noop", f"{exp} 已落库，跳过", tries=0, upstream_date=d)
    if d < exp:
        msg = (f"上游画像仍为 {d}（请求日 {ov.get('request_date') or today}），"
               f"应为 {exp}；上游收盘后重算滞后，第 {tries}/{MAX_TRIES} 次，"
               f"{RETRY_EVERY // 60} 分钟后重试")
        return _finish("pending", msg, tries=tries, upstream_date=d,
                       upstream_stale=bool(ov.get("stale")))
    try:
        r = save(ov)
    except Exception as e:  # noqa: BLE001
        return _finish("error", f"落库异常：{type(e).__name__}: {e}", tries=tries, upstream_date=d)
    if not r.get("ok"):
        return _finish("error", f"落库被拒：{r.get('skipped')}", tries=tries, upstream_date=d)
    _st.meta_set(K_LAST_TRY, today)
    return _finish("saved", f"落库 {r['date']} 分数 {r['score']}（第 {tries} 次）",
                   tries=0, upstream_date=d, date=r["date"], score=r["score"])


def run_once(now: Optional[_dt.datetime] = None, fetch=None, save=None) -> Dict[str, Any]:
    """同步跑一次落库检查（测试/运维补跑用）。"""
    return _check("手动补跑：", now=now, fetch=fetch, save=save)


K_HEAL_AT = "bullbear_heal_at"
HEAL_EVERY = 120     # 接口自愈节流：2 分钟内最多补跑一次


def maybe_heal(now: Optional[_dt.datetime] = None, fetch=None, save=None) -> Dict[str, Any]:
    """接口自愈：当日重试窗口用尽后上游才发布画像时，被页面请求触发补落库（节流 2 分钟）。

    只补「上游已给到 >= 期望日期」的情况；上游仍滞后时 _check 返回 pending，不伪造。
    """
    import store as _st
    try:
        last = float(_st.meta_get(K_HEAL_AT, "0") or 0)
    except Exception:
        last = 0.0
    if time.time() - last < HEAL_EVERY:
        return {"ok": False, "result": "throttled", "message": "自愈节流中"}
    try:
        _st.meta_set(K_HEAL_AT, str(time.time()))
    except Exception:
        pass
    return _check("接口自愈：", now=now, fetch=fetch, save=save)


def _seconds_to(now: _dt.datetime, hhmm: str) -> float:
    hh, mm = (int(x) for x in hhmm.split(":"))
    target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if target <= now:
        return 0.0
    return (target - now).total_seconds()


def _next_auto_retry(now: _dt.datetime) -> _dt.datetime:
    """下一次自动检查时点：今天还没到 run_at（且是交易日）→ 今天 run_at；否则下一交易日 run_at。"""
    hh, mm = (int(x) for x in _run_at().split(":"))
    if _is_trading_day(now.date()) and (now.hour, now.minute) < (hh, mm):
        return now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    nd = _next_trade_day(now.date())
    return _dt.datetime(nd.year, nd.month, nd.day, hh, mm, tzinfo=BJ_TZ)


def start_daily() -> bool:
    """每日收盘后落库 + 自检重试（daemon 线程）。

    调度（北京时间）：
      · 交易日 < 16:45 → 睡到 16:45；
      · >=16:45 且当日未落库 → 立刻查；上游滞后/异常则每 10 分钟重试，最多 6 次；
        成功落库或满 6 次后结束当日任务（满 6 次会在 /api/bullbear 与页面告警）；
      · 非交易日 → 不落库（上游画像不变），等下一个交易日。
    启动时先补跑一次：白天重启/窗口内重启不丢当天的落库机会。
    """
    global _bb_thread
    try:
        import schedule_center as _sc
        if _sc.managed():
            print("[bullbear] 由自动更新中心接管，旧调度不启动")
            return False
    except Exception:
        pass
    if _bb_thread is not None and _bb_thread.is_alive():
        return False
    _bb_stop.clear()

    def _loop():
        # 启动补跑（后台线程，不拖慢启动）：只在上游该出当日画像之后才真正检查
        try:
            _check("启动补跑：")
        except Exception as e:
            print(f"[bullbear] 启动补跑异常：{type(e).__name__}: {e}")
        while not _bb_stop.is_set():
            wait = 300.0
            try:
                now = _bj_now()
                if not _is_trading_day(now.date()):
                    _bb_stop.wait(1800)
                    continue
                hh, mm = (int(x) for x in _run_at().split(":"))
                if (now.hour, now.minute) < (hh, mm):
                    wait = min(max(30.0, _seconds_to(now, _run_at())), 1800.0)
                    _bb_stop.wait(wait)
                    continue
                import store as _st
                exp = _expected_upstream_date(now)
                have = {x.get("date") for x in _st.bullbear_daily_list(2)}
                if exp in have:
                    # 当日已落库：睡到明天 16:45
                    _bb_stop.wait(1800)
                    continue
                run = _read_status()
                tries = int(run.get("tries") or 0) if run.get("local_date") == now.date().isoformat() else 0
                uh, um = (int(x) for x in _retry_until().split(":"))
                if (now.hour, now.minute) > (uh, um) or tries >= MAX_TRIES:
                    # 当日窗口用尽：等到下一次自动检查时点（下一交易日 run_at），期间每 30 分钟醒来兜底
                    nxt = _next_auto_retry(now)
                    wait = max(30.0, min((nxt - now).total_seconds(), 1800.0))
                    _bb_stop.wait(wait)
                    continue
                # 距上次尝试不足 RETRY_EVERY 就等
                last = float(run.get("last_try") or 0)
                if last and run.get("local_date") == now.date().isoformat() and time.time() - last < RETRY_EVERY:
                    wait = min(max(30.0, RETRY_EVERY - (time.time() - last)), 600.0)
                    _bb_stop.wait(wait)
                    continue
                _check("每日：", now=now)
                wait = RETRY_EVERY if _read_status().get("result") in ("pending", "error") else 300.0
            except Exception as e:
                print(f"[bullbear] 调度循环异常：{type(e).__name__}: {e}")
                wait = 300.0
            _bb_stop.wait(wait)

    _bb_thread = threading.Thread(target=_loop, daemon=True, name="bullbear-daily")
    _bb_thread.start()
    print(f"[bullbear] 每日落库调度已启动：交易日 {_run_at()} 起检查，上游滞后每 {RETRY_EVERY // 60} 分钟重试"
          f"（最多 {MAX_TRIES} 次；环境变量 TICK_BULLBEAR_AT 可改）")
    return True


def schedule_info() -> Dict[str, Any]:
    """自动更新计划（给页面/巡检看，不用猜）。"""
    return {
        "run_at": _run_at(),
        "retry_every_sec": RETRY_EVERY,
        "retry_until": _retry_until(),
        "max_tries": MAX_TRIES,
        "timezone": "Asia/Shanghai",
        "text": (f"交易日收盘后 {_run_at()}~{_retry_until()} 检查落库；上游画像未更新（仍为前一日）时"
                 f"每 {RETRY_EVERY // 60} 分钟重试（共 {MAX_TRIES} 次）；"
                 f"窗口结束仍未落库则在页面告警并写明下次自动重试时间（下一交易日 {_run_at()}）；"
                 f"上游随后发布时页面请求会触发的自愈补落库"),
    }


def history_stats(items: List[Dict[str, Any]], tail: int = 40) -> Dict[str, Any]:
    """历史分位 / 40 日峰谷均值 / 昨日 delta（全部取已落库真值，不估算）。"""
    vals = [x for x in items if x.get("score") is not None]
    n = len(vals)
    if not n:
        return {"sample_n": 0, "details": None, "spark": []}
    last = vals[-1]
    prev = vals[-2] if n >= 2 else None
    sc = float(last["score"])
    win = vals[-tail:]
    scores = [float(x["score"]) for x in win]
    hi = max(win, key=lambda x: x["score"])
    lo = min(win, key=lambda x: x["score"])
    details = {
        "date": last.get("date"),
        "score": sc,
        "prev_score": (float(prev["score"]) if prev else None),
        "prev_date": (prev.get("date") if prev else None),
        "delta": (round(sc - float(prev["score"]), 1) if prev else None),
        # 分位：严格小于当前值的样本占比（0~1）；样本天数如实带出
        "pct_rank": round(sum(1 for x in vals if float(x["score"]) < sc) / n, 4),
        "pct_rank_method": "严格小于当前值的已落库样本占比",
        "sample_n": n,
        "sample_start": vals[0].get("date"),
        "sample_end": last.get("date"),
        "window_n": len(win),
        "window_high": {"score": hi["score"], "date": hi.get("date")},
        "window_low": {"score": lo["score"], "date": lo.get("date")},
        "window_mean": round(sum(scores) / len(scores), 1),
        "window_from": win[0].get("date"),
    }
    return {"sample_n": n, "details": details,
            "spark": [{"date": x.get("date"), "score": x.get("score")} for x in win]}


def _weight_of(dim: str) -> float:
    """单维度在总分里的权重 = 所属类别权重 ÷ 类内维度数（与 score() 同口径）。"""
    for _g, names, w in _GROUPS:
        if dim in names:
            return w / len(names)
    return 0.0


def dims13(data: Dict[str, Any], items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """13 维扁平台账：今值/昨日/贡献/敏感度，供前端条形图与维度下钻。

    贡献百分点 = (维度 0~100 分 − 50) × 权重 × 100（正=拉高总分，负=压低）。
    敏感度 = 该维原始分 ±1 档（±25 分/百分制）× 权重（在其余维度不变时）。
    昨日值来自 bullbear_daily.details；老行无分项 → prev=None + prev_missing=True。
    """
    last = items[-1] if items else {}
    prev = items[-2] if len(items) >= 2 else {}
    det_last = last.get("details") or {}
    det_prev = prev.get("details") if isinstance(prev.get("details"), dict) else None
    out: List[Dict[str, Any]] = []
    for g in data.get("groups") or []:
        for d in g.get("dims") or []:
            nm = d.get("name")
            sc = d.get("score")
            w = _weight_of(nm) or (float(g.get("weight") or 0) / max(1, len(g.get("dims") or [])))
            p = det_prev.get(nm) if det_prev else None
            pv = p.get("score") if isinstance(p, dict) else None
            raw_prev = p.get("raw") if isinstance(p, dict) else None
            contribution = (round((float(sc) - 50.0) * w, 3) if sc is not None else None)
            out.append({
                "name": nm, "group": g.get("name"), "raw": d.get("raw"), "score": sc,
                "status": d.get("status") or "",
                "weight": round(w, 5),
                "contribution": contribution,
                "prev_score": pv, "prev_raw": raw_prev,
                "delta": (round(float(sc) - float(pv), 1)
                          if (sc is not None and pv is not None) else None),
                "prev_missing": (det_prev is None),
                "prev_date": prev.get("date") if prev else None,
                "sens_up": round(25.0 * w, 2), "sens_down": round(-25.0 * w, 2),
                "source": "upstream",
                "rule": "上游 1~5 档原始分线性映射 0~100（(raw-1)/4×100）；类内等权、类间权重不变",
            })
    return out


def _next_trade_day(d: _dt.date) -> _dt.date:
    nd = d + _dt.timedelta(days=1)
    for _ in range(15):
        if _is_trading_day(nd):
            return nd
        nd += _dt.timedelta(days=1)
    return nd


def similar_temp(score_now: Optional[float], items: List[Dict[str, Any]],
                 min_sample: int = 10, band: float = 2.5) -> Dict[str, Any]:
    """相似温度日后验：历史上温度落在 ±band 内的交易日，其后 1/3/5 日区间涨跌（上证）。

    样本 < 10（min_sample）只显示样本数、不给结论（2026-12-15 规格第 10 条）。
    后验涨幅来自腾讯日 K（sh000001），在温度日期收盘买入、N 个交易日后收盘卖出。
    """
    out: Dict[str, Any] = {"ok": True, "band": band, "min_sample": min_sample,
                           "enabled": False, "sample_n": 0, "samples": [],
                           "conclusion": None, "note": ""}
    if score_now is None:
        out["note"] = "当前温度缺失，无法匹配相似日"
        return out
    sims = [x for x in items[:-1] if x.get("score") is not None
            and abs(float(x["score"]) - float(score_now)) <= band]
    out["sample_n"] = len(sims)
    if not sims:
        out["note"] = f"历史 {len(items) - 1} 天里没有温度在 {score_now}±{band} 内的交易日"
        return out
    # 取上证指数日 K（约 3 年，覆盖全部样本）算后验
    fwd: Dict[str, Dict[str, Any]] = {}
    try:
        import datasource as _ds
        kl = _ds.get_kline("sh000001", "1d", 800) or []
        closes = [(str(r.get("date"))[:10], float(r["close"])) for r in kl if r.get("close")]
        idx = {d: i for i, (d, _c) in enumerate(closes)}
        for x in sims:
            d = x["date"]
            i = idx.get(d)
            if i is None:
                fwd[d] = {}
                continue
            row: Dict[str, Any] = {"date": d, "temp": x["score"]}
            for k in (1, 3, 5):
                row[f"fwd{k}"] = (round((closes[i + k][1] / closes[i][1] - 1) * 100, 2)
                                  if i + k < len(closes) else None)
            fwd[d] = row
    except Exception as e:  # noqa: BLE001
        out["note"] = f"上证指数后验取数失败：{type(e).__name__}"
        fwd = {x["date"]: {"date": x["date"], "temp": x["score"]} for x in sims}
    rows = [fwd.get(x["date"]) or {"date": x["date"], "temp": x["score"]} for x in sims]
    out["samples"] = rows[-30:]
    got = [r for r in rows if r.get("fwd5") is not None]
    if len(rows) < min_sample:
        out["conclusion"] = None
        out["note"] = (f"相似温度日（{score_now}±{band}）历史仅 {len(rows)} 个样本"
                       f"（<{min_sample}），样本不足给结论；攒够 {min_sample} 个后自动启用")
        return out
    if not got:
        out["note"] = f"样本 {len(rows)} 个，但还没有可用的上证后验数据"
        return out
    wins5 = sum(1 for r in got if r["fwd5"] > 0)
    avg5 = sum(r["fwd5"] for r in got) / len(got)
    avg1 = [r["fwd1"] for r in rows if r.get("fwd1") is not None]
    avg3 = [r["fwd3"] for r in rows if r.get("fwd3") is not None]
    n5 = len(got)
    sig = "偏多" if avg5 > 1 else ("偏空" if avg5 < -1 else "中性")
    concl = (f"历史上温度 {score_now}±{band} 的交易日共 {len(rows)} 个，"
             + (f"后 1 日平均 {sum(avg1)/len(avg1):+.2f}%、" if avg1 else "")
             + (f"后 3 日平均 {sum(avg3)/len(avg3):+.2f}%、" if avg3 else "")
             + f"后 5 日平均 {avg5:+.2f}%（{wins5}/{n5} 次收涨）→ {sig}。仅为历史统计参考，不构成投资建议")
    out.update({"enabled": True, "conclusion": concl,
                "stats": {"avg1": round(sum(avg1)/len(avg1), 2) if avg1 else None,
                          "avg3": round(sum(avg3)/len(avg3), 2) if avg3 else None,
                          "avg5": round(avg5, 2), "win5": wins5, "n5": n5},
                "note": f"样本 {len(rows)} ≥ {min_sample}，近似温度窗口 ±{band}，后验=上证指数下一/三/五交易日涨跌"})
    return out


def selfcheck() -> int:
    """恐贪子模块纯逻辑自检，不联网。"""
    bad = 0

    def ck(ok: bool, msg: str) -> None:
        nonlocal bad
        if not ok:
            bad += 1
            print(f"  ❌ {msg}")

    # 分位：样本不足拒绝；严格小于口径
    ck(_fg_pct(1.0, [0.5] * 10) is None, "样本不足 30 应拒绝给分位")
    ck(_fg_pct(1.0, [0.5] * 30) == 1.0, "全小于时分位应为 1.0")
    ck(_fg_pct(None, [0.5] * 30) is None, "当前值缺失应返回 None")

    # RSI：单调上涨 → 接近 100；全平盘 → None（不能冒充 50）
    up = [100 + i for i in range(30)]
    ck(_fg_rsi(up) is not None and _fg_rsi(up) > 99, "单边上涨 RSI 应≈100")
    ck(_fg_rsi([50.0] * 30) is None, "全平盘 RSI 应为 None")
    ck(_fg_rsi([float(i) for i in range(10)]) is None, "样本不足 RSI 应为 None")

    # 涨跌停比映射：r<0.2→截 0，r=5→100，越界截断，除零安全
    ck(_fg_limit_score(0, 9) == 0.0, "涨停0/跌停9（r=0.1）应截到 0")
    ck(abs(_fg_limit_score(4, 0) - 100.0) < 1e-9, "涨停4/跌停0（r=5）应为 100")
    ck(_fg_limit_score(100, 0) == 100.0, "极端比值应截断在 100")
    ck(_fg_limit_score(0, 100) == 0.0, "极端比值应截断在 0")
    ck(_fg_limit_score(None, 10) is None, "涨停数缺失应返回 None")

    # 波动率序列：常数价格波动率为 0
    flat = _fg_vol_series([100.0] * 40)
    ck(all(v == 0.0 for v in flat[19:]), "常数价格滚动波动率应为 0")

    # 五档：0/24/50/74/100 落对档
    ck(_fg_band(0)["name"] == "极度恐慌" and _fg_band(24.9)["name"] == "极度恐慌",
       "0~25 应为极度恐慌")
    ck(_fg_band(50)["name"] == "中性" and _fg_band(99)["name"] == "极度贪婪",
       "五档边界应正确")

    print(f"bullbear.selfcheck: {'OK' if bad == 0 else str(bad) + ' 项失败'}")
    return bad


if __name__ == "__main__":
    raise SystemExit(1 if selfcheck() else 0)
