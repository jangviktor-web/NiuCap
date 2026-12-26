# 部署教程与配置

> WorkBuddy 一键发布、数据初始化、.env 配置、默认管理员、登录要求。
> 小白一步步部署见 [DEPLOY_GUIDE.md](DEPLOY_GUIDE.md)，点亮工作流见 [workbuddy-first-deploy-activation.md](workbuddy-first-deploy-activation.md)。

## 📘 部署教程：一键发布到 WorkBuddy 云平台

本面板无需自己买服务器，直接在 WorkBuddy 里一键发布为在线应用，生成形如 `https://<appName>.app.workbuddy.link/` 的分享链接——把链接发给朋友，浏览器打开即用。

### ⚠️ 在线体验链接说明（2026-12 更新）

**WorkBuddy 平台调整了访问机制，在线体验链接现为带访问凭据（sharecode）的完整地址，请整条使用：**

```
https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2
```

| | 地址 | 状态 |
|---|---|---|
| 当前 | `https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2` | ✅ 现在用这个 |
| 旧的裸域名 | `https://ab1dde4ffb5e275c5.app.workbuddy.host/`（不带 `?sharecode=`） | ❌ 返回 403「链接不完整」 |
| 10 月记录里的旧域名 | `*.app.workbuddy.link/` | ❌ 按当前平台访问控制同样需要 sharecode |

如果你打开页面只看到「链接不完整，暂时无法访问」，不是本站下线——是 WorkBuddy 网关要求带 `?sharecode=...` 参数。请复制上面的**完整链接**（包含 `?sharecode=UWKNLEYVZ2`）访问；用完整链接打开一次后，同一浏览器会记住访问状态，之后再点裸域名也能进（换设备/换浏览器需重新用完整链接）。

原因（2026-12-23 实测）：

- 在线应用由 WorkBuddy「发布为应用」托管，应用重启后重新发布时平台为应用启用了**访问控制**：网关要求 `sharecode` 查询参数，不带参数返回 HTTP 403 提示页「链接不完整」，请求不会到达本站。
- 访问参数与网关绑定，属于平台侧的鉴权设计：发布接口的 `shareUrl` 固定返回 `https://ab1dde4ffb5e275c5.app.workbuddy.host/?sharecode=UWKNLEYVZ2`，下线后重发仍是同一个 sharecode，无法在应用代码或发布参数里关闭。
- `workbuddy.host` 与 `workbuddy.link` 两个域名的行为一致：都需要完整 sharecode 链接才能访问。

> **注意**：发布脚本返回的 `verified: true` 只代表应用在沙箱内启动就绪，**不代表分享链接能被外部打开**。每次发布后请用**完整链接**实测一次；想彻底不要 sharecode，只能迁到自有域名/服务器自托管。

### 为什么能直接发布

项目已满足 WorkBuddy 云平台的发布要求，发布脚本（`publish.js`）可自动完成「探测运行时 → 装依赖 → 起服务 → 就绪校验 → 出链接」：

| 平台要求 | 本项目实际情况 |
|---|---|
| 单 HTTP 端口 | `server/run.py` 用 FastAPI + uvicorn 起单端口服务 |
| 读取 `$PORT` | `resolve_port()` 优先读 `os.environ["PORT"]`，默认 `8899` |
| 绑定 `0.0.0.0` | uvicorn `host="0.0.0.0"`，网关可访问 |
| 健康检查 | `GET /api/health` 供就绪探测 |
| 声明依赖 | `requirements.txt`（轻量，无 akshare / mootdx） |

### 发布步骤

1. **打开项目**：在 WorkBuddy 中打开本仓库（已 `git clone` 或导入 `niucap`）。
2. **发起发布**：对助手说「发布为应用」或「publish」。助手会执行发布脚本，等价于：
   ```bash
   node <skill-dir>/scripts/publish.js \
     --dir /workspace/tick-stock-panel \
     --language python \
     --install-cmd "pip install -r requirements.txt" \
     --start-cmd "python server/run.py"
   ```
   > 脚本会注入 `PORT` 环境变量，`server/run.py` 自动监听该端口；`--start-cmd` 不写死端口，交给 `$PORT`。
3. **拿到链接**：脚本输出 JSON，形如
   ```json
   { "shareLink": "https://<appName>.app.workbuddy.host/?sharecode=<码>", "verified": true }
   ```
   把 `shareLink` **整条**（若带 `?sharecode=...` 也要一并保留）发给对方。**不要删掉 `?sharecode=`**——它是访问凭据，缺了对方打开会看到「链接不完整」。
4. **访问**：浏览器打开链接，页面即「牛来选股面板」。首次打开是空库，数据初始化见下方说明。

### 重复发布 / 更新线上

- **同一项目重复发布，保持同一链接**——链接背后的内容会被覆盖，且对所有已拿到链接的人立即生效。
- 本地改完代码后，再对助手说「发布为应用」即可把新版本同步上线；建议先在本地预览确认，避免直接覆盖别人正在看的页面。
- 若 `verified` 为 `false`，稍等几秒再刷新链接（平台就绪有短暂延迟）。

### 下线

对助手说「取消发布 / 下线 / unpublish」，脚本会取消发布并使分享链接失效（破坏性操作，需你明确授权）。

### 云平台注意事项

- **数据临时**：云实例存储通常是临时的，重启 / 重新发布会清空本地 SQLite，需重新同步一次（后台管理 → 运行参数 → 开始同步）。
- 想要**数据常驻、多人共享**，用下方「首次部署必读」的云端 MySQL 协议库方案（填 `TICK_DB_HOST` 等，重启不丢数据）。
- 无需任何 API Key，行情来自腾讯 / 新浪 / 同花顺 / 东财公开接口。

---

## ⚠️ 首次部署必读：数据初始化

为控制仓库体积，**行情数据库（约 270 万行日线）不进 Git**。首次启动服务会**自动建一个空库**——此时页面能打开，但选股 / K 线 / 榜单是空的。两种灌数据方式：

- **本地 SQLite（最简单）**：进入「后台管理 → 运行参数 → 开始同步」，全市场日线约十几秒（走 eltdx 批量源）补齐。
  - 注意：云平台存储通常是临时的，重启会清空，需重新同步一次。
- **云端 MySQL 协议库（数据常驻、多人共享）**：复制 `.env.example` 为 `.env`，填好 `TICK_DB_HOST` 等 6 个变量指向你的 TiDB Cloud / MySQL，重启即自动切换。重启不丢数据，朋友也能直接访问。

---

## ⚙️ 配置（`.env`，可选）

复制 `.env.example` 为 `.env` 按需填写：

- **数据库**：`TICK_DB_HOST` 等 —— 留空用本地 SQLite，填了切云端 MySQL 协议库。
- **每日自动同步**：`TICK_SYNC_BARS_AUTO=1` + `TICK_SYNC_BARS_AT=15:30` + `TICK_SYNC_BARS_COUNT=250` + `TICK_SYNC_BARS_SCOPE=all`。
  - 内置**同步守门三重判断**：工作日 15:00 前不跑全量 / 当日已同步标记 / 抽检覆盖率 ≥90% 跳过，避免重复劳动与误触发。
- **虚拟盘费率**：`TICK_FEE_RATE` / `TICK_STAMP_RATE` 等（仅新用户开户默认值）。
- **舆情巡检时间**：`TICK_SECTOR_AUDIT_AT=21:00` —— 板块舆情规则每日自动巡检的触发时刻（默认 21:00，脏值回落默认）。
- **舆情对账时间**：`TICK_SECTOR_VERIFY_AT=15:30` —— 板块舆情收盘对账的触发时刻（默认交易日 15:30；非交易日不跑，脏值回落默认）。
- **全球信号**：`TICK_GLOBAL_SIGNAL_AT=09:15` + `TICK_GLOBAL_SIGNAL_AT_PM=12:45` + `TICK_GLOBAL_SIGNAL_AI=1` —— 海外源**交易日抓两次**：早盘 09:15（集合竞价开始，抓完约 85s，赶在 09:30 开盘前备好隔夜摘要）+ 午间 12:45（下午开盘前 15 分钟，补覆盖上午才出的消息）。周末与法定节假日不抓。AI 开关：关掉则只抓取展示原文，零 Token 成本；AI 开时额外产出每条要点的利好/利空方向，约 +27% Token。
- **AI 模型（可选）**：`LLM_ENABLED=true` + `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` —— 配好后启用策略解析 AI 增强与个股 AI 深度分析（后台「AI 模型」面板可测连通性）；**不配置则全部自动降级**为规则版解析 / 纯数据摘要。
  - `LLM_DISABLE_THINKING=true`（默认开）—— 关闭推理模型的「思考」步骤。`Agents-A1` 这类思考型模型会把推理过程塞进 `reasoning_content`、真正答案在 `content`，思考还会吃掉 `max_tokens` 预算导致接口超时或返回空（表现为所有 AI 功能降级成纯数据摘要）。打开后请求体附带 `chat_template_kwargs.enable_thinking=false`，让模型直接出答案，调用从分钟级降到秒级。切换到非推理模型且希望保留思考时设 `false`。
- **管理员**：`TICK_ADMIN_USERS=用户名1,用户名2` —— 显式配置后仅名单内用户为管理员；**不设则内置默认管理员账号 `admin`**（见下）。

> `.env` 含数据库密码，**已被 `.gitignore` 排除，切勿提交**。

---

## 🔐 默认管理员账号

**只要 `admin` 在管理员名单内（未配置 `TICK_ADMIN_USERS` 时默认在内，或你显式把它列入），且 `admin` 账号尚不存在，服务首次启动就会自动创建该账号**，开箱即可进后台：

| 项目 | 值 |
|---|---|
| 用户名 | `admin` |
| 密码 | `123456` |

```bash
# 登录后建议立刻改密（后台管理 → 用户 → 重置密码），或显式接管管理员：
TICK_ADMIN_USERS=你的用户名
```

> ⚠️ **安全警告**：`123456` 是极弱默认密码。只要把面板暴露到公网，**任何人都能用 admin/123456 登入后台**。请务必在首次登录后立即修改密码，或用 `TICK_ADMIN_USERS` 指定你自己的管理员用户名（指定后内置默认 admin 即失效）。该账号仅用于「开箱即用」，不应长期保留默认密码。

---

## 🔒 登录要求：哪些功能需要账号（后台可逐项开关）

> **默认值全部「要求登录」，但每一项管理员都能在后台改** —— 见下方「后台配置」。

| 类别 | 是否要登录（默认） | 涉及接口 | 后台开关 |
|---|---|---|---|
| 🎯 条件选股（含高级条件筛选） | **必须登录** | `/api/screener`、`/api/screen/fields` | `TICK_AUTH_REQ_SCREEN` |
| 🌟 一键选股（小白策略） | **必须登录** | `/api/newbie_pick` | `TICK_AUTH_REQ_NEWBIE` |
| 💬 一句话选股 | **必须登录** | `/api/intent_parse` | `TICK_AUTH_REQ_NLPICK` |
| 🔍 策略选股 | **必须登录** | `/api/strategy_scan` | `TICK_AUTH_REQ_STRATEGY` |
| ⏱ 盘中扫描（分钟级全市场） | **必须登录** | `/api/intraday_scan` | `TICK_AUTH_REQ_INTRADAY` |
| 📊 选股结果按需加载指标评级 | **必须登录** | `/api/rating_batch` | `TICK_AUTH_REQ_RATING` |
| 🕸 网格交易计划 | **必须登录** | `/api/grid/plans*` | `TICK_AUTH_REQ_GRID` |
| 💰 虚拟盘 | **必须登录** | `/api/trade/*` | `TICK_AUTH_REQ_PAPER` |
| ✨ AI 深度分析 | **必须登录 + 每日次数配额**（`?refresh=1` 强制重算，缓存命中不扣） | `/api/stock/analyze` | `TICK_AUTH_REQ_STOCKAI` |
| 🧪 因子实验室 AI 解读 | **必须登录 + 每日次数配额**（与 AI 深度分析共用配额池，解读缓存命中不扣） | `/api/factor_lab/explain` | `TICK_AUTH_REQ_FACTORAI` |
| 榜单 / 个股分析 / 多股对比 / 快讯 / 自选股 | 匿名可用 | — | 不在受控模块内 |
| 选股历史存档（只读） | 匿名可读 | `/api/screen/history*` —— 它本来就有「匿名 → 登录」认领链路，拦了反而让老用户此前存的历史查不到 | — |

> 配置项命名统一为 `TICK_AUTH_REQ_<模块名大写>`，例如 `TICK_AUTH_REQ_NEWBIE`；
> 完整清单定义在 `server/config.py` 的 `ACCESS_MODULES`，后台面板会把每个模块的 key 一并显示。

**后台配置**：管理员进入「⚙️ 后台管理 → 🔒 登录权限」，11 个模块各一个开关 ——
勾选＝要求登录，取消＝放开匿名；存进 meta 表，**立即生效、无需重启**，可一键还原到默认值。
优先级与其它运行参数一致：管理页设置 &gt; 环境变量 &gt; 内置默认；**读不到配置时按「要求登录」处理**（宁可多拦一次，不放意外开的口子）。

> ⚠️ 放开的代价要自知：一次条件选股约等于上千次行情拉取，匿名接口没有配额，被脚本刷起来会挤占正常用户的取数。
> 典型放开场景：内网自用、只想让人看盘不想让他算、临时演示。

**✨ AI 深度分析额外有每日次数配额**（它真的烧 Token）：每账号默认每天 **10 次**，
管理员在「⚙️ 后台管理 → 📈 AI 用量」按账号调整（改成 `0` 即停用该账号），
面板同时展示每个账号今日已用次数；每日 0 点自动重置。配额按**尝试次数**扣除 ——
点击即扣、失败不退（LLM 有真实成本）；用完返回 429 并提示恢复时间。
**命中 30 分钟结果缓存不扣配额**（进页自动分析时多数为缓存命中，避免反复进页烧光配额）。

三种未登录情形的行为（刻意区分，不是漏实现）：

1. **用户点按钮** —— 前端先拦一层弹登录框，提示条写明「为什么」（选股一次要扫数千只票、逐只算指标，虚拟盘要长期存档，占用较大算力与存储）＋「登录成功后会自动继续执行」；登录成功自动把刚才那次操作原参数补跑，**不用再点一次**。
2. **绕过页面直接打接口** —— 后端返回 `401 {"detail":"条件选股需要登录后使用"}`（模块名随被拦模块变化），这是真正的边界。
3. **会话过期 / 自动刷新** —— 不弹框打扰（定时器没经过用户），只在结果区放一句「需要登录」＋登录入口。

> **实现要点（改这里之前先看）**：
> 后端统一走 `_require_module_login(request, mod)`（`server/app.py`），`mod` 取自 `config.ACCESS_MODULES`；
> 前端是 `guardScreen(fn, label, mod)`（`web/index.html`），包一层就能复用「拦截 → 登录 → 续跑」。
> 两边共用同一份开关 —— 前端经匿名接口 `/api/access` 读当前策略，**只有显式 false 才放行**（读不到＝上锁）。
> 少了这一步，管理员在后台放开某项，界面却还在拦，开关就成了摆设。

![登录权限后台面板](../shots/admin_access_panel.webp?v=20261213)

![选股登录守卫](../shots/screen_guard_login.webp?v=20261213)

---
