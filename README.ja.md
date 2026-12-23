<div align="center">

<img src="docs/logo.webp" width="180" alt="NiuCap ロゴ" />

# 🐂 NiuCap · 中国A株クオンツ・ダッシュボード

**セルフホスト型A株クオンツ・パネル — 銘柄スクリーニング＋タイミング＋振り返りを一体化**

*29のスクリーニング戦略 · リアルタイム相場 · 連板（連続ストップ高）ラダー · セクターレーダー · 龍虎榜フォローアップ · 2ソース速報 · バックテスト · 仮想取引 · 選股レビューループ · デイリー総括 · ETFフロー監視 · ファクターラボ · 強気/弱気温度計 · ライト/ダーク/リキッドグラスの3テーマ · コマンドパレット*

<br>

<a href="https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2" target="_blank"><img src="https://img.shields.io/badge/%E2%9A%A1%20Live%20Demo-Open%20the%20demo%20site-FF6B35?style=for-the-badge&labelColor=2D2D2D" alt="ライブデモ"></a>

<sub>インストール不要 · 開いてすぐ使える · デモデータはプレビュー用</sub>

<sub>⚠️ WorkBuddy の仕様変更：デモは<b>共有コード付きの完全な URL</b> で開く必要があります（<code>?sharecode=</code> を外すと「リンク不完全」）。完全な URL：<code>https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2</code></sub>

<br>

[![Version](https://img.shields.io/badge/version-v1.1.1-blue.svg)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-green.svg)](https://fastapi.tiangolo.com/)
![No API Key](https://img.shields.io/badge/API%20Key-Not%20required-success.svg)
![Self-hosted](https://img.shields.io/badge/Deploy-Local%20%7C%20Cloud%20%7C%20Docker-orange.svg)

<br>

<sub>🌐 [简体中文](README.md) · [English](README.en.md) · **日本語** · [繁體中文](README.zh-TW.md)</sub>

</div>

<br>

![市場ダッシュボード](docs/screenshots/01-dashboard.webp?v=20261213)

<div align="center">

> `niucap` = 「牛」（A株スラングで急騰株）+ capture。**APIキー不要・100%ローカル。**
>
> 本ページは日本語版です。完全なドキュメント（デプロイ手順・設定・FAQ）は[中国語README](README.md)をご覧ください。

</div>

---

## 🎬 アニメーションデモ

> [デモサイト](https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2)を実際の引けデータで録画したものです。クリックで拡大表示できます。

| | |
| :---: | :---: |
| **🏠 新ホーム — クリーンなライトテーマ**<br>指数・市場温度13次元・騰落分布・マクロ動向を一画面で | **🧭 折りたたみサイドバー — グループ＋フライアウト**<br>ウォッチ / スクリーニング / 分析 / マイの4グループ、アイコンレールに折りたたみ、ホバーでサブメニュー |
| [![新ホーム市場温度](docs/demo/demo-1-home.webp?v=20261213)](docs/demo/demo-1-home.webp?v=20261213) | [![サイドバー折りたたみとフライアウト](docs/demo/demo-2-sidebar.webp?v=20261213)](docs/demo/demo-2-sidebar.webp?v=20261213) |
| **⌨️ コマンドパレット — Ctrl+K で直行**<br>モジュール名や銘柄コードを入力してすぐ移動、例：国家隊トラッカー | **📈 個別株分析 — コード検索でKラインへ**<br>パレットに600519と入力、テクニカル結論・MAチャネル・強弱レーティング |
| [![コマンドパレットで国家隊へ](docs/demo/demo-3-cmdk.webp?v=20261213)](docs/demo/demo-3-cmdk.webp?v=20261213) | [![個別株分析Kライン](docs/demo/demo-4-stock.webp?v=20261213)](docs/demo/demo-4-stock.webp?v=20261213) |
| **🐂 強気/弱気 + 🔥 連板ラダー**<br>0〜100温度計とポジション提案、休場日は直近取引日に自動フォールバック | **📱 モバイル — ボトムナビ＋その他シート**<br>ダッシュボード / スクリーニング / ウォッチ / レビュー / その他、全22モジュールをグループ表示 |
| [![強気弱気と連板ラダー](docs/demo/demo-5-bullbear.webp?v=20261213)](docs/demo/demo-5-bullbear.webp?v=20261213) | [![モバイルボトムナビ](docs/demo/demo-6-mobile.webp?v=20261213)](docs/demo/demo-6-mobile.webp?v=20261213) |

---

## 🎯 NiuCapを使う理由

| | |
|---|---|
| 🔑 **APIキーゼロ、コマンド一つ** | 相場は騰訊 / 新浪 / 同花順 / 東財の公開エンドポイント、センチメント分析はローカル辞書エンジン。登録・課金・レート制限なし。 |
| ⚡ **全市場スキャンが秒単位** | 6ファミリー29戦略（トレンド形態 / 出来高・ストップ高 / 反転・ボラティリティ / パターン類似度 / 古典指標 / 分足）、和集合・積集合の組み合わせ自由。 |
| 🔒 **データは自分の手元に** | ローカルSQLite（またはクラウドMySQL互換DB）、日足データは自分のディスクに保存。 |
| 🧠 **選んだら振り返れる** | スクリーニングは自動保存され、ウィンドウ勝率（09:30–09:50買付・当日引け決済のシミュレーション）や選定後のパフォーマンスを後から確認可能。 |

## ✨ 主な機能

| モジュール | 内容 |
|---|---|
| 🌟 **初心者スクリーニング** | 4プラン（堅実ブルーチップ / 売られ過ぎ反発 / 成長アクティブ / ストップ高ホット）、0〜100の親しみやすさスコアと平易な理由 |
| 🔍 **戦略スクリーニング** | 29戦略、和集合/積集合、全市場を秒単位でスキャン |
| 🎯 **条件スクリーニング** | PER / PBR / 時価総額 / 騰落率 / 回転率フィルター、プリセット、自然言語スクリーニング |
| 📈 **個別株分析** | 日足/週足/月足＋分足Kライン、MA＋ボリンジャー/ドンチャン/ケルトナーチャネル、MACD/RSI/KDJ、60以上の指標、資金フロー、チップ分布、ファンダメンタルズ、AI深掘りカード |
| 🔥 **連板ラダー＋センチメントサイクル** | 連板数グループ化と6段階センチメント（凍結→点火→主上昇→クライマックス→後退→修復） |
| 🎯 **セクターレーダー** | 業界セクターを強さ / 資金 / 幅 / 持続性の4次元でスコアリング |
| 🧪 **バックテスト** | T+1・手数料・印紙税・スリッページ、損切り/利確、ピラミッディング、グリッド＆ウォークフォワード検証 |
| 📊 **市場ダッシュボード** | 6大ランキング＋市場温度（13次元）＋ブレッドス＋マクロ指標＋金相場 |
| 🐯 **龍虎榜フォローアップ** | 掲載理由とD+1 / D+2 / D+5 / D+10の調整後リターン |
| 📰 **2ソース速報** | 新浪7×24＋同花順、重要ニュースのハイライト、センチメントタグ、関連銘柄リンク |
| 🐂 **強気/弱気温度計** | 0〜100点＋6段階ポジション提案、センチメントレーダー、恐怖/強欲指数 |
| 🧪 **ファクターラボ** | 12ファクターのクロスセクションIC/ICIR検定、BH多重検定補正、五分位リターン |
| 💰 **仮想取引** | 手数料設定可能、T+1・スリッページ制約、損益トラッキング |
| ⌨️ **コマンドパレット** | `Cmd/Ctrl + K` で任意のモジュール・銘柄へジャンプ |
| 🤖 **MCP経由のAI連携** | 内蔵MCPサーバー — Claude Desktop / Cursorから相場照会・29戦略実行・61指標計算が可能 |
| 🌗 **ライト / ダーク / リキッドグラス** | 3状態テーマ循環（☀ ライト → 🌙 ダーク → 🪟 グラス）、トークンベース、すりガラス質感の `backdrop-filter`＋カラーグロー背景、依存追加なし、赤上げ緑下げは全テーマで維持 |

## 🚀 5分で起動

> 💡 インストール前にまず[**ライブデモ**](https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2)をお試しください。

```bash
git clone https://github.com/jangviktor-web/NiuCap.git niucap
cd niucap
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python server/run.py
# http://localhost:8899 を開く
```

Python ≥ 3.11 が必要です。APIキーは不要（無料の公開相場ソースのみ）。WorkBuddyクラウドへのワンクリックデプロイ、Dockerセルフホスト（ポート `8899`、データボリューム `./data`）にも対応。詳細は[中国語README](README.md)をご覧ください。

## 🧱 技術スタック

| レイヤー | 技術 |
|---|---|
| バックエンド | Python 3.11 · FastAPI · uvicorn |
| データ | pandas · numpy |
| ストレージ | SQLite（デフォルト）/ MySQL互換DB（クラウド） |
| フロントエンド | 素の HTML / CSS / JS · ECharts — ビルド工程ゼロ |
| 相場ソース | 騰訊 / 新浪 / 同花順 / 東財 公開エンドポイント、マルチソース・フェイルオーバー |

## ⚠️ 免責事項

市場データは公開エンドポイント由来のため、遅延や誤差を含む場合があります。本ツールは学習・研究専用であり、**投資助言ではありません**。市場にはリスクがあり、本ツールを用いた取引判断は自己責任となります。

## 📜 ライセンス

[MIT](LICENSE)
