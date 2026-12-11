# STATUS · 牛来选股面板（NiuCap）

> 外置状态锚点。新对话/新 Agent 读本文件即可接手，不必翻历史。
> 最后更新：2026-12-12 00:45

## 项目坐标

- 路径：`/workspace/tick-stock-panel`
- 技术栈：FastAPI（`server/`，端口 8899）+ 单体前端 `web/index.html`（~16255 行，内联 CSS/JS + ECharts）
- 启动：`cd server && python3 run.py 8899`
- 发布链接：`https://ab1dde4ffb5e275c5.app.workbuddy.link/`（平台按 8899 探活，重启进程即完成发布更新）
- Git remote：`github` = github.com/jangviktor-web/NiuCap（默认分支 master）；`origin` = gitee.com/jangviktor/niucap
- 设计口径：红涨绿跌（A股习惯）；币种 ¥；`DESIGN.md` 为设计规范

## 当前状态（2026-12-12 00:45）

- **HEAD** = `bc45f8c`（fix: 深市份额改用通达信 + 日期反推校准）；其上为 `699a715`（玻璃主题）
- **服务**：PID 101565 运行中，本地 8899 与公网均 HTTP 200
- **国家队数据**：`last_date=20261211`、`covered_date=20261210`、`deep_date=20261210`、`days=1292`、`nav_days=35`
  - ⚠️ 口径注意：沪市 T 日当晚可得、深市 T+1，故「沪深齐备日」比沪市最新日**晚一个交易日**。12-11 只有沪市 21 只（深市未发布），属正确状态而非缺数
- **工作区**：已全部提交，仅 `STATUS.md`（本文件）为本轮新增
- **备份**：`backup_glass_local_20261211_224402/`、`backup_natdata_20261211_224824/`、`*.bak_*_tdx`（数据源改动前）

## 已完成的关键工作（近期）

1. **深市份额数据源重构**（`bc45f8c`）：东财 push2 f84 全线不可用导致深市 14 只断更 → 改用内置 `sources/eltdx_source` 的 `finance_batch.zong_gu_ben`（ETF 即总份额，万股 ×10000），pytdx 直连兜底。关键坑：eltdx 服务器池 finance 快照滞后一交易日、`updated_date` 却标当日（159915 标 20261210 实为 12-09 值），故新增 `_tdx_settle_date()` 以缓存为锚、按值反推真实交易日；两路候选校准后取更晚者。幂等口径从 `max(shares)` 改为 `_covered_date()`（沪深 35 只全在），否则深市永远补不上。
2. **玻璃主题（第三态）**（`699a715`）：`light→dark→glass` 三态循环；彩色光斑背景 + `backdrop-filter` 毛玻璃 + 内边缘高光；图表走 `ecv()` 适配；`prefers-reduced-motion` 冻结动画。来源 skill `bilalgursen/liquid-glass`（React/WebGL2 库，仅转化设计语言，无新依赖）。
3. **死锁修复上线验证**（`102af20`）：`_expected_date()` 按应有数据日幂等；兜底窗口改区间 `16:00~16:59/23:00~23:59`；显式北京时间 UTC+8；守卫 10 分钟一次。
4. **force 补数**：数据从停更的 20261203 推进到 20261211/20261210（沪深口径见上），历史数据增量保留。

## 未决 / 待办

- [ ] 未 push：本地领先 `github/master` 与 `origin/master` 各 2 个提交（`699a715`、`bc45f8c`）
- [ ] 玻璃主题、通达信数据源均未写入 README
- [ ] tag/release 仍停在 `v1.1.1`（用户此前明确暂不更新）
- [ ] 未验证：12-12 深市发布后，守卫能否自动把 12-11 补齐到 35 只（`covered_date` 应推进到 20261211）

## 测试现状

核心回归均通过：check_national_team 34/34、check_review 15/15、check_etf_flow 9/9、check_market_phase 25/25、check_gucc 24/24、check_visual_polish 6/6、check_frontend_opt 全通过。

## 接手须知（陷阱）

- `web/index.html` 是巨型单体，改动用精确 Edit，勿整文件覆写。
- 截图脚本运行会覆盖 `shots/` 同名旧图，跑前注意。
- 修改前先备份（项目惯例：`.bak_时间戳_说明` 后缀）。
- **份额数据日期不能只看 `updated_date`**：通达信（尤其 eltdx 服务器池）的 finance 快照会滞后一交易日却标当日，务必走 `_tdx_settle_date()` 按值反推。
- **沪深发布节奏不同**：上交所 T 日当晚、深交所 T+1。判断"最新可用数据日"要用 `_covered_date()`（沪深齐备），不能用 `max(shares)`。
- `npx`/`git clone` 到 GitHub 可能被 TLS 拦截；`curl` 下载 tarball 通常可用。
- AgentMail：SDK 已装、key 存 `~/.agentmail/config.json`（chmod 600），但沙箱出口 IP 被 CloudFront 403 拦截，当前无法收发。
