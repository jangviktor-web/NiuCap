# STATUS · 牛来选股面板（NiuCap）

> 外置状态锚点。新对话/新 Agent 读本文件即可接手，不必翻历史。
> 最后更新：2026-12-12 01:08

## 项目坐标

- 路径：`/workspace/tick-stock-panel`
- 技术栈：FastAPI（`server/`，端口 8899）+ 单体前端 `web/index.html`（~16255 行，内联 CSS/JS + ECharts）
- 启动：`cd server && python3 run.py 8899`
- 发布链接：`https://ab1dde4ffb5e275c5.app.workbuddy.link/`（平台按 8899 探活，重启进程即完成发布更新）
- Git remote：`github` = github.com/jangviktor-web/NiuCap（默认分支 master）；`origin` = gitee.com/jangviktor/niucap
- 设计口径：红涨绿跌（A股习惯）；币种 ¥；`DESIGN.md` 为设计规范

## 当前状态（2026-12-12 01:08）

- **HEAD** = `8baf054`（Merge github/master）。本轮提交链：`699a715` 玻璃主题 → `bc45f8c` 通达信数据源 → `64ec6ed` STATUS.md → `8baf054` 合并
- **Gitee**：已同步，`origin/master` = `8baf054`（差异 0 0）。本次推送 `b176905..8baf054`，共 30 个提交
- **GitHub**：未 push，本地领先 `github/master` 4 个提交
- **工作区**：干净（全部改动已提交）
- **服务**：PID 101565 运行中，本地 8899 与公网均 HTTP 200
- **国家队数据（2026-12-18 09:44 核对）**：`last_date=20261217`、`covered_date=20261217`、`deep_date=20261217`、`days=1295`、`nav_days=35`（已手动 `refresh(force=True)` 补齐 12-17，沪深各 35 只）
  - ⚠️ 口径注意：沪市 T 日当晚可得，沪深齐备日（深交所日频）实际次日早上才齐全——<b>16:00~16:59 自动窗口里深市当日份额尚未发布</b>，窗口只够把沪市推到 T 日，深市要等到次日窗口才补；且 12-17 进程重启后启动补跑只看 16:45 未做国家队补数，故自动链路上数据停在 12-16 直到手动 force
  - 刷新链（2026-12-18 修复）：交易日 16:00~16:59（每 30 分钟，最多 2 次）→ 缓存有缺口时 02:10~02:50 深夜探测一次 → 交易日 09:05~09:35 早间兜底一次；`refresh()` 幂等按「沪深齐备日 >= 应有数据日」，手动「刷新数据」走 `POST /api/national_team/refresh?force=true`
  - 根因：16:00 窗口只能拿沪市（深交所日频份额次日上午才发布），旧逻辑次日无补数窗口 → 深市缺口跨日堆积；已加早间+深夜探测窗口并手动 force 补齐 12-17
- **复盘涨跌分布空档（2026-12-18 修复）**：12-17 存档 `data.breadth` 八项全 null（`up/down/flat/up_limit/down_limit/up_ratio/turnover_yi/turnover_delta_yi`），但 `/api/market_overview` 的 `changedist` 有真值（07:30 线上实测 `up=2726 down=2615 flat=241 up_limit=50 down_limit=25 turnover_yi=13514.17`）
  - 根因：12-17 15:36 固化时 `review._breadth()` → `westock.changedist()` 返回空/超时（旧实现只调一次、异常吞成 `{}`），`build().ok` 靠指数仍成立，`capture` 照常写库；此后按日幂等不再补数，`_note_vendor` 因 `down_limit is None` 也未写 `breadth_vendor.json`，重算（本地日线）只能得 2726/2616/236/50/25 与真值有差
  - 修复（`server/review.py` + `server/app.py`）：`_breadth()` 失败重试 1 次（1.5s）并打日志；`capture()` 新建存档要求 breadth 要点齐全（`up/down/up_limit/down_limit` 非空），否则推迟到下一轮；已有存档 breadth 为空时在「changedist 仍对应当前数据日」（`_breadth_same_day` = `today == _data_date()`）时才自动补齐；新增 `review.repair_breadth()` 与 `POST /api/review/breadth_repair?date=YYYY-MM-DD`（只补空档、跨日拒绝、不动已有数值）；回填 12-17 并把真值写入 `data/breadth_vendor.json`，`recompute_breadth('2026-12-17')` 得 `2726/2615/241/50/25 total=5582 vendor=true` 与存档一致
  - 验收：`/api/review/history?date=2026-12-17` 存档 breadth 与 07:30 `/api/market_overview` changedist 八项逐项相等；`/api/review/day?date=2026-12-17` 指标 2726/2615/241/50/25、amount 13514、max_height 3；复盘历史抽屉 12-17 显示「上涨/下跌 2726/2615 · 平盘 241 · 涨停/跌停 50/25 · 双口径一致」；`verify_review_guard.py` 25/25 PASS（新增 11 项空档回归）
- **服务守护 + 每日巡检（2026-12-21 起）**：沙箱空闲/活动间会被平台回收重启（PID 1 换新，裸 nohup 进程全灭），12-18 与 12-21 两次因 `run.py` 被杀而线上 500。现由沙箱 supervisord 托管 `scripts/service_daemon.sh`（conf 写在 `<IDE_EDITOR_SERVER_DIR>_run/supervisord-conf/niucap-daemon.conf`）：每 5s 检查 `:8899`，掉线 15s 内自动拉起 `server/run.py`；每小时整点跑一次 `scripts/health_check.py --url https://ab1dde4ffb5e275c5.app.workbuddy.host/`，结果追加到 `data/service_daemon.log`（`巡检 在线 ✅` / `巡检 掉线 ❌ — 失败项`；冷启动 `market_count=0` 记为冷启动中不算掉线）。注册/状态查询：`python3 scripts/service_daemon.py`（`--status` 只看）。旧 `.run/watchdog.sh` 已废弃删除。沙箱完全休眠期间无人值守（唤醒后守护脚本随 supervisord 自动恢复）

- **策略评估预热饿死事件循环（2026-12-23 修复）**：重启后 `eval-prewarm` 后台线程跑 `strategy_eval.evaluate()`（120 交易日 × 9 策略 CPU 密集，约 230s）时几乎不释放 GIL，uvicorn 事件循环被饿死——8899 已监听但 `/api/health`、`/api/auth/me` 全部超时（页面能打开，但 `renderUserArea()` 等 `/api/auth/me` 拿不到返回，登录按钮不出现）。修复：`server/strategy_eval.py` 在每策略每日（15ms）、pattern_score 打分循环每 100 只（4ms）与每日末尾（10ms）主动 `time.sleep` 让出 GIL；实测预热进行中 `/api/auth/me`、`/api/health` 稳定 20~60ms 返回，登录按钮恢复显示。注：预热完成前每个新进程会重跑（上次 14:21 启动的进程被中途杀掉）。
- **README 在线链接改为 sharecode 完整地址（2026-12-23 14:50）**：四个语言 README 的头、徽章、演示说明、云部署章节全部改指 `https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2`，并说明 WorkBuddy 访问控制调整（裸域名 / `.link` 均 403）；GitHub 仓库简介与 Homepage 同步更新，Gitee 同步推送；commit `7138ab6`（GitHub 此前落后 5 个提交，本次一并快进同步）
- **重新发布 + sharecode 访问控制（2026-12-23 14:22）**：沙箱 12-22 12:01 重启清空了 `_run/supervisord-conf`，守护随附目录丢失且 8899 未监听（线上 500）；重新跑 `scripts/service_daemon.py` 注册 supervisord 并拉起服务，再用「发布为应用」skill 重新发布。此次发布启用访问控制，分享链接变为 `https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=...`（不带 sharecode 一律 403）；完整地址写入 `data/site_url`（不入库），`scripts/service_daemon.sh` / `service_daemon.py` 优先读取它；`scripts/health_check.py` 兼容带查询串的地址（拼子路径时保留 `?sharecode=`）
- **备份**：`backup_glass_local_20261211_224402/`、`backup_natdata_20261211_224824/`、`backup_premerge_20261212_004345/`（合并前 4 文件 + MD5SUMS）、`*.bak_*_tdx`

## 已完成的关键工作（近期）

1. **深市份额数据源重构**（`bc45f8c`）：东财 push2 f84 全线不可用导致深市 14 只断更 → 改用内置 `sources/eltdx_source` 的 `finance_batch.zong_gu_ben`（ETF 即总份额，万股 ×10000），pytdx 直连兜底。关键坑：eltdx 服务器池 finance 快照滞后一交易日、`updated_date` 却标当日（159915 标 20261210 实为 12-09 值），故新增 `_tdx_settle_date()` 以缓存为锚、按值反推真实交易日；两路候选校准后取更晚者。幂等口径从 `max(shares)` 改为 `_covered_date()`（沪深 35 只全在），否则深市永远补不上。
2. **玻璃主题（第三态）**（`699a715`）：`light→dark→glass` 三态循环；彩色光斑背景 + `backdrop-filter` 毛玻璃 + 内边缘高光；图表走 `ecv()` 适配；`prefers-reduced-motion` 冻结动画。来源 skill `bilalgursen/liquid-glass`（React/WebGL2 库，仅转化设计语言，无新依赖）。
3. **合并 GitHub 5 提交**（`8baf054`）：`24beca0`「同步在线版液态玻璃」的 `index.html` 与本地**逐字节一致**（26 个 glass 令牌、diff 为 0），是同一改动从在线版回流；实际只带进 4 个 README 多语言主题说明更新，零冲突。
4. **死锁修复上线验证**（`102af20`）：`_expected_date()` 按应有数据日幂等；兜底窗口改区间 `16:00~16:59/23:00~23:59`；显式北京时间 UTC+8；守卫 10 分钟一次。

## 未决 / 待办

- [ ] **GitHub 未 push**：本地领先 `github/master` 4 个提交。沙箱内 GitHub TLS 曾被拦截，可能需网络通路或用户手动推。Gitee 已同步，无需再推
- [ ] 玻璃主题、通达信数据源均未写入 README
- [ ] tag/release 仍停在 `v1.1.1`（用户此前明确暂不更新）
- [ ] 未验证：12-12 深市发布后，守卫能否自动把 12-11 补齐到 35 只（`covered_date` 应推进到 20261211）
- [ ] `pytdx` 依赖 7709 端口，沙箱内 5 台服务器仅 `180.153.18.170` 可达；若生产环境封非标端口，该兜底会静默跳过（深市退回深交所快照）

## 测试现状

核心回归均通过：check_national_team 34/34、check_review 15/15、check_etf_flow 9/9、check_market_phase 25/25、check_gucc 24/24、check_visual_polish 6/6、check_frontend_opt 全通过。

## 接手须知（陷阱）

- `web/index.html` 是巨型单体，改动用精确 Edit，勿整文件覆写。
- 截图脚本运行会覆盖 `shots/` 同名旧图，跑前注意。**提交前务必 `git status` 查 `shots/`**：曾有 3 张图（ETF资金/复盘tab/复盘历史-独立页）被脚本重刷成实时状态（含 AI 降级提示），已用 `git checkout HEAD --` 还原。
- 修改前先备份（项目惯例：`.bak_时间戳_说明` 后缀）。`backup_*/`、`*.bak`、`data/` 均已被 .gitignore 忽略，不会误提交。
- **份额数据日期不能只看 `updated_date`**：通达信（尤其 eltdx 服务器池）的 finance 快照会滞后一交易日却标当日，务必走 `_tdx_settle_date()` 按值反推。
- **沪深发布节奏不同**：上交所 T 日当晚、深交所 T+1。判断"最新可用数据日"要用 `_covered_date()`（沪深齐备），不能用 `max(shares)`。
- 沪市份额用 akshare `fund_etf_scale_sse(date=)`（列名是「基金份额」，非「总份额」）；akshare 1.18.22 的 `fund_etf_scale_szse()` 有 bytes 传参 bug，深市改走通达信。
- `npx`/`git clone` 到 GitHub 可能被 TLS 拦截；`curl` 下载 tarball 通常可用。
- AgentMail：SDK 已装、key 存 `~/.agentmail/config.json`（chmod 600），但沙箱出口 IP 被 CloudFront 403 拦截，当前无法收发。
- 用户习惯：改动先备份、验证后再 commit；tag/release 明确暂不更新；GitHub/Gitee 推送常需其提供凭证。
- **westock CLI 固定 0.0.2（勿升级）**：0.0.3 的 `market-overview` 输出为空、`lhb` 变参，曾因 0.0.2 每日自检自动升级（rollout）导致「市场温度」「牛熊速查」全挂。现固定副本 `/root/.local/bin/westock.0.0.2_stable`（解包后把升级源 `stockbuddy.qq.com` 等长替换为 `127.0.0.1.invalid` 封堵自动升级，sha256 `d6dd72b3…`），`server/westock.py` 优先使用它、`run.py` 设 `WESTOCK_NO_AUTO_UPGRADE=1`；`westock` 默认路径同步为同版本。原版 0.0.2 备份在 `westock.0.0.2_backup_20261218` / `westock.bak`，恢复脚本 `scripts/fix_westock_cli.sh`。
