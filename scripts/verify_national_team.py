#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""国家队 ETF 申赎追踪 · 自动更新回归（2026-12-15）。

覆盖：
  1) 非交易日脏行（20261212 周六）会被清理，标签日期对齐到最近交易日；
  2) 整路快照推进判定：任一只份额变化即整路落到新交易日（未变的也写入），
     不再因为个别 ETF 份额没变而永远凑不齐 14 只深市；
  3) refresh(force=True) 能把深市从 12-11 推进到 12-14，covered_date 与 board.asof 同步前进；
  4) 达到应有数据日后 refresh 幂等跳过，不空跑打源。

全部使用临时文件 + monkeypatch，不修改真实 data/national_team_*.json。
用法：cd /workspace/tick-stock-panel && python3 scripts/verify_national_team.py
"""
import json
import os
import shutil
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))

import national_team as nt  # noqa: E402

passes, fails = [], []


def ck(name, cond, extra=""):
    (passes if cond else fails).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


def main():
    tmp = tempfile.mkdtemp(prefix="nt_test_")
    try:
        src_shares = os.path.join(ROOT, "data", "national_team_shares.json")
        src_nav = os.path.join(ROOT, "data", "national_team_nav.json")
        sh_path = os.path.join(tmp, "shares.json")
        nav_path = os.path.join(tmp, "nav.json")
        shutil.copy(src_shares, sh_path)
        shutil.copy(src_nav, nav_path)

        orig = {k: getattr(nt, k) for k in (
            "SHARES_PATH", "NAV_PATH", "BOARD_PATH", "KLINE_PATH",
            "_fetch_eltdx_shares", "_fetch_pytdx_shares", "_fetch_szse_shares", "_fetch_szse_daily",
            "_fetch_em_share", "_fetch_nav", "_fetch_kline", "_save_kline",
            "in_window", "_expected_date", "_meta_path", "BOARD_TTL")}
        nt.SHARES_PATH = sh_path
        nt.NAV_PATH = nav_path
        nt.BOARD_PATH = os.path.join(tmp, "board.json")
        nt.KLINE_PATH = os.path.join(tmp, "kline.json")
        nt._meta_path = lambda: os.path.join(tmp, "meta.json")
        nt._fetch_nav = lambda: nt._load(nt.NAV_PATH, {})
        nt._fetch_kline = lambda secid, tx_code, dates: [
            {"d": d, "o": 1, "h": 1, "l": 1, "c": 1} for d in dates]
        nt._save_kline = lambda: None

        cache = json.load(open(sh_path, encoding="utf-8"))
        # 构造稳定基线：截至 2026-12-11 沪深 35 只齐全；沪市已有 12-14，深市尚未发布 12-14
        cal = sorted((cache.get("trade_days") or {}).get("days") or [])
        sz = [c for c, _, m, _ in nt.TARGETS if m == "sz"]
        sh = [c for c, _, m, _ in nt.TARGETS if m == "sh"]
        raw = cache.get("shares") or {}
        hist = {d: dict(row) for d, row in raw.items() if d <= "20261130"}
        for d in ("20261201", "20261202", "20261203", "20261204",
                  "20261207", "20261208", "20261209", "20261210", "20261211"):
            if d in raw:
                hist[d] = dict(raw[d])
        if "20261211" not in hist:
            raise RuntimeError("测试基线缺少 20261211 份额")
        hist["20261214"] = {c: hist["20261211"][c] for c in sh}
        cache["shares"] = hist
        json.dump(cache, open(sh_path, "w", encoding="utf-8"), ensure_ascii=False)

        # 1) 脏周六行清理：模拟注入一条周六脏行
        if "20261212" not in hist:
            hist["20261212"] = {c: hist["20261210"][c] for c in sz}
        ck("测试基线含周六脏行 20261212", "20261212" in hist)
        bad = nt._purge_non_trade_rows(hist, cache)
        ck("清理非交易日脏行", bad == ["20261212"] and "20261212" not in hist, bad)
        ck("周六标签对齐到周五", nt._snap_trade_day(cache, "20261212") == "20261211")
        ck("交易日标签保持不变", nt._snap_trade_day(cache, "20261214") == "20261214")

        # 2) 整路快照判定：eltdx 旧值（=12-10）不写 12-12；pytdx 12-11 值落 12-11
        snap10 = {c: (hist["20261210"][c], "20261212") for c in sz}
        eff10, mp10 = nt._settle_tdx_snapshot(snap10, hist, cache)
        ck("滞后快照按值回落到 12-10，不落周六", eff10 == "20261210" and
           all(d == "20261210" for _, d in mp10.values()), eff10)
        snap11 = {c: (hist["20261211"][c], "20261212") for c in sz}
        eff11, mp11 = nt._settle_tdx_snapshot(snap11, hist, cache)
        ck("12-11 快照经周六标签对齐后落 12-11", eff11 == "20261211" and
           all(d == "20261211" for _, d in mp11.values()), eff11)

        # 3) 新交易日（12-14）：1 只变化、其余份额不变 → 整路全部落到 12-14
        snap14 = {c: (hist["20261211"][c], "20261214") for c in sz}
        changed_code = sz[0]
        snap14[changed_code] = (round(snap14[changed_code][0] * 1.01), "20261214")
        eff14, mp14 = nt._settle_tdx_snapshot(snap14, hist, cache)
        ck("新交易日即使多数份额不变也整路推进到 12-14",
           eff14 == "20261214" and len(mp14) == 14 and
           all(d == "20261214" for _, d in mp14.values()), (eff14, len(mp14)))

        # 4) 端到端 refresh(force=True)：写入全 14 只深市 → covered_date=12-14
        fake_ak = types.SimpleNamespace()

        class _EmptyDF:
            def __len__(self):
                return 0

        class _Cal:
            def __getitem__(self, k):
                return list(cal)

        fake_ak.fund_etf_scale_sse = lambda date=None: _EmptyDF()
        fake_ak.tool_trade_date_hist_sina = lambda: _Cal()
        old_ak = sys.modules.get("akshare")
        sys.modules["akshare"] = fake_ak
        official_calls = {"n": 0}
        def _fake_szse_daily(dates):
            official_calls["n"] += 1
            return {"20261214": {c: v for c, (v, _d) in snap14.items()}}
        nt._fetch_szse_daily = _fake_szse_daily
        # 官方日频接口可用时不应再走通达信快照
        nt._fetch_eltdx_shares = lambda need: (_ for _ in ()).throw(RuntimeError("不应调用 eltdx"))
        nt._fetch_pytdx_shares = lambda need: (_ for _ in ()).throw(RuntimeError("不应调用 pytdx"))
        try:
            rec = nt.refresh(force=True)
        finally:
            if old_ak is not None:
                sys.modules["akshare"] = old_ak
            else:
                sys.modules.pop("akshare", None)
        cache2 = json.load(open(sh_path, encoding="utf-8"))
        row14 = cache2["shares"].get("20261214") or {}
        ck("refresh 走深交所官方日频接口（未回退通达信）",
           official_calls["n"] == 1, official_calls)
        ck("refresh 返回 covered_date=20261214", rec and rec.get("covered_date") == "20261214", rec)
        ck("12-14 深市 14 只全部落库（含未变动）",
           all(c in row14 for c in sz) and len([c for c in row14 if c in sz]) == 14)
        ck("12-14 合并后 35 只齐全", nt._covered_date(cache2) == "20261214", nt._covered_date(cache2))

        # 5) status / board 两处日期同步
        st = nt.status()
        ck("status：covered/deep/last_sz 均到 12-14",
           st["covered_date"] == "20261214" and st["deep_date"] == "20261214" and
           st["last_sz_date"] == "20261214" and st["last_sh_date"] == "20261214", st)
        bd = nt.board(force=True)
        ck("board.asof 推进到 2026-12-14 且末笔为 12-14",
           bd.get("ok") and bd.get("asof") == "2026-12-14" and
           bd["bars"][-1]["d"] == "2026-12-14", (bd.get("asof"), bd.get("bars", [])[-1:]))

        # 5b) 自动刷新时间窗（北京时间）
        from datetime import datetime, timezone, timedelta
        bj = timezone(timedelta(hours=8))
        win_cases = {"07:59": False, "08:00": False, "10:00": False,
                     "12:00": False, "15:59": False, "16:00": True, "16:30": True,
                     "16:59": True, "17:00": False, "23:00": False, "00:00": False}
        bad_win = []
        for hm, exp in win_cases.items():
            h, m = map(int, hm.split(":"))
            got = nt.in_window(datetime(2026, 12, 15, h, m, tzinfo=bj))
            if got != exp:
                bad_win.append((hm, exp, got))
        ck("自动刷新时间窗：仅交易日收盘后 16:00~16:59（北京时间）", not bad_win, bad_win)
        ck("自动刷新等待：15:00 距 16:00 窗口 = 3600 秒",
           nt.seconds_until_window(datetime(2026, 12, 15, 15, 0, tzinfo=bj)) == 3600)
        ck("交易日判断：周二 12-15 是交易日，周日 12-13 非交易日",
           nt.is_trading_day(datetime(2026, 12, 15, 16, 5, tzinfo=bj)) is True and
           nt.is_trading_day(datetime(2026, 12, 13, 16, 5, tzinfo=bj)) is False)

        # 5c) 自动刷新后看板旧磁盘快照必须失效（否则页面继续显示旧数据）
        meta_lr = float(nt._load_meta().get("last_refresh") or 0)
        nt._save(nt.BOARD_PATH, {"at": meta_lr - 100, "data": {"ok": True, "asof": "2020-01-01"}})
        nt._BOARD_CACHE.update({"at": 0.0, "data": None})
        bd2 = nt.board(force=False)
        ck("刷新后旧看板快照失效，直接返回新 asof",
           bd2.get("asof") == "2026-12-14", bd2.get("asof"))

        # 6) 已达应有数据日 → 幂等跳过，不再打源
        nt.in_window = lambda: True
        nt._expected_date = lambda cache: "20261214"
        called = {"n": 0}

        def _should_not_call(cache):
            called["n"] += 1
            return 0
        nt._fetch_shares_incremental = _should_not_call
        res = nt.refresh()
        ck("covered >= expected 时幂等跳过，不打上游",
           res is None and called["n"] == 0, (res, called))

        print(f"\n{len(passes)}/{len(passes)+len(fails)} PASS")
        if fails:
            print("FAIL:", fails)
            return 1
        return 0
    finally:
        for k in orig:
            if hasattr(nt, k):
                setattr(nt, k, orig[k])
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
