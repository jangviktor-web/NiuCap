<div align="center">

<img src="docs/logo.webp" width="180" alt="牛来选股面板 Logo" />

# 🐂 牛来选股面板 · Niucap

**本地自托管的 A 股量化「选股 + 择时 + 复盘」一体化面板**

*29 个选股策略 · 实时行情 · 连板梯队 · 题材雷达 · 龙虎榜后验 · 双源快讯 · 策略回测 · 虚拟盘 · 选股复盘闭环 · 每日复盘 · ETF 资金观测 · 因子实验室 · 牛熊温度计 · 白天/夜间/液态玻璃三主题 · 命令面板*

<br>

<a href="https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2" target="_blank"><img src="https://img.shields.io/badge/%E2%9A%A1%20%E5%9C%A8%E7%BA%BF%E4%BD%93%E9%AA%8C-%E6%89%93%E5%BC%80%E6%BC%94%E7%A4%BA%E7%AB%99-FF6B35?style=for-the-badge&labelColor=2D2D2D" alt="在线体验 · 打开演示站"></a>

<sub>免安装 · 打开即用 · 演示环境数据仅供预览</sub>

<br>

<sub>⚠️ 2026-12 在线体验地址：<code>https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2</code>（WorkBuddy 已启用访问凭据，裸链接不带 <code>?sharecode=</code> 会 403；<a href="#-部署教程一键发布到-workbuddy-云平台">原因见下</a>）</sub>

[![Gitee 仓库](https://img.shields.io/badge/Gitee-jangviktor%2Fniucap-C71D23.svg)](https://gitee.com/jangviktor/niucap)
[![Version](https://img.shields.io/badge/version-v1.2.0-blue.svg)](CHANGELOG.md)
![GitHub Stars](https://img.shields.io/github/stars/jangviktor-web/niucap?style=social)
![GitHub last commit](https://img.shields.io/github/last-commit/jangviktor-web/niucap)
![Repo size](https://img.shields.io/github/repo-size/jangviktor-web/niucap)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-green.svg)](https://fastapi.tiangolo.com/)
[![No API Key](https://img.shields.io/badge/API%20Key-不需要-success.svg)](#-5-分钟跑起来)
[![Self-hosted](https://img.shields.io/badge/%E9%83%A8%E7%BD%B2-%E6%9C%AC%E6%9C%BA%20%7C%20%E4%BA%91%E7%AB%AF%20%7C%20Docker-orange.svg)](#-5-分钟跑起来)
[![Mobile](https://img.shields.io/badge/移动端-响应式-9cf.svg)](#-5-分钟跑起来)

<br>

<sub>🌐 **简体中文** · [English](README.en.md) · [日本語](README.ja.md) · [繁體中文](README.zh-TW.md)</sub>

</div>

<br>

<div align="center">

<table><tr>
<td align="center" width="25%">
<b>⚡ 在线体验</b><br>
<sub>免安装，打开就用</sub><br><br>
<a href="https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2" target="_blank"><b>立即体验 →</b></a>
</td>
<td align="center" width="25%">
<b>🚀 5 分钟跑起来</b><br>
<sub>本机 Python / Docker 任选</sub><br><br>
<a href="#-5-分钟跑起来"><b>看步骤 →</b></a>
</td>
<td align="center" width="25%">
<b>☁️ 不想运维？云平台一键发布</b><br>
<sub>零服务器，出分享链接</sub><br><br>
<a href="#-部署教程一键发布到-workbuddy-云平台"><b>看教程 →</b></a>
</td>
<td align="center" width="25%">
<b>🎯 先看它能干什么</b><br>
<sub>16 张实机截图 + 功能说明</sub><br><br>
<a href="#-页面预览"><b>看预览 →</b></a>
</td>
</tr></table>

</div>

<br>

![市场榜单](docs/screenshots/01-dashboard.webp?v=20261213)

<div align="center">

> 仓库名 `niucap`（牛 = capture 牛股，A 股梗）；产品中文名「牛来选股面板」。两者指同一个项目。
>
> **A self-hosted A-share quant dashboard** — screening, limit-up ladder, sector radar, backtesting & paper trading. **No API key. 100% local.**

</div>

---

## 🎬 动态演示

> 以下动图为[在线演示站](https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2)实机录制（真实收盘数据），点击任意一张可查看大图。想亲自试？点上方「在线体验」打开即用，免安装、免注册看盘。

| | |
| :---: | :---: |
| **🏠 新首页 — B 风格清爽浅色**<br>指数、市场温度 13 维、涨跌分布与宏观风向一屏看清 | **🧭 侧栏折叠 — 分组菜单 + 飞出**<br>看盘 / 选股 / 分析 / 我的四组，一键折叠成图标栏，悬停飞出子菜单 |
| [![新首页市场温度](docs/demo/demo-1-home.webp?v=20261213)](docs/demo/demo-1-home.webp?v=20261213) | [![侧栏折叠与飞出菜单](docs/demo/demo-2-sidebar.webp?v=20261213)](docs/demo/demo-2-sidebar.webp?v=20261213) |
| **⌨️ 命令面板 — Ctrl+K 直达**<br>输入「国家」回车跳国家队追踪，模块与股票一起搜 | **📈 个股分析 — 搜代码直达 K 线**<br>命令面板输入 600519，技术面结论、MA 通道与多空评级 |
| [![命令面板跳国家队追踪](docs/demo/demo-3-cmdk.webp?v=20261213)](docs/demo/demo-3-cmdk.webp?v=20261213) | [![个股分析K线](docs/demo/demo-4-stock.webp?v=20261213)](docs/demo/demo-4-stock.webp?v=20261213) |
| **🐂 牛熊速查 + 🔥 连板梯队**<br>0~100 温度与仓位建议，非交易日自动回退最近交易日梯队 | **📱 手机版 — 底部导航 + 更多弹层**<br>榜单 / 选股 / 自选 / 复盘 / 更多，22 个模块分组一屏看全 |
| [![牛熊速查与连板梯队](docs/demo/demo-5-bullbear.webp?v=20261213)](docs/demo/demo-5-bullbear.webp?v=20261213) | [![手机版底部导航](docs/demo/demo-6-mobile.webp?v=20261213)](docs/demo/demo-6-mobile.webp?v=20261213) |

---

## 🎯 为什么用它

<div class="fgrid">

<div class="fcard">
<h4>🔑 零 API Key，一条命令起</h4>
<p>行情全部走腾讯 / 新浪 / 同花顺 / 东财公开接口，情绪分析是本地词典引擎。不注册、不付费、不限流，克隆下来跑起来就能用。</p>
</div>

<div class="fcard">
<h4>⚡ 秒级全市场扫描</h4>
<p>29 个内置策略 + 六类分组（趋势形态 / 量价涨停 / 反转波动 / 形态相似度 / 经典指标 / 分钟级），并集交集自由组合，全市场扫描稳定在秒级。</p>
</div>

<div class="fcard">
<h4>🔒 数据在自己手里</h4>
<p>SQLite 本地库或云端 MySQL 协议库自适应，日线数据落盘自己掌控。不是把隐私交出去的网页版。</p>
</div>

<div class="fcard">
<h4>🧠 选完还能复盘</h4>
<p>每次选股自动存档，事后可回看<b>窗口胜率</b>（模拟 09:30–09:50 买入当日收盘结算）、<b>入选后表现</b>、批量沉淀自选——不靠记性判断策略好坏。</p>
</div>

</div>

---

## 📑 目录

- [动态演示](#-动态演示) · [为什么用它](#-为什么用它) · [功能总览](#-功能总览) · [页面预览](#-页面预览)
- [5 分钟跑起来](#-5-分钟跑起来) · [云项目一键点亮](#️-云项目一键点亮) · [详细文档](#-详细文档)

## ✨ 功能总览

| 模块 | 说明 |
|---|---|
| 🌟 **小白选股** | 完全不懂 K 线也能用：四套方案（稳健白马 / 超跌反弹 / 成长活跃 / 打板热点）一键出结果，每只票给 0~100 友好度评分 + 大白话逐条解释「为什么选它」；**需登录** |
| 🔍 **策略选股** | 29 个内置策略（趋势形态 / 量价涨停 / 反转波动 / 形态相似度 / 经典指标 / 分钟级），支持并集 / 交集组合，秒级扫描全市场；**需登录** |
| 🎯 **条件选股** | PE / PB / 市值 / 涨跌幅 / 换手率 / 成交额自由组合，内置四套预设；底层已升级为**通用筛选引擎**（16 个可筛字段 × 10 个算子），加一个字段只需改一行；还支持**一句话选股**（自然语言 → 条件，如「市盈率小于20，换手率介于3%到15%，名称包含银行」）；另支持**按需加载指标评级**（点「📊 加载指标评级」按当前页计算买入/卖出/中性徽标）；另有分钟级全市场实时扫描。以上选股类功能**需注册登录后使用** —— 点「执行」时弹登录框，登录成功自动续跑刚才那次操作 |
| 📈 **个股分析** | 日/周/月 K 线叠加 MA + 布林 / 唐安奇 / 肯特纳 / 吊灯止损通道；MACD / RSI / KDJ / 成交量；60+ 项技术指标与自动信号；**每项指标附多空评级**（买入=红 / 卖出=绿，由阈值区间实时计算，与「信号事件」相互独立）；关键价位；资金流向 / 筹码分布 / 基本面 / 研报公告；**✨ AI 深度分析卡片**（进页自动分析 + 30 分钟缓存，「大白话」开关切换小白视角，见下方 AI 增强行）；**📊 三表仪表**（震荡 / 总结 / 均线 TradingView 口径五档评级，**1分~1月 八档周期一键切换**且与 K 线图同口径，K 线根数不足时显示「本周期无评级」而非编造结论） |
| 🔥 **连板梯队 + 情绪周期** | 涨停子集取近 12 日 K 线算连板天数（交易日历对齐），按首板 / 2 板 / 3 板 / 4+ 板分组；融合 6 阶段市场情绪（冰点→启动→主升→高潮→退潮→修复） |
| 🎯 **题材雷达** | 行业板块四维评分（强度 / 资金 / 宽度 / 持续）+ 名称归一融合去重，一眼锁定当日最强主线 |
| 🧪 **策略回测** | T+1 / 手续费 / 印花税 / 滑点真实约束，止损止盈、金字塔分批加仓；净值曲线、年化、最大回撤、夏普、卡玛、胜率、盈亏比；网格回测与走查（防过拟合）；自然语言策略描述支持 **✨AI 增强解析**（需 LLM Key，见下方 AI 增强行） |
| 📊 **市场榜单** | 涨幅 / 跌幅 / 成交额 / 换手率 / 市值 / 低估值六大榜单 + 市场温度（**盘中实时综合评分**：集合竞价/盘中/午休/收盘后当日显示合成评分（涨跌家数 / 涨停跌停 / 量能合成 0-60 量表，交易时段每 60s 刷新、收盘后冻结并标「收盘」），盘前/周末/节假日回落西财 13 维盘后评分）+ 市场宽度（**今日实时广度**：涨跌家数 / 涨停跌停，交易时段每 60s 刷新、收盘后冻结；站上 20 日线比例、新高新低、Chop 为 T-1 盘后）+ 市场情绪周期（**实时连板梯队**：高度 / 首板 / 二板 / 晋级率 + 盘中热度 + 今日主线，交易时段每 60s 刷新、收盘后冻结；6 阶段定级为 T-1 盘后）+ **🌐 宏观风向**（降息概率 / 10Y 美债实际利率 / 10Y-2Y 期限利差 / 恐慌指数，同花顺黄金数据中心日更 T-1）+ **🥇 黄金行情**（伦敦金现 / 三家银行积存金 / AU9999 / AUTD 六品种，60s 刷新，涨红跌绿） |
| 🐯 **龙虎榜后验** | 上榜原因 + D+1 / D+2 / D+5 / D+10 复权涨幅，把名单变成绩单 |
| 📰 **双源快讯** | 新浪 7×24 + 同花顺双源互备，30s 缓存，重大红条标记，词典情绪自动打「看涨 / 看跌 / 中性」，关联股票可点跳个股页 |
| 🌐 **全球领先信号** | **交易日**抓两次 64 个海外权威源（半导体设备 / OpenAI / OPEC / 美联储…）聚成中文要点，挂「板块舆情」页：早盘 09:15（赶在开盘前备好隔夜摘要）+ 午间 12:45（补覆盖上午才出的消息）；周末/节假日不抓。**板块归因内容优先**：先扫标题关键词（已校准的中英词表），扫不到才用源的赛道——实测修掉「乌克兰袭击俄炼油厂」错归新能源、「NASA 天文旧闻」错归军工，军工故事数从 14 塌到 1。**方向由 LLM 判**（利好/利空/中性，词表已实测证伪删掉）：`1.6%` 命中的英文词表匹配不上科技媒体口语体标题。**story 合并**：同一通讯社稿被 N 家转只算 1 条并标「N源」；源数按 `1+0.35×log2(N)` 亚线性加权，多源共识再乘到方向权重上。要点带 ↗ 溯源原文，AI 提炼可一键关闭 |
| ⚖️ **多股对比** | 最多 8 只同屏对比价格 / RSI / MACD / KDJ / 量比 / 估值，自动标注组内最优 / 最差；每只票附**指标多空评级徽标**（买/卖/中），「强弱速览」顶部汇总各组评级分布 |
| ⭐ **我的自选** | 自选股分组、成本线、批量盯盘 |
| 🧪 **选股历史存档** | 每次选股自动存档，事后回看：窗口胜率回测（09:30–09:50 买入当日收盘结算）、入选后表现、批量加自选 |
| 📋 **每日复盘 + 复盘历史** | 收盘后（≥15:05）自动固化一份，当天再打开读缓存：四大指数与两市成交额 / 涨跌分布与涨跌停家数 / 涨停梯队（最高板·连板率）/ 板块领涨领跌 / 隔夜外围 10 项；**AI 解读五区块**（情绪定位 · 今日总评 · 主线演变 · 仓位与操作 · 明日变量分级），prompt 喂昨日存档做基线才写得出「较昨日暴增」；独立 tab 按日点开历史存档，看当天完整报告 |
| 💰 **虚拟盘** | 费率可配，盈亏跟踪，T+1 / 费用 / 滑点约束；收盘后自动禁止交易（#103） |
| 📅 **本地交易日历** | 内置 A 股节假日表，休市/补班自动识别，连板天数与选股按交易日对齐（#104）；另与同花顺权威日历**自动对账**，本地判定有偏差会在自检里报警（#107） |
| 🌅 **盘前竞价** | 竞价日（9:15–9:25）展示**我的自选集合竞价**涨幅 / 量比 / 占昨量，以及**短线风向标**全市场竞价基准 + 概念归因标签；休市日自动回落到上一交易日终态并明确标注日期（#106） |
| 💎 **估值五口径** | 个股页并排展示 **PE(TTM) / PE(MRQ) / PB(MRQ) / PS(TTM) / PCF(TTM)**，看清「静态贵还是动态贵」；ETF / 指数自动跳过不显示（#108） |
| 🏦 **ETF 筛选** | 宽基 / 行业 / 主题 ETF 多维筛选 |
| 💧 **ETF 资金观测** | 20 大宽基 / 行业 ETF 当日分钟累计成交额排名（含占比 / 涨跌幅 / 强度条）+ 点行切换单只分钟曲线 + 当日主力净流入榜；**每天 15:15 自动采集一次**（一天一次，避免刷挂数据源）并同步积累份额序列；全页标注**成交口径 ≠ 申赎**，攒够 20 个交易日才开放申赎净流入 |
| 🔔 **监控中心** | 价格 / 涨跌幅 / 自选异动规则与告警 |
| ⌨️ **命令面板** | `Cmd/Ctrl + K` 全局直达任意模块与股票，自带沪深交易时段时钟 |
| 🤖 **AI 直连（MCP）** | 内置 MCP 服务端（纯标准库、零新增依赖），Claude Desktop / Cursor 等 AI 工具可直接查行情、跑 29 策略选股、算 61 项指标、看连板梯队与快讯，还能把结果加进自选；[配置教程 →](docs/MCP-使用说明.md) |
| 🧠 **AI 增强解析与分析** | 需在后台「AI 模型」面板配置 LLM Key（`.env` 亦可）：**① 策略解析 AI 增强** —— 策略回测页的自然语言描述勾选「✨ AI 增强解析」，口语 / 模糊表达（如「赚一成五就收工，跌 7% 认错离场」）也能拆出策略类型、止盈止损、风险偏好，解析结果带 AI 角标；可执行条件恒为规则版，LLM 只增强解释性字段；**② 个股 AI 深度分析**（需登录，每账号每日默认 10 次，后台「📈 AI 用量」可调）—— 个股页**进页自动分析**，聚合行情 + 60 项指标信号 + **资金流 / 筹码** + 所属板块 + 相关快讯**五维数据**，产出综合评分（大数字 + 打分依据）/ 综合概述 / 多空逻辑（引用具体指标数值）/ 亮点 / 风险 / 关注信号（条件式）六维解读；**30 分钟结果缓存**（重复进页命中缓存不消耗配额，点「重新分析」强制刷新）；**「大白话」开关**一键把同一份数据翻成小白语言（不额外消耗）；**③ 小白选股 AI 讲解**（需登录，与 ② 共用配额）—— 小白选股每张结果卡点「✨ AI 讲解」，把「换手率适中」「PE 低于行业」这类机器理由翻译成大白话（「招行是 10759 亿的大块头，市盈率仅 7.1 倍，交易清淡没人瞎炒」），附风格标签（「稳健型蓝筹持有」）和 1~3 条买前注意点；**④ 因子实验室 AI 解读**（需登录，与 ② 共用配额）—— 把 IC/ICIR 检验结果翻译成小白大白话：总览有没有预测力、逐因子讲「算什么 / 能怎么用」、使用注意点，见下方因子实验室章节；LLM 未配置或调用失败时**自动降级**（策略解析回落规则版、个股分析转纯数据摘要、小白讲解展示纯机器理由、因子解读在卡片位置说明原因），不影响使用 |
| 🐂 **牛熊速查** | 把市场温度压成一个 **0~100 分 + 六档仓位建议**：复用上游 13 维按「估值 30 / 资金 25 / 情绪 25 / 技术 20」加权归并，配六段温度条与信号灯（绿=冰点 → 红=疯狂）；**情绪面六维雷达**（情绪 / 赚钱 / 题材 / 龙头 / 轮动 / 趋势）；**温度日序列**每天收盘后自动落库（默认 16:45，`TICK_BULLBEAR_AT` 可改），攒够 2 天起画趋势线并带六档背景色带；**恐贪指数子块**（0-100，越高越贪婪：波动率/换手 10 年分位 + RSI + 宽度/涨跌停比，两融无源跳过）与温度并排展示、语义相反不混算。**分数越高=越热=建议仓位越低**（90+ 疯狂区只配 0~10%，20 以下冰点区才配到 60~80%）——别按字面把高分当买入信号。入口：左侧栏 → 📊 看盘 |
| ⚖️ **股债温度** | 牛熊速查页第二张卡：**沪深300 相对国债ETF 贵还是便宜**。取 `ln(沪深300/国债ETF)` 的 500 日滚动 z 值（可切 1/2/3/5 年）+ **±2σ 通道**，`|z|>1.5` 分便宜/贵；图上是触轨区间填色（上轨上方浅红、下轨下方浅绿），下方给**三区前瞻收益表**与 IC（名义 n 与去重叠 n 并列）。债券腿用 **ETF 价格而非收益率**（无免费源覆盖 2005 起的国债收益率曲线），故与万得「股债利差」**不可对读**；±2σ 实测命中率 9.9%/4.5%，远高于正态 2.3%。只用通达信 `adjust='none'`（qfq 会把 z 偏 0.3）。**只诊断，不出信号**。入口：左侧栏 → 📊 看盘 → ⚖️ 股债温度 |
| 🧱 **沪深300 ETF 规模占比** | 牛熊速查页第三张卡：**被动资金相对流通盘有多大**。主读数=全部沪深300 ETF 合计规模 ÷ 指数**流通市值**（两腿同取腾讯快照，同源同单位）；附**历史百分位表**（全部/近10年/近5年/近3年，510300 口径的近似重建：季报净资产 ÷ 折算流通市值）与**占比 × 指数收盘双轴图**（蓝线占比、红线点位，只比方向不比数值）。季报点不插值、不连到今天——季报之间大额申赎完全看不见（华泰柏瑞单季 888→448 亿份），日频净申购源我们没有，季频是诚实的选择。实测全池 **0.80%**、510300 口径 **0.32%**（历史第 83 百分位，与百分位网独立口径 83.7% 交叉吻合）。口径与局限写在卡内折叠区 |
| 💳 **两融杠杆** | 牛熊速查页第五张卡：两融余额/融资/融券/**杠杆率**（融资余额÷流通市值）+ 2010 年起双轴历史图，数据源东财数据中心（guchacha 同源，实测读数与其完全一致）。恐贪指数因此补上第 6 子指标「两融情绪」（近20日融资余额变化的历史分位——余额绝对值长期通胀，不用绝对值做分位） |
| 🩺 **市场体检** | 牛熊速查页第四张卡：三个「市场结构位置」读数。**全 A 破净率**（PB<1 占比，腾讯批量快照 5585 只一次给全，PB≤0 净资产为负单列不计）；**风格罗盘**（中证500/上证50、创业板指/上证50、中证红利/创业板指三对比值的 250/60 日分位——K 线就有历史，立即可用）；**宽基指数 PE**（腾讯快照当日值）。破净率与 PE 的**历史分位是自建样本**（每天收盘后落一行，攒够 30 天才给分位，不足时明说「攒分位中」）——历史估值没有稳定免费源（乐咕有 WAF、中证接口不稳、理杏仁收费），拿不到就不装作拿到了 |
| 🌗 **白天 / 夜间 / 液态玻璃三主题** | 顶栏按钮三态循环（☀ 白天 → 🌙 夜间 → 🪟 玻璃），选择存 localStorage，首屏内联同步 `data-theme` 不闪错主题；走**令牌而非多套样式**：图表 65 处硬编码色全改读 CSS 变量，三种模式下 tooltip / 轴线 / 网格 / 图例一起换；**默认白天**；液态玻璃是毛玻璃质感（`backdrop-filter` 模糊 + 半透明表面 + 彩色光斑画布，零新增依赖，`prefers-reduced-motion` 下冻结漂移动画）；红涨绿跌语义在三种模式下各自保留，K 线蜡烛色统一不随主题漂 |
| 🧪 **因子实验室** | 横截面 **IC / ICIR** 因子检验：12 个连续因子（动量 / 反转 / 低波 / 超买超卖 / 流动性 / 量能）逐交易日算 Spearman 秩相关，输出 IC 均值 / ICIR / IC>0 占比 / t 值 / **BH 多重检验校正后的 q 值** / 五档分层收益 / 市况分段；**direction 不由人预设，由 IC 符号决定**；**数据不够直接拒绝跑**（有效截面 < 250 个交易日时返回 409 并说明原因，不硬产出噪声结果）；**✨ 一键 AI 解读**：把检验结果翻译成小白大白话（算什么 / 能怎么用 / 注意点）；**个股页另配「因子画像」**（纯本地库计算、不扣配额）：把同一批 12 个因子用在该股票上，给当前值 + 在本股近 750 日中的历史分位——单票没有横截面、算不出 IC，故只做分位不做 IC，两处口径严格一致。入口：左侧栏 → 📈 分析 |
| 🚀 **一键部署** | Python 本机 / WorkBuddy 云平台 / Docker 自托管，任选 |

---

## 🖼 页面预览

> 实机截图（桌面 1440×900，窄屏 390px），按功能分组；**点击任意图片放大**看细节。🔒 为需登录功能。

<p align="center"><a href="docs/screenshots/01-dashboard.webp?v=20261213"><img src="docs/screenshots/01-dashboard.webp?v=20261213" width="100%"/></a></p>

<p align="center"><sub><b>📊 市场榜单 · 首页</b> —— 六大榜单 + 市场温度 13 维画像 + 涨跌分布，左侧栏分组导航（可折叠）</sub></p>

### 📊 总览与看盘

先看市场处在什么位置，再决定动不动手：温度、宽度、连板、题材、快讯一屏齐。

<table>
<tr>
<td width="33%" valign="top"><b>📰 双源快讯</b><br><sub>新浪 7×24 + 同花顺双源互备去重，重大红条、情绪标签（看涨/看跌/中性），并联 Finlight/FreeNews/OkSurf 多源，关联股票点跳个股</sub><br><img src="docs/screenshots/05-news.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🔥 连板梯队</b><br><sub>近 12 日 K 线算连板天数，首板/2板/3板/4+板分组，融合 6 阶段情绪周期</sub><br><img src="docs/screenshots/09-limitup.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🎯 题材雷达</b><br><sub>行业板块四维评分融合去重，实时主线排行</sub><br><img src="docs/screenshots/10-theme.webp?v=20261213" width="100%"/></td>
</tr>
<tr>
<td width="33%" valign="top"><b>🏭 板块舆情</b><br><sub>快讯按板块聚合多空热度，1/3/6/12/24 小时滚动窗口</sub><br><img src="docs/screenshots/17-sector-sentiment.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🐂 牛熊速查 · 白天</b><br><sub>0~100 温度 + 六档仓位建议，情绪六维雷达与温度趋势</sub><br><img src="docs/screenshots/18-bullbear-light.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🩺 市场体检 · 白天</b><br><sub>破净率 / 风格罗盘 / 宽基 PE；自建分位攒够 30 天才显示，不编分位</sub><br><img src="shots/市场体检-明.png?v=20261213" width="100%"/></td>
</tr>
</table>

### 🌟 选股

从完全不懂 K 线到自由组合条件，三条路径出同一批结果、自动存档复盘。

<table>
<tr>
<td width="33%" valign="top"><b>🌟 小白选股 🔒</b><br><sub>不填条件一键选股，四套方案逐条给理由与友好度评分（执行需登录）</sub><br><img src="docs/screenshots/02-newbie.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🔍 策略选股 🔒</b><br><sub>29 个策略六类组织，点击即选、并集/交集秒扫全市场（执行需登录）</sub><br><img src="docs/screenshots/03-strategy.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🎯 条件选股 🔒</b><br><sub>PE/PB/市值/涨跌幅/换手率/成交额自由组合 + 四套预设（执行需登录）</sub><br><img src="docs/screenshots/04-screen.webp?v=20261213" width="100%"/></td>
</tr>
</table>

### 📈 个股、回测与因子

个股结论、真实约束回测、因子检验——数字都附口径，算不出来就明说。

<table>
<tr>
<td width="33%" valign="top"><b>📈 个股分析</b><br><sub>K 线 + 60+ 指标与信号，资金流/筹码/基本面/研报公告</sub><br><img src="docs/screenshots/08-stock.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🧪 策略回测</b><br><sub>T+1/手续费/印花税/滑点真实约束，止损止盈、金字塔加仓，网格与走查防过拟合</sub><br><img src="docs/screenshots/06-backtest.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>📊 三表仪表 · 周期切换</b><br><sub>震荡/总结/均线三组仪表五档评级，1分~1月八档周期与 K 线同状态切换</sub><br><img src="shots/仪表周期-明.png?v=20261213" width="100%"/></td>
</tr>
<tr>
<td width="33%" valign="top"><b>🧪 因子实验室 · 白天</b><br><sub>12 因子 IC/ICIR 检验，BH 校正 q 值，有效截面不足 250 日拒绝跑</sub><br><img src="docs/screenshots/22-factorlab-light.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>✨ AI 解读 · 白天 🔒登录后</b><br><sub>检验结果翻译成小白大白话，数字全来自检验、LLM 只翻译</sub><br><img src="docs/screenshots/24-factorai-light.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>📈 个股因子画像 · 白天</b><br><sub>同批 12 因子给当前值 + 近 750 日历史分位，单票不做 IC</sub><br><img src="docs/screenshots/26-stockfactor-light.webp?v=20261213" width="100%"/></td>
</tr>
</table>

### 🏦 ETF 与资金

申赎口径与成交额口径严格分开，拿不到的历史就不插值装作有。

<table>
<tr>
<td width="33%" valign="top"><b>🏦 国家队 ETF 申赎追踪 · 白天</b><br><sub>35 只汇金系宽基每日净买卖=份额变化×净值，申赎口径与成交额严格分开，篮子≠汇金实际持仓如实标注</sub><br><img src="shots/国家队追踪.png?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🧱 沪深300 ETF 规模占比 · 白天</b><br><sub>合计规模÷流通市值，同源同单位；季报点不插值、不接到今天</sub><br><img src="shots/ETF规模占比v2-明.png?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>ℹ️ 关于</b><br><sub>指标数/策略数后端实时统计，附技术实现、数据源与免责声明</sub><br><img src="docs/screenshots/07-about.webp?v=20261213" width="100%"/></td>
</tr>
</table>

<details>
<summary><b>🌗 白天 / 夜间对照 · 窄屏适配（13 张，点击展开）</b></summary>

三主题走同一套令牌换肤，红涨绿跌跨主题恒定；窄屏 390px 无横向溢出。

<table>
<tr>
<td width="33%" valign="top"><b>🌗 白天模式</b><br><sub>浅色画布（默认），红涨绿跌成立</sub><br><img src="docs/screenshots/20-theme-light.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🌗 夜间模式</b><br><sub>Binance 风格暗色，切一次即记住</sub><br><img src="docs/screenshots/21-theme-dark.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🐂 牛熊速查 · 夜间</b><br><sub>温度色跨主题恒定，不随涨跌色漂移</sub><br><img src="docs/screenshots/19-bullbear-dark.webp?v=20261213" width="100%"/></td>
</tr>
<tr>
<td width="33%" valign="top"><b>🩺 市场体检 · 夜间</b><br><sub>红涨绿跌跨主题恒定，0% 分位照实显示</sub><br><img src="shots/市场体检-暗.png?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🏦 国家队追踪 · 夜间</b><br><sub>图表令牌换肤，份额 T+1 发布、定时主抓+兜底</sub><br><img src="shots/国家队追踪-夜间.png?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>🧱 ETF 规模占比 · 夜间</b><br><sub>轴/网格走图表令牌，61 期横轴动态抽稀</sub><br><img src="shots/ETF规模占比v2-暗.png?v=20261213" width="100%"/></td>
</tr>
<tr>
<td width="33%" valign="top"><b>🧪 因子实验室 · 夜间</b><br><sub>分层条正负用涨跌色，q&lt;0.001 收敛显示</sub><br><img src="docs/screenshots/23-factorlab-dark.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>✨ AI 解读 · 夜间 🔒登录后</b><br><sub>缓存 30 分钟命中不扣配额，与小白讲解共用配额池</sub><br><img src="docs/screenshots/25-factorai-dark.webp?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>📈 个股因子画像 · 夜间</b><br><sub>纯本地计算不扣配额，样本不足不编分位</sub><br><img src="docs/screenshots/27-stockfactor-dark.webp?v=20261213" width="100%"/></td>
</tr>
<tr>
<td width="33%" valign="top"><b>📊 三表仪表 · 夜间</b><br><sub>指针角度与白天一致，周期条一行不换行</sub><br><img src="shots/仪表周期-暗.png?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>📱 三表仪表 · 窄屏</b><br><sub>390px 单行放下 8 档周期，无横向滚动</sub><br><img src="shots/仪表周期-窄屏.png?v=20261213" width="100%"/></td>
<td width="33%" valign="top"><b>⚠️ 三表仪表 · 根数不足</b><br><sub>月线 28 根不够 200 周期均线，显示「本周期无评级」不编结论</sub><br><img src="shots/仪表周期-月线无评级.png?v=20261213" width="100%"/></td>
</tr>
<tr>
<td width="33%" valign="top"><b>🧱 ETF 规模占比 · 窄屏</b><br><sub>390px 主读数与双图不溢出、横轴再抽稀</sub><br><img src="shots/ETF规模占比v2-窄屏.png?v=20261213" width="100%"/></td>
</tr>
</table>

</details>

---
## 🚀 5 分钟跑起来

> 💡 不想动手装？先玩 [**在线体验版**](https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2)，效果满意再回来自建。

### 方式 A：Python 本机（推荐给开发者）

```bash
# Gitee（主仓库，国内更快）
git clone https://gitee.com/jangviktor/niucap.git
# 或 GitHub（双端同步；仓库名 NiuCap，指定目录名保持一致）
git clone https://github.com/jangviktor-web/NiuCap.git niucap
cd niucap
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python server/run.py          # 或 ./deploy.sh（后台常驻 + 可选 Cloudflare 隧道）
# 打开 http://localhost:8899
```

> 需要 Python ≥ 3.11。无需任何 API Key，纯免费公开行情源（腾讯 / 新浪 / 同花顺 / 东财）。

### 方式 B：WorkBuddy 一键发布到云平台（推荐零运维）

本项目已满足云发布要求，在 WorkBuddy 里对仓库说「发布为应用」即可生成可访问的分享链接，无需自己买服务器。完整步骤见下方 **[📘 部署教程](#-部署教程一键发布到-workbuddy-云平台)**。

### 方式 C：Docker 自托管（数据常驻）

仓库未内置 Dockerfile；如需容器化，按 `server/run.py` 暴露的 `8899` 端口自行封装即可，数据卷挂到 `./data`。

### 方式 D：桌面客户端（Windows / macOS / Linux，双击即用）

由 GitHub Actions 三平台在线编译（`Build Desktop` 工作流），产物下发到 Actions artifacts；打 `v*` tag 时自动发布 Release 并附 `SHA256SUMS.txt`：

| 平台 | 产物 | 说明 |
| --- | --- | --- |
| Windows | `NiuCap-Setup-<version>.exe` / `NiuCap-Windows-portable-<version>.7z` | 安装器可选安装目录与数据目录（默认 `%APPDATA%\NiuCap`，配置写入 `%APPDATA%\NiuCap\config.json`）；自动检测并安装 Edge WebView2 Runtime |
| macOS | `NiuCap-macOS-<version>.dmg` | 内含 `.app`（当前未签名/未公证，需右键打开） |
| Linux | `NiuCap-Linux-x64-<version>.tar.gz` | 解压即用（需要系统 WebKitGTK 以显示窗口） |

- 桌面专用文件位于 `desktop/`：`shared/`（启动器、PyInstaller spec、版本生成、自检、种子池）、`windows/`、`macos/`、`linux/`；在线应用代码保持独立。
- 启动器 `desktop/shared/desktop_entry.py` 用 pywebview 内嵌系统 WebView 显示面板；`--server-only --port 8899` 可只跑后端 HTTP（CI 冒烟测试用）。
- 版本号单一来源：tag `v*`（去掉 `v`）、`workflow_dispatch` 输入，或非 tag 构建 `0.0.0-dev+<短SHA>`。
- 数据目录：环境变量 `TICK_DATA_DIR` > `%APPDATA%\NiuCap\config.json` > exe 同目录旧 `config.json` > 平台默认。
- 桌面版默认 SQLite 本地库（不含 `pymysql` 云数据库驱动，云数据库模式请从源码运行）。
- **许可提示**：桌面包内随附的 `eltdx`（通达信批量数据源）为 **Research-Only License，仅限个人学习 / 研究使用，禁止商业使用**；安装向导与本节均已提示，商用请自行替换为合规数据源，或使用不含 `eltdx` 的数据源降级运行（腾讯源）。

---

## ☁️ 云项目一键点亮

![WorkBuddy 一步步部署录屏](docs/demo/deploy-workbuddy.gif)

> 上图为 2026-12-26 实录：新开 WorkBuddy 会话贴项目地址 → 部署引导 7 步自动执行 → 全模块验收 14/14 → 拿到在线地址（全程约 45 分钟，GIF 为阶段截图合成）。高清版：[deploy-workbuddy.mp4](docs/demo/deploy-workbuddy.mp4)

在 WorkBuddy 等云环境首次搭建时，代码层兜底（本地13维/涨跌分布/腾讯源回落/自动更新中心）已合并进仓库，数据初始化一条命令完成：

```bash
python3 scripts/deploy_wizard.py        # 小白引导（7步）
python3 scripts/one_click_activate.py  # 只点亮数据   # 种子池→全市场日线→国家队→复盘历史→温度/复盘缓存→调度自检→验收
```

幂等可重复跑；细节与故障排查见 [docs/workbuddy-first-deploy-activation.md](docs/workbuddy-first-deploy-activation.md)。

小白部署指南（WorkBuddy/本地/云服务器三种方式）：[docs/DEPLOY_GUIDE.md](docs/DEPLOY_GUIDE.md)

## 📚 详细文档

| 文档 | 内容 |
|---|---|
| [部署指南（小白版）](docs/DEPLOY_GUIDE.md) | WorkBuddy / 本地 / 云服务器三种方式一步步部署 |
| [功能详解](docs/features-detail.md) | 牛熊速查、股债温度、ETF 规模占比、三主题、因子实验室、选股复盘闭环 |
| [部署教程与配置](docs/deploy-workbuddy.md) | WorkBuddy 发布、数据初始化、.env 配置、管理员与登录要求 |
| [快速上手示例](docs/usage-examples.md) | API/命令示例与技术栈 |
| [项目说明](docs/project.md) | 目录结构、贡献方式、最近更新、路线图、常见问题 |
| [首次部署点亮工作流](docs/workbuddy-first-deploy-activation.md) | 云环境模块点亮全流程与故障排查 |

## 📜 许可证

见 [LICENSE](LICENSE)。
