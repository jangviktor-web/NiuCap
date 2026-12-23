<div align="center">

<img src="docs/logo.webp" width="180" alt="牛來選股面板 Logo" />

# 🐂 牛來選股面板 · Niucap

**本地自託管的 A 股量化「選股 + 擇時 + 複盤」一體化面板**

*29 個選股策略 · 即時行情 · 連板梯隊 · 題材雷達 · 龍虎榜後驗 · 雙源快訊 · 策略回測 · 虛擬盤 · 選股複盤閉環 · 每日複盤 · ETF 資金觀測 · 因子實驗室 · 牛熊溫度計 · 白天/夜間/液態玻璃三主題 · 命令面板*

<br>

<a href="https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2" target="_blank"><img src="https://img.shields.io/badge/%E2%9A%A1%20Live%20Demo-Open%20the%20demo%20site-FF6B35?style=for-the-badge&labelColor=2D2D2D" alt="線上體驗"></a>

<sub>免安裝 · 打開即用 · 演示環境數據僅供預覽</sub>

<sub>⚠️ WorkBuddy 系統調整：線上體驗改為<b>帶存取憑證的連結</b>，須整條開啟（去掉 <code>?sharecode=</code> 會顯示「連結不完整」）。完整連結：<code>https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2</code></sub>

<br>

[![Version](https://img.shields.io/badge/version-v1.1.1-blue.svg)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-green.svg)](https://fastapi.tiangolo.com/)
![No API Key](https://img.shields.io/badge/API%20Key-Not%20required-success.svg)
![Self-hosted](https://img.shields.io/badge/Deploy-Local%20%7C%20Cloud%20%7C%20Docker-orange.svg)

<br>

<sub>🌐 [简体中文](README.md) · [English](README.en.md) · [日本語](README.ja.md) · **繁體中文**</sub>

</div>

<br>

![市場榜單](docs/screenshots/01-dashboard.webp?v=20261213)

<div align="center">

> 倉庫名 `niucap`（牛 = capture 牛股，A 股梗）；產品中文名「牛來選股面板」。**無需 API Key，100% 本地。**
>
> 本頁為繁體中文版；完整文件（部署教學、設定、常見問題）請見[簡體中文 README](README.md)。

</div>

---

## 🎬 動態演示

> 以下動圖為[線上演示站](https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2)實機錄製（真實收盤數據），點擊任意一張可查看大圖。

| | |
| :---: | :---: |
| **🏠 新首頁 — B 風格清爽淺色**<br>指數、市場溫度 13 維、漲跌分布與宏觀風向一屏看清 | **🧭 側欄摺疊 — 分組菜單 + 飛出**<br>看盤 / 選股 / 分析 / 我的四組，一鍵摺疊成圖標欄，懸停飛出子菜單 |
| [![新首頁市場溫度](docs/demo/demo-1-home.webp?v=20261213)](docs/demo/demo-1-home.webp?v=20261213) | [![側欄摺疊與飛出菜單](docs/demo/demo-2-sidebar.webp?v=20261213)](docs/demo/demo-2-sidebar.webp?v=20261213) |
| **⌨️ 命令面板 — Ctrl+K 直達**<br>輸入「國家」回車跳國家隊追踪，模塊與股票一起搜 | **📈 個股分析 — 搜代碼直達 K 線**<br>命令面板輸入 600519，技術面結論、MA 通道與多空評級 |
| [![命令面板跳國家隊追踪](docs/demo/demo-3-cmdk.webp?v=20261213)](docs/demo/demo-3-cmdk.webp?v=20261213) | [![個股分析K線](docs/demo/demo-4-stock.webp?v=20261213)](docs/demo/demo-4-stock.webp?v=20261213) |
| **🐂 牛熊速查 + 🔥 連板梯隊**<br>0~100 溫度與倉位建議，非交易日自動回退最近交易日梯隊 | **📱 手機版 — 底部導航 + 更多彈層**<br>榜單 / 選股 / 自選 / 復盤 / 更多，22 個模塊分組一屏看全 |
| [![牛熊速查與連板梯隊](docs/demo/demo-5-bullbear.webp?v=20261213)](docs/demo/demo-5-bullbear.webp?v=20261213) | [![手機版底部導航](docs/demo/demo-6-mobile.webp?v=20261213)](docs/demo/demo-6-mobile.webp?v=20261213) |

---

## 🎯 為什麼用它

| | |
|---|---|
| 🔑 **零 API Key，一條命令起** | 行情全部走騰訊 / 新浪 / 同花順 / 東財公開介面，情緒分析是本地詞典引擎。不註冊、不付費、不限流。 |
| ⚡ **秒級全市場掃描** | 29 個內置策略 + 六類分組（趨勢形態 / 量價漲停 / 反轉波動 / 形態相似度 / 經典指標 / 分鐘級），聯集交集自由組合。 |
| 🔒 **數據在自己手裡** | SQLite 本地庫或雲端 MySQL 協議庫自適應，日線數據落盤自己掌控。 |
| 🧠 **選完還能複盤** | 每次選股自動存檔，事後回看窗口勝率（模擬 09:30–09:50 買入當日收盤結算）、入選後表現、批量沉澱自選。 |

## ✨ 功能總覽

| 模組 | 說明 |
|---|---|
| 🌟 **小白選股** | 四套方案（穩健白馬 / 超跌反彈 / 成長活躍 / 打板熱點）一鍵出結果，0~100 友好度評分 + 大白話理由 |
| 🔍 **策略選股** | 29 個策略，聯集/交集組合，秒級掃描全市場 |
| 🎯 **條件選股** | PE / PB / 市值 / 漲跌幅 / 換手率自由組合，預設方案 + 一句話選股（自然語言轉條件） |
| 📈 **個股分析** | 日/周/月 + 分鐘 K 線，MA + 布林/唐安奇/肯特納通道，MACD/RSI/KDJ，60+ 指標與多空評級，資金流向 / 籌碼分布 / 基本面，AI 深度分析卡片 |
| 🔥 **連板梯隊 + 情緒週期** | 首板 / 2 板 / 3 板 / 4+ 板分組，融合 6 階段市場情緒（冰點→啟動→主升→高潮→退潮→修復） |
| 🎯 **題材雷達** | 行業板塊四維評分（強度 / 資金 / 寬度 / 持續）+ 名稱歸一融合去重 |
| 🧪 **策略回測** | T+1 / 手續費 / 印花稅 / 滑點真實約束，止損止盈、金字塔加倉，網格與走查防過擬合 |
| 📊 **市場榜單** | 六大榜單 + 市場溫度 13 維 + 市場寬度 + 宏觀風向 + 黃金行情 |
| 🐯 **龍虎榜後驗** | 上榜原因 + D+1 / D+2 / D+5 / D+10 復權漲幅，把名單變成績單 |
| 📰 **雙源快訊** | 新浪 7×24 + 同花順雙源互備，重大紅條標記，情緒標籤，關聯股票可點跳 |
| 🐂 **牛熊速查** | 0~100 分 + 六檔倉位建議，情緒六維雷達，恐貪指數子塊 |
| 🧪 **因子實驗室** | 12 因子橫截面 IC/ICIR 檢驗，BH 多重檢驗校正，五檔分層收益 |
| 💰 **虛擬盤** | 費率可配，T+1 / 費用 / 滑點約束，盈虧跟蹤 |
| ⌨️ **命令面板** | `Cmd/Ctrl + K` 全域直達任意模組與股票 |
| 🤖 **AI 直連（MCP）** | 內置 MCP 服務端，Claude Desktop / Cursor 可直接查行情、跑 29 策略、算 61 項指標 |
| 🌗 **白天 / 夜間 / 液態玻璃三主題** | 三態循環一鍵切換，令牌化換膚，毛玻璃 `backdrop-filter` + 彩色光斑畫布、零新增依賴，紅漲綠跌三種模式各自保留 |

## 🚀 5 分鐘跑起來

> 💡 不想動手裝？先玩 [**線上體驗版**](https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2)。

```bash
git clone https://github.com/jangviktor-web/NiuCap.git niucap
cd niucap
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python server/run.py
# 打開 http://localhost:8899
```

需要 Python ≥ 3.11。無需任何 API Key。也可一鍵發布到 WorkBuddy 雲平台，或 Docker 自託管（埠 `8899`，數據卷 `./data`）。完整部署教學見[簡體中文 README](README.md)。

## 🧱 技術棧

| 層 | 技術 |
|---|---|
| 後端 | Python 3.11 · FastAPI · uvicorn |
| 數據 | pandas · numpy |
| 存儲 | SQLite（預設）/ MySQL 協議庫（雲端） |
| 前端 | 原生 HTML / CSS / JS · ECharts，零建構步驟 |
| 行情源 | 騰訊 / 新浪 / 同花順 / 東財公開介面，多源互備自動降級 |

## ⚠️ 免責聲明

行情數據來自公開介面，可能存在延遲或錯漏。本工具僅供學習研究，**不構成任何投資建議**。市場有風險，任何依據本工具做出的交易決策，風險與後果由使用者自行承擔。

## 📜 許可證

[MIT](LICENSE)
