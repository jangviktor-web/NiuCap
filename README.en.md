<div align="center">

<img src="docs/logo.webp" width="180" alt="NiuCap Logo" />

# 🐂 NiuCap · A-Share Quant Dashboard

**A self-hosted A-share quant dashboard — screening, timing & review in one panel**

*29 screening strategies · Live quotes · Limit-up ladder · Sector radar · Dragon-Tiger list follow-up · Dual-source news wire · Backtesting · Paper trading · Screening review loop · Daily recap · ETF flow watch · Factor lab · Bull/Bear thermometer · Light/Dark/Liquid Glass themes · Command palette*

<br>

<a href="https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2" target="_blank"><img src="https://img.shields.io/badge/%E2%9A%A1%20Live%20Demo-Open%20the%20demo%20site-FF6B35?style=for-the-badge&labelColor=2D2D2D" alt="Live Demo"></a>

<sub>No install · Open and use · Demo data is for preview only</sub>

<sub>⚠️ WorkBuddy platform change: the live demo now requires a <b>share code</b> — open the full link including <code>?sharecode=</code> (stripping it shows "incomplete link"). Full URL: <code>https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2</code></sub>

<br>

[![Version](https://img.shields.io/badge/version-v1.1.1-blue.svg)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-green.svg)](https://fastapi.tiangolo.com/)
![No API Key](https://img.shields.io/badge/API%20Key-Not%20required-success.svg)
![Self-hosted](https://img.shields.io/badge/Deploy-Local%20%7C%20Cloud%20%7C%20Docker-orange.svg)

<br>

<sub>🌐 [简体中文](README.md) · **English** · [日本語](README.ja.md) · [繁體中文](README.zh-TW.md)</sub>

</div>

<br>

![Market dashboard](docs/screenshots/01-dashboard.webp?v=20261213)

<div align="center">

> `niucap` = "niu" (bull / winning stock in A-share slang) + capture. **No API key. 100% local.**
>
> This is the English edition. The [Chinese README](README.md) is the complete reference (deployment guides, configuration, FAQ).

</div>

---

## 🎬 Animated Demo

> Recorded live from the [demo site](https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2) with real closing data. Click any clip to view it full-size.

| | |
| :---: | :---: |
| **🏠 New Home — clean light theme**<br>Indices, 13-dimension market temperature, advancers/decliners and macro winds in one screen | **🧭 Collapsible Sidebar — grouped + flyout**<br>Watch / Screen / Analyze / Mine groups; collapse to an icon rail, hover for flyout menus |
| [![New home market temperature](docs/demo/demo-1-home.webp?v=20261213)](docs/demo/demo-1-home.webp?v=20261213) | [![Sidebar collapse and flyout](docs/demo/demo-2-sidebar.webp?v=20261213)](docs/demo/demo-2-sidebar.webp?v=20261213) |
| **⌨️ Command Palette — Ctrl+K anywhere**<br>Type a module or stock code and jump straight there, e.g. National Team Tracker | **📈 Stock Analysis — search a code, land on the K-line**<br>Type 600519 in the palette: technical verdict, MA channels, long/short ratings |
| [![Command palette to National Team Tracker](docs/demo/demo-3-cmdk.webp?v=20261213)](docs/demo/demo-3-cmdk.webp?v=20261213) | [![Stock analysis K-line](docs/demo/demo-4-stock.webp?v=20261213)](docs/demo/demo-4-stock.webp?v=20261213) |
| **🐂 Bull/Bear + 🔥 Limit-Up Ladder**<br>0–100 thermometer with position advice; ladder falls back to the latest trading day | **📱 Mobile — bottom nav + More sheet**<br>Dashboard / Screen / Watchlist / Recap / More; all 22 modules grouped in one sheet |
| [![Bull/Bear and limit-up ladder](docs/demo/demo-5-bullbear.webp?v=20261213)](docs/demo/demo-5-bullbear.webp?v=20261213) | [![Mobile bottom navigation](docs/demo/demo-6-mobile.webp?v=20261213)](docs/demo/demo-6-mobile.webp?v=20261213) |

---

## 🎯 Why NiuCap

| | |
|---|---|
| 🔑 **Zero API key, one command** | Quotes come from public Tencent / Sina / iFinD / Eastmoney endpoints; sentiment is a local dictionary engine. No signup, no fees, no rate limits. |
| ⚡ **Whole-market scan in seconds** | 29 built-in strategies in six families (trend patterns / volume & limit-up / reversal & volatility / pattern similarity / classic indicators / intraday), union/intersection combos. |
| 🔒 **Your data stays yours** | Local SQLite (or cloud MySQL-protocol DB), daily bars on your own disk — not a hosted web app holding your privacy. |
| 🧠 **Screen, then review** | Every screen is archived; revisit window win-rate (simulated 09:30–09:50 buy, same-day close), post-pick performance, and batch-add to watchlist. |

## ✨ Feature Highlights

| Module | What it does |
|---|---|
| 🌟 **Beginner Screening** | Four plans (Steady Blue-Chip / Oversold Rebound / Growth Active / Limit-Up Hot) with 0–100 friendliness scores and plain-language reasons |
| 🔍 **Strategy Screening** | 29 strategies, union/intersection, second-level whole-market scan |
| 🎯 **Condition Screening** | PE / PB / market cap / change % / turnover filters, presets, and natural-language screening ("PE below 20, turnover between 3% and 15%") |
| 📈 **Stock Analysis** | Daily/weekly/monthly + intraday K-lines, MA + Bollinger/Donchian/Keltner channels, MACD/RSI/KDJ, 60+ indicators with ratings, money flow, chip distribution, fundamentals, AI deep-dive card |
| 🔥 **Limit-Up Ladder + Sentiment Cycle** | Board-count grouping (1st / 2nd / 3rd / 4+) with a 6-stage sentiment cycle (freeze → ignite → main rise → climax → retreat → repair) |
| 🎯 **Sector Radar** | Industry sectors scored on strength / flow / breadth / persistence, name-normalized and de-duplicated |
| 🧪 **Backtesting** | T+1, commissions, stamp duty, slippage; stop-loss/take-profit, pyramiding; equity curve, Sharpe, max drawdown; grid & walk-forward anti-overfit |
| 📊 **Market Dashboard** | Six rankings + market temperature (13 dimensions) + breadth + macro wind + gold quotes |
| 🐯 **Dragon-Tiger Follow-Up** | Listing reasons with D+1 / D+2 / D+5 / D+10 adjusted returns — the list becomes a report card |
| 📰 **Dual-Source News** | Sina 7×24 + iFinD, breaking-news highlighting, sentiment tags, clickable related stocks |
| 🐂 **Bull/Bear Thermometer** | One 0–100 score + six position bands, sentiment radar, fear/greed sub-index |
| 🧪 **Factor Lab** | Cross-sectional IC/ICIR testing of 12 factors with BH multiple-testing correction and quintile returns |
| 💰 **Paper Trading** | Configurable fees, T+1 and slippage constraints, P&L tracking |
| ⌨️ **Command Palette** | `Cmd/Ctrl + K` jumps to any module or stock |
| 🤖 **AI via MCP** | Built-in MCP server — Claude Desktop / Cursor can query quotes, run the 29 strategies, compute 61 indicators |
| 🌗 **Light / Dark / Liquid Glass** | Three-state theme cycle (☀ light → 🌙 dark → 🪟 glass), token-based, frosted-glass `backdrop-filter` over a colored-glow canvas, zero extra dependencies, red-up/green-down preserved in all three |

## 🚀 Run It in 5 Minutes

> 💡 Don't want to install? Try the [**live demo**](https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2) first.

```bash
git clone https://github.com/jangviktor-web/NiuCap.git niucap
cd niucap
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python server/run.py
# Open http://localhost:8899
```

Requires Python ≥ 3.11. No API key needed — free public quote sources only. Also deployable to the WorkBuddy cloud in one click, or self-hosted with Docker (port `8899`, data volume `./data`). Full deployment guides: see the [Chinese README](README.md).

## 🧱 Tech Stack

| Layer | Tech |
|---|---|
| Backend | Python 3.11 · FastAPI · uvicorn |
| Data | pandas · numpy |
| Storage | SQLite (default) / MySQL-protocol DB (cloud) |
| Frontend | Vanilla HTML / CSS / JS · ECharts — zero build step |
| Quotes | Tencent / Sina / iFinD / Eastmoney public endpoints, multi-source failover |

## ⚠️ Disclaimer

Market data comes from public endpoints and may be delayed or inaccurate. This tool is for learning and research only and **does not constitute investment advice**. Markets carry risk; any trading decision made with this tool is at your own risk.

## 📜 License

[MIT](LICENSE)
