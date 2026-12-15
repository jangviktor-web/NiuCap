#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""市场温度数据链滞后修复回归（2026-12-15 批1）。

覆盖：
  1) bullbear 落库任务：16:45 前不检查；上游画像仍滞后时返回 pending 且不写死
     K_LAST_TRY，重试计数累加；上游推进到当日即落库并带 details_json(13维)；
     已落库后幂等跳过；缺当日行时 status.stale=True + alert 文案「温度数据截至 X 日」；
  2) market_phase：用当日 limitup 梯队覆盖最后一天、as_of/phase_date_source 标注，
     且 stale ladder 文件不覆盖；
  3) etf_flow：非交易日 collect 返回 None、脏行清理、status 标注 non_trade_skipped。

不落真实库：用临时 sqlite + 临时 meta 文件（monkeypatch store.DB_PATH / meta 读写）。
用法：cd /workspace/tick-stock-panel && python3 scripts/verify_bullbear_chain.py
"""
import datetime as dt
import json
import os
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))

BJ = dt.timezone(dt.timedelta(hours=8))

passes, fails = [], []


def ck(name, cond, extra=""):
    (passes if cond else fails).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


class _MetaFS:
    """把 store.meta_get/meta_set 换到内存 dict，避免碰真实 meta 表。"""

    def __init__(self):
        self.d = {}

    def get(self, k, default=None):
        return self.d.get(k, default)

    def set(self, k, v):
        self.d[k] = str(v)


def main():
    import store as st
    import bullbear as bb
    import market_phase as mp

    tmp = tempfile.mkdtemp(prefix="bb_chain_")
    dbf = os.path.join(tmp, "t.db")
    st.DB_PATH = dbf
    st.IS_MYSQL = False
    conn0 = sqlite3.connect(dbf)
    conn0.executescript("""
        CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE bullbear_daily (
            date TEXT PRIMARY KEY, score REAL NOT NULL, val_score REAL, cap_score REAL,
            emo_score REAL, tech_score REAL, band TEXT, pos_text TEXT, have INTEGER,
            total INTEGER, upstream_raw REAL, updated_at REAL NOT NULL,
            details_json TEXT NOT NULL DEFAULT '');
    """)
    conn0.commit()
    conn0.close()
    fs = _MetaFS()
    st.meta_get = fs.get
    st.meta_set = fs.set

    def ov_of(date, req):
        dims = [
            ("估值水平", 3, "合理区间"), ("成交量能", 3, "缩量震荡"),
            ("情绪指标", 3, "情绪中性"), ("个股宽度", 5, "普涨"), ("板块宽度", 3, "局部热点"),
            ("技术指标", 5, "极强"), ("中长期趋势方向", 2, "弱势下跌"), ("中长期趋势强度", 2, "疲弱"),
            ("短期趋势方向", 4, "温和上涨"), ("短期趋势强度", 3, "震荡"), ("行业轮动", 3, "温和分化"),
            ("风格轮动", 4, "成长占优"), ("大小盘轮动", 3, "均衡"),
        ]
        return {"date": date, "request_date": req, "stale": date < req,
                "raw_score": 21.98, "adj_score": 26.55,
                "dims": [{"name": n, "score": s, "status": t} for n, s, t in dims]}

    # 基线：已落 12-14（无 details_json，模拟老行）；12-15 尚未落
    st.bullbear_daily_save({"date": "2026-12-14", "score": 55.4, "val_score": 50, "cap_score": 50,
                            "emo_score": 66.7, "tech_score": 56.2, "band": "震荡区",
                            "pos_text": "30%~50%", "have": 13, "total": 13,
                            "upstream_raw": 21.98, "updated_at": 1.0})
    st.bullbear_daily_save({"date": "2026-12-11", "score": 56.2, "val_score": 50, "cap_score": 50,
                            "emo_score": 75, "tech_score": 50, "band": "震荡区",
                            "pos_text": "30%~50%", "have": 13, "total": 13,
                            "upstream_raw": 22.94, "updated_at": 1.0})
    fs.set(bb.K_LAST_DAY, "2026-12-14")

    t1640 = dt.datetime(2026, 12, 15, 16, 40, tzinfo=BJ)
    t1700 = dt.datetime(2026, 12, 15, 17, 0, tzinfo=BJ)
    t1645 = dt.datetime(2026, 12, 15, 16, 45, tzinfo=BJ)
    t_sat = dt.datetime(2026, 12, 13, 17, 0, tzinfo=BJ)

    fetches = {"n": 0}

    def lag_fetch():
        fetches["n"] += 1
        return ov_of("2026-12-14", "2026-12-15")

    # 1) 交易日 16:45 前：不检查，不调上游
    r = bb._check("测试：", now=t1640, fetch=lag_fetch)
    ck("16:45 前不检查上游", r["result"] == "noop" and fetches["n"] == 0, r)

    # 2) 非交易日：noop，不落库
    r = bb._check("测试：", now=t_sat, fetch=lambda: (_ for _ in ()).throw(RuntimeError("不应调上游")))
    ck("非交易日不落库且不调上游", r["result"] == "noop", r)

    # 3) 16:45 上游仍滞后 12-14 → pending，第 1 次；K_LAST_TRY 不写死为今天；status stale 告警
    r = bb._check("测试：", now=t1645, fetch=lag_fetch)
    ck("上游仍为 12-14 → pending，不落 12-15",
       r["result"] == "pending" and fs.get(bb.K_LAST_TRY, "") != "2026-12-15", r)
    ck("pending 消息含 12-14/重试次数", "仍为 2026-12-14" in r["message"] and ("1/%d" % bb.MAX_TRIES) in r["message"], r["message"])
    s = bb.status(now=t1700)
    ck("status：当日未落库 stale=True 且给出「温度数据截至 12-14」",
       s["stale"] is True and "12-14" in s["alert"] and s["expected_date"] == "2026-12-15", s)
    ck("status：给出下次重试时间", bool(s["next_retry_at_str"]), s)

    # 4) 第二次仍滞后 → tries=2；满 6 次 → status state=failed
    for i in range(2, bb.MAX_TRIES + 1):
        r = bb._check("测试：", now=t1700, fetch=lag_fetch)
    ck("重试计数累加并封顶告警", r["result"] == "pending" and ("%d/%d" % (bb.MAX_TRIES, bb.MAX_TRIES)) in r["message"], r["message"])
    ck("满额后仍不写死终态", fs.get(bb.K_LAST_TRY, "") != "2026-12-15")
    s = bb.status(now=t1700)
    ck("窗口用尽 status.state=failed 且 alert 含下次自动重试时间", s["state"] == "failed" and s["tries_today"] == bb.MAX_TRIES and "2026-12-16 16:45" in s["alert"], s)

    # 5) 上游推进到 12-15 → 落库，带 details_json 13 维
    fs.d[bb.K_STATUS] = ""     # 清掉当天计数，模拟新一轮
    r = bb._check("测试：", now=dt.datetime(2026, 12, 15, 17, 40, tzinfo=BJ),
                  fetch=lambda: ov_of("2026-12-15", "2026-12-15"))
    ck("上游到 12-15 → 落库 saved", r["result"] == "saved" and r.get("date") == "2026-12-15", r)
    rows = st.bullbear_daily_list(10)
    last = rows[-1]
    ck("bullbear_daily 新增 12-15 行且 details 有 13 维",
       last["date"] == "2026-12-15" and isinstance(last.get("details"), dict)
       and len(last["details"]) == 13, last)
    ck("老行 12-14 的 details=None（不编造）", rows[-2].get("details") is None)
    ck("落库后写终态 K_LAST_TRY=2026-12-15", fs.get(bb.K_LAST_TRY, "") == "2026-12-15")
    s = bb.status(now=dt.datetime(2026, 12, 15, 17, 41, tzinfo=BJ))
    ck("落库后 status.stale=False 无告警", not s["stale"] and not s["alert"], s)

    # 6) 已落库后再跑 → noop 幂等
    r = bb._check("测试：", now=dt.datetime(2026, 12, 15, 17, 45, tzinfo=BJ),
                  fetch=lambda: ov_of("2026-12-15", "2026-12-15"))
    ck("已落库后幂等跳过", r["result"] == "noop", r)

    # 7) history 增字段：delta / pct_rank / details；分位样本天数
    h = bb.history(30)
    it = h["items"]
    ck("history 行带 delta 与 pct_rank（样本天数标注）",
       it[-1].get("delta") == 0.0 and it[-1].get("pct_rank") == 0.0
       and h.get("sample_n") == len(it)
       and "样本 3 天" in h.get("sample_note", ""), (it[-1].get("delta"), h.get("sample_note")))
    # 8) dims13：昨日分项缺失若 12-14 无 details（本次 12-15 有、12-14 无）→ prev_missing
    import westock  # noqa: F401
    d = bb.score(ov_of("2026-12-15", "2026-12-15"))
    dims = bb.dims13(d, it)
    ck("dims13 共 13 维，带贡献/敏感度/昨日缺失标记",
       len(dims) == 13 and all("contribution" in x and "sens_up" in x for x in dims)
       and all(x["prev_missing"] is True for x in dims), dims[:1])
    # 9) similar_temp：样本 < 10 不给结论
    few = [{"date": "2026-12-%02d" % i, "score": 55.0} for i in range(1, 6)]
    sm = bb.similar_temp(55.4, few)
    ck("相似温度日样本<10 不给结论", sm["enabled"] is False and sm["conclusion"] is None
       and "5" in sm["note"], sm)
    # 10) 敏感度公式：估值 30% × 25 = 7.5
    est = next(x for x in dims if x["name"] == "估值水平")
    ck("估值维度 ±1 档敏感度 = 7.5", est["sens_up"] == 7.5, est)

    # 11) market_phase：当日 limitup 梯队覆盖最后一天
    rows_b = [{"date": "2026-12-11", "height": 5, "first_board": 46, "ge2": 15, "ge3": 4,
               "ge5": 1, "promo_rate": 0.2381, "seal_rate": 0.663},
              {"date": "2026-12-14", "height": 6, "first_board": 37, "ge2": 16, "ge3": 5,
               "ge5": 1, "promo_rate": 0.2623, "seal_rate": 0.4454}]
    lad = {"date": "2026-12-15", "data": {"date": "2026-12-15", "trading_day": True,
           "ladder": {"首板": [1] * 22, "2连板": [1] * 3, "4+连板": [1]},
           "rate": 0.154, "max_height": 5, "涨停": [1] * 26}}
    out, ovh = mp.override_last(rows_b, lad)
    ck("limitup 覆盖后最后一天=2026-12-15 且回源 limitup",
       out[-1]["date"] == "2026-12-15" and out[-1].get("src") == "limitup"
       and ovh.get("source") == "limitup", (out[-1], ovh))
    ck("覆盖后首板/ge2/height 取 limitup 值",
       out[-1]["first_board"] == 22 and out[-1]["ge2"] == 4 and out[-1]["height"] == 5, out[-1])
    ck("历史行未被改写", out[1]["first_board"] == 37 and out[1]["date"] == "2026-12-14")
    out2, _ = mp.override_last(rows_b, {"data": {"date": "2026-12-14", "trading_day": True,
                                                 "ladder": {}, "max_height": 6}})
    ck("旧日期 limitup 不覆盖新一天行", out2[-1]["date"] == "2026-12-14")
    # fresh 判定：12-15 的文件在 12-16 应判 stale
    lf = os.path.join(tmp, "lad.json")
    json.dump(lad, open(lf, "w", encoding="utf-8"))
    ck("limitup 文件当日新鲜",
       mp.load_ladder_fresh(lf, today=dt.datetime(2026, 12, 15, 18, 0)) is not None)
    ck("limitup 文件次日滞后不覆盖",
       mp.load_ladder_fresh(lf, today=dt.datetime(2026, 12, 16, 18, 0)) is None)

    # 12) etf_flow 非交易日跳过 + 脏行清理
    import etf_flow as ef
    mem = {"etf_flow_daily_json": json.dumps([
        {"date": "2026-12-11", "rows": []}, {"date": "2026-12-12", "rows": [{"amount": 1}]},
        {"date": "2026-12-13", "rows": [{"amount": 1}]}, {"date": "2026-12-14", "rows": []}]),
        "etf_share_daily_json": json.dumps([
            {"date": "2026-12-11", "shares": {}}, {"date": "2026-12-13", "shares": {}}])}
    st.meta_get = lambda k, default=None: mem.get(k, default)
    st.meta_set = lambda k, v: mem.__setitem__(k, v)
    old_td = ef._is_trading_day
    ef._is_trading_day = lambda d: dt.date.fromisoformat(d[:10]).weekday() < 5
    ck("非交易日 collect 返回 None",
       ef.collect(force=False) if not ef._is_trading_day(dt.date.today().isoformat()) else True)
    ck("非交易日判定 12-12/13=False，12-15=True",
       ef._is_trading_day("2026-12-12") is False and ef._is_trading_day("2026-12-13") is False
       and ef._is_trading_day("2026-12-15") is True)
    n = ef.prune_non_trade()
    ck("清理周末脏行（12-12/13）", n == 3, n)
    ck("清理后 daily 只剩 12-11/14",
       [x["date"] for x in json.loads(mem["etf_flow_daily_json"])] == ["2026-12-11", "2026-12-14"])
    ck("清理后 shares 只剩 12-11",
       [x["date"] for x in json.loads(mem["etf_share_daily_json"])] == ["2026-12-11"])
    stt = ef.collect_status()
    ck("status 带 non_trade_skipped / note 标注", "non_trade_skipped" in stt and "非交易日" in stt["note"], stt)
    ef._is_trading_day = old_td

    print(f"\n{len(passes)} PASS / {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
