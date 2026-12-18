#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复盘两页审计修复 · 后端纯逻辑回归（2026-12-14）。

覆盖：
  1) AI 生成文案量能矛盾拦截（放量/缩量与成交额 delta 方向）——改写标题/摘要，不靠 warnings 兜底；
  2) capture() 在「传入 d 且当日无记录」时不再 TypeError（12-14 15:57-16:01 500 根因）；
  3) /api/review 在生成窗口/缓存重建失败时返回上一份完整缓存并标 stale/generating（HTTP 200，不 500）。
不碰真实存档：所有写库/网络依赖均用 monkeypatch 隔离。

用法：cd /workspace/tick-stock-panel && python3 scripts/verify_review_guard.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))

import review          # noqa: E402
import llm_client      # noqa: E402
import app as appmod   # noqa: E402

passes, fails = [], []


def ck(name, cond, extra=""):
    (passes if cond else fails).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


def test_volume_guard():
    rec = review.daily_record("2026-12-14")
    d = rec["data"]
    fake = {
        "stage": "放量普涨反包·情绪修复·消费基建共振",
        "summary": "两市成交1.49万亿较昨日缩量，指数放量反包修复。",
        "mainlines": [{"name": "乘用车", "note": "主线走强"}],
        "advice": {"position": "建议仓位6-7成", "rhythm": "聚焦低位", "risk": "警惕缩量后情绪退潮"},
        "variables": [{"name": "【最大】量能是否持续", "note": "若明日放量则确认反转"}],
    }
    raw = "```json\n" + json.dumps(fake, ensure_ascii=False) + "\n```"
    old_chat = llm_client.chat
    llm_client.chat = lambda *a, **k: raw
    review._ai_cache.update({"date": "", "at": 0.0, "data": None})
    try:
        out = review.analyze(d)
    finally:
        llm_client.chat = old_chat
    ck("量能拦截：生成成功", out.get("ok") is True, out.get("reason"))
    ck("量能拦截：标题 放量→缩量", "缩量" in (out.get("stage") or "") and "放量" not in (out.get("stage") or ""),
       out.get("stage"))
    ck("量能拦截：摘要不再写放量", "放量" not in (out.get("summary") or ""), out.get("summary"))
    ck("量能拦截：warnings 不再拿量能矛盾兜底",
       not any("量能" in w or "放量" in w or "缩量" in w for w in (out.get("warnings") or [])),
       out.get("warnings"))
    ck("量能拦截：volume_check 记录改写", (out.get("volume_check") or {}).get("rewritten") is True,
       out.get("volume_check"))
    # 方向相反（成交额放大却写缩量）也应改写
    d2 = json.loads(json.dumps(d))
    d2["breadth"]["turnover_delta_yi"] = 469.0
    d2["breadth"]["turnover_yi"] = 17142.0
    fake2 = dict(fake, stage="缩量分化·情绪修复", summary="指数缩量下跌，量能较昨日萎缩。")
    llm_client.chat = lambda *a, **k: json.dumps(fake2, ensure_ascii=False)
    review._ai_cache.update({"date": "", "at": 0.0, "data": None})
    try:
        out2 = review.analyze(d2)
    finally:
        llm_client.chat = old_chat
    ck("量能拦截：放量日写缩量也改写", "放量" in (out2.get("stage") or "") and "缩量" not in (out2.get("stage") or ""),
       out2.get("stage"))
    # 模型只给 title 字段（无 stage）时也要拦截标题本身
    fake3 = dict(fake, stage=None, title="放量普涨反包·情绪修复")
    fake3.pop("stage")
    llm_client.chat = lambda *a, **k: json.dumps(fake3, ensure_ascii=False)
    review._ai_cache.update({"date": "", "at": 0.0, "data": None})
    try:
        out3 = review.analyze(d)
    finally:
        llm_client.chat = old_chat
    ck("量能拦截：title 字段标题也覆盖（放量→缩量）",
       out3.get("ok") is True and "缩量" in (out3.get("stage") or "") and
       "放量" not in (out3.get("stage") or "") and
       (out3.get("volume_check") or {}).get("rewritten") is True,
       (out3.get("stage"), out3.get("volume_check")))
    ck("量能拦截：volume_check 记录标题前后",
       (out.get("volume_check") or {}).get("title_before") == fake["stage"] and
       (out.get("volume_check") or {}).get("title_after") == out.get("stage"),
       out.get("volume_check"))
    # 展示层校正：12-14 存档标题放量普涨反包 → 缩量普涨反包，原文对象不被改写
    rec14 = review.daily_record("2026-12-14")
    raw_ai = rec14.get("ai") or {}
    prev14 = review._prev_rec("2026-12-14")
    view_ai, changed = review._correct_ai_for_view(raw_ai, rec14.get("data") or {},
                                                   (prev14 or {}).get("data"))
    ck("展示层校正：当日存档标题改为缩量且存档原文不变",
       changed and "缩量普涨反包" in (view_ai.get("stage") or "") and
       "放量" not in (view_ai.get("stage") or "") and
       "放量普涨反包" in (raw_ai.get("stage") or ""),
       (view_ai.get("stage"), raw_ai.get("stage")))


def test_capture_no_typeerror():
    saved = {}
    orig = (review._load_daily, review._save_daily, review._persist_derived, review._note_vendor)
    review._load_daily = lambda: []
    review._save_daily = lambda lst: saved.setdefault("lst", list(lst))
    review._persist_derived = lambda rec: None
    review._note_vendor = lambda date, br: None
    try:
        d = {"ok": True, "indices": [], "breadth": {}, "ladder": {}, "news": [], "overseas": []}
        rec = review._capture_locked(d, {"ok": False}, False, "2026-12-15")
    finally:
        (review._load_daily, review._save_daily,
         review._persist_derived, review._note_vendor) = orig
    ck("capture：传 d 且无记录时新建记录不崩", isinstance(rec, dict) and rec.get("data") is d and
       rec.get("date") == "2026-12-15", rec)


def _restore(funcs):
    for k, v in funcs.items():
        setattr(review, k, v)


def test_api_degrade():
    prev_rec = review.daily_record("2026-12-14")
    funcs = {k: getattr(review, k) for k in
             ("daily_record", "build", "latest_cached", "_after_close", "_bars_ready", "day_view")}
    try:
        # 1) 缓存重建（build）抛异常 → 返回上一份完整缓存 + stale，不抛 500
        review.daily_record = lambda date=None: None
        review.build = lambda: (_ for _ in ()).throw(RuntimeError("模拟 build 失败"))
        review.latest_cached = lambda: prev_rec
        r = appmod.api_review()
        ck("/api/review：build 异常返回缓存 stale", isinstance(r, dict) and r.get("stale") is True and
           r.get("status") == "stale" and r.get("cache_date") == "2026-12-14", r)

        # 2) 生成窗口（收盘后但日线未就绪）→ 返回上一份完整缓存 + generating/stale
        review.build = lambda: {"ok": True, "indices": [{"code": "sh000001", "name": "上证指数", "price": 1}],
                                "breadth": {}, "ladder": {}, "news": [], "overseas": []}
        review._after_close = lambda: True
        review._bars_ready = lambda date=None: False
        r2 = appmod.api_review()
        ck("/api/review：生成窗口返回缓存 generating/stale", isinstance(r2, dict) and
           r2.get("stale") is True and r2.get("status") == "generating" and
           r2.get("cache_date") == "2026-12-14", r2)

        # 3) /api/review/day 聚合异常 → 200 结构化降级/缓存
        review.day_view = lambda date=None: (_ for _ in ()).throw(RuntimeError("模拟 day_view 失败"))
        r3 = appmod.api_review_day(None)
        body3 = r3 if isinstance(r3, dict) else json.loads(getattr(r3, "body", b"{}"))
        status3 = body3.get("status")
        ok3 = (status3 in ("stale",)) or (isinstance(status3, dict) and status3.get("stale"))
        ck("/api/review/day：异常不 500，回缓存/降级", ok3 and body3.get("ok") is True, body3)

        # 4) 无任何缓存时 /api/review 也返回 HTTP 200 结构化降级
        review.build = lambda: (_ for _ in ()).throw(RuntimeError("模拟 build 失败"))
        review.latest_cached = lambda: None
        r4 = appmod.api_review()
        code4 = getattr(r4, "status_code", 200)
        body4 = r4 if isinstance(r4, dict) else json.loads(getattr(r4, "body", b"{}"))
        ck("/api/review：无缓存降级 HTTP 200", code4 == 200 and body4.get("degraded") is True, (code4, body4))
    finally:
        _restore(funcs)


def test_breadth_empty_guard():
    """2026-12-17 故障回归：固化时 changedist 取不到 → 不落全 null 存档 + 重试 + 补数。"""
    import copy
    import westock
    full = {"up": 2726, "down": 2615, "flat": 241, "up_limit": 50, "down_limit": 25,
            "up_ratio": 48, "turnover_yi": 13514.17, "turnover_delta_yi": -503.22}
    keys = ("_load_daily", "_save_daily", "_after_close", "_is_trading_day", "_bars_ready",
            "_persist_derived", "_note_vendor", "_data_date")
    orig = {k: getattr(review, k) for k in keys}
    orig_cd, orig_sleep = westock.changedist, review.time.sleep

    def restore():
        for k, v in orig.items():
            setattr(review, k, v)
        westock.changedist, review.time.sleep = orig_cd, orig_sleep

    try:
        # 1) _breadth：第一次空、第二次成功 → 重试生效且不 sleep
        calls = {"n": 0}

        def fake_cd():
            calls["n"] += 1
            return {} if calls["n"] == 1 else dict(full)

        westock.changedist = fake_cd
        review.time.sleep = lambda s: None
        br = review._breadth()
        ck("_breadth：首次空后重试成功", review._breadth_ok(br) and calls["n"] == 2 and br["up"] == 2726, (br, calls))

        # 2) _breadth：两次都失败 → 返回八项全 null 结构
        westock.changedist = lambda: {}
        br2 = review._breadth()
        ck("_breadth：两次失败返回八项全 null 结构", isinstance(br2, dict) and br2.get("up") is None
           and len(br2) == 8 and not review._breadth_ok(br2), br2)

        # 3) capture：当日无存档且 d.breadth 为空 → 推迟固化（不写库）
        today = review._data_date()
        touched = {"save": 0, "derived": 0}
        review._load_daily = lambda: []
        review._save_daily = lambda lst: touched.__setitem__("save", touched["save"] + 1)
        review._after_close = lambda: True
        review._is_trading_day = lambda d: True
        review._bars_ready = lambda date=None: True
        review._persist_derived = lambda rec: touched.__setitem__("derived", touched["derived"] + 1)
        review._note_vendor = lambda date, br: None
        d_empty = {"ok": True, "indices": [], "breadth": review._breadth_pick({}),
                   "ladder": {}, "news": [], "overseas": []}
        rec = review.capture(d_empty)
        ck("capture：breadth 为空时推迟固化", rec is None and touched["save"] == 0, (rec, touched))
        d_ok = {"ok": True, "indices": [], "breadth": dict(full),
                "ladder": {}, "news": [], "overseas": []}
        rec2 = review.capture(d_ok, ai={"ok": False})
        ck("capture：breadth 齐全时正常固化",
           isinstance(rec2, dict) and rec2.get("date") == today and touched["save"] == 1, (rec2, touched))
    finally:
        restore()

    # 4) repair_breadth：只补空档、已有不覆盖、写 vendor、幂等
    recs = copy.deepcopy(orig["_load_daily"]())
    rec17 = next(x for x in recs if x.get("date") == "2026-12-17")
    rec17["data"]["breadth"] = review._breadth_pick({})
    rec16_before = copy.deepcopy(next(x for x in recs if x.get("date") == "2026-12-16"))
    saved, notes = {}, []
    try:
        review._load_daily = lambda: recs
        review._save_daily = lambda lst: saved.setdefault("lst", list(lst))
        review._note_vendor = lambda d, b: notes.append((d, dict(b)))
        review._persist_derived = lambda rec: None
        r1 = review.repair_breadth("2026-12-17", dict(full), source="test")
        br17 = next(x for x in recs if x.get("date") == "2026-12-17")["data"]["breadth"]
        ck("repair_breadth：空档补齐且数值一致", r1.get("changed") is True and br17.get("up") == 2726
           and br17.get("down") == 2615 and br17.get("flat") == 241 and br17.get("turnover_yi") == 13514.17, r1)
        ck("repair_breadth：写 vendor 一次", len(notes) == 1 and notes[0][0] == "2026-12-17", notes)
        r2 = review.repair_breadth("2026-12-17", dict(full), source="test")
        ck("repair_breadth：幂等（第二次不改）",
           r2.get("changed") is False and r2.get("reason") == "存档已有涨跌家数，不覆盖", r2)
        r3 = review.repair_breadth("2026-12-16", dict(full), source="test")
        rec16 = next(x for x in recs if x.get("date") == "2026-12-16")
        ck("repair_breadth：已有数值日期不覆盖", r3.get("changed") is False and
           rec16["data"]["breadth"] == rec16_before["data"]["breadth"], rec16["data"]["breadth"])
        ck("repair_breadth：不完整真值拒绝",
           review.repair_breadth("2026-12-17", {"up": 1}, source="test").get("ok") is False)
        ck("repair_breadth：无存档日期拒绝",
           review.repair_breadth("2026-12-18", dict(full), source="test").get("ok") is False)
    finally:
        restore()

    # 5) breadth_repair 接口：日期必须等于 _data_date()（盘中不能拿实时值回填历史）
    try:
        review._data_date = lambda: "2026-12-18"
        westock.changedist = lambda: dict(full)
        r_bad = appmod.api_review_breadth_repair("2026-12-17")
        ck("breadth_repair：跨日拒绝（盘中实时值不能当昨日真值）",
           r_bad.get("ok") is False and r_bad.get("changed") is False and "拒绝" in (r_bad.get("reason") or ""), r_bad)
    finally:
        restore()


def main():
    print("== 量能矛盾拦截 ==")
    test_volume_guard()
    print("== capture 根因回归 ==")
    test_capture_no_typeerror()
    print("== 生成窗口降级接口 ==")
    test_api_degrade()
    print("== 涨跌分布空档回归（12-17 故障） ==")
    test_breadth_empty_guard()
    print(f"\n{len(passes)}/{len(passes)+len(fails)} PASS" + ("" if not fails else f"  FAIL: {fails}"))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
