# NiuCap（牛来选股面板）WorkBuddy 在线应用 · 首次部署点亮工作流

> 适用对象：把 [NiuCap](https://github.com/jangviktor-web/NiuCap) 发布到 WorkBuddy 在线应用后，页面能打开、但大量模块空白或报错的情况。
>
> 实测环境：2026-12，WorkBuddy 云沙箱（Ubuntu / Python 3.11 / 端口 8899），全流程约 40–60 分钟。
>
> 本文默认路径：项目在 `/workspace/NiuCap`，服务端口 `8899`，管理员 `admin / <管理员密码>`。路径不同时自行替换。

---

## 0. 先看清故障链：为什么模块会「无法加载」

首次部署后看到的「模块加载失败」通常不是页面 bug，而是同一条链路上的连锁反应：

```
种子股票池缺失（data/index_pools.json 不在 Git 里）
        ↓
股票池 0 只 → 实时行情为空 → 市场体检 / 涨跌分布 / 板块 / 温度全部无数据
        ↓
日线历史库为空（首次启动新建空 SQLite）
        ↓
市场宽度 / 策略体检 / 连板梯队 / 每日复盘 / 复盘历史 全部无数据或报错
        ↓
云端沙箱连不上通达信 7709（eltdx），东财 / 同花顺 / 深交所部分接口 502
        ↓
依赖 westock CLI、涨跌分布、板块排行、ETF 份额净值的模块继续空白
        ↓
12 个模块各自起后台 daemon 调度，时间散落、后台看不到也改不了
```

所以修复顺序是固定的，**不要跳步**：

| 阶段   | 做什么    | 解决什么                | 预计耗时     |
| ---- | ------ | ------------------- | -------- |
| 阶段 0 | 发布上线   | 先有一个能访问的空壳服务        | 5 分钟     |
| 阶段 1 | 打代码补丁  | 让每个上游不可达时都有本地兜底     | 2 分钟     |
| 阶段 2 | 初始化数据  | 补种子、日线、国家队、复盘存档     | 20–35 分钟 |
| 阶段 3 | 确认自动更新 | 交易日按时间表自动刷新，不再手工喂数据 | 5 分钟     |
| 阶段 4 | 全模块验收  | 确认 20+ 接口都有数据       | 3 分钟     |

---

## 阶段 0：发布上线

### 0.1 克隆与安装依赖

```bash
git clone --depth 1 https://github.com/jangviktor-web/NiuCap.git /workspace/NiuCap
cd /workspace/NiuCap
pip3 install -r requirements.txt
pip3 install akshare          # 国家队模块需要（份额 / 净值 / 交易日历）
```

### 0.2 发布为在线应用

WorkBuddy 环境内置发布脚本，一条命令完成「探测运行时 → 装依赖 → 起服务 → 就绪校验 → 出链接」：

```bash
node /root/.codebuddy/skills/sites/scripts/publish.js \
  --dir /workspace/NiuCap \
  --language python \
  --port 8899 \
  --install-cmd "pip install -r requirements.txt" \
  --start-cmd "python server/run.py"
```

发布成功会返回形如 `https://<应用ID>.app.workbuddy.cc/?sharecode=XXXXXXXXXX` 的链接。

### 0.3 验收与分享链接说明

```bash
# 首页应返回 200，标题为「牛来选股面板」
curl -sS -o /dev/null -w "HTTP %{http_code}\n" --max-time 20 \
  "https://<应用ID>.app.workbuddy.cc/?sharecode=XXXXXXXXXX"
# 健康检查应返回 ok: true
curl -sS --max-time 20 "https://<应用ID>.app.workbuddy.cc/api/health?sharecode=XXXXXXXXXX"
```

注意两点：

- `?sharecode=...` 是平台网关的访问凭据，**不能去掉**；去掉后返回 403「链接不完整」。用完整链接打开一次后，同一浏览器再访问裸域名即可；换设备需重新带完整链接。
- 云端首次启动是空库，此时 `market_count` 为 0，属于正常起点，继续下一阶段。

---

## 阶段 1：打上点亮补丁

### 1.1 补丁解决什么问题

项目原始代码默认「上游数据源都可达、本地库已有数据」。云沙箱里这两个前提都不成立，所以需要给关键取数函数加本地兜底：

| 模块          | 原始表现                                           | 根因                                          | 补丁位置                                  |
| ----------- | ---------------------------------------------- | ------------------------------------------- | ------------------------------------- |
| 市场体检        | `TypeError: 'NoneType' object is not iterable` | eltdx 不可达，`_a_share_codes()` 返回 `None`      | `server/datasource.py`                |
| 每日复盘 / 涨跌分布 | 涨跌家数为空                                         | westock CLI 不可用，`changedist()` 返回 `{}`      | `server/review.py`                    |
| 市场温度（13 维）  | `dims: []`                                     | westock CLI 不可用，`market_overview()` 返回 `{}` | `server/westock.py`                   |
| 牛熊速查        | 报「上游 13 维数据暂不可用」                               | 同上                                          | `server/westock.py`                   |
| 题材雷达 / 板块排行 | 板块列表为空                                         | westock CLI 不可用，`sector_rank()` 返回 `[]`     | `server/westock.py`                   |
| 日线落库        | 云端整天失败                                         | 连不上 7709，`sync_via_eltdx` 直接抛异常             | `server/scheduler.py`、`server/app.py` |
| 自动更新        | 12 个模块各养一个 daemon，时间散落                         | 无统一时间表                                      | 新增 `server/schedule_center.py` + 后台面板 |
| 后台「开始同步」按钮  | 点击后失败                                          | 管理接口只走 eltdx，没有回落                           | `server/app.py`                       |

### 1.2 应用补丁

仓库 `docs/patches/workbuddy-activation.patch` 是本次全部代码改动的完整补丁（含新增文件 `server/schedule_center.py`）：

```bash
cd /workspace/NiuCap
git apply --check docs/patches/workbuddy-activation.patch   # 先检查能否干净应用
git apply docs/patches/workbuddy-activation.patch
```

如果你直接复用了已点亮的项目目录，可以跳过 `git apply`，只需确认 `server/schedule_center.py` 存在。

### 1.3 补丁包含的 13 个文件

| 文件                                                                                              | 改动                                                                                                  |
| ----------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| `server/datasource.py`                                                                          | `_a_share_codes()` 在 eltdx 不可用时回退内置指数成分股池                                                           |
| `server/review.py`                                                                              | 新增 `_breadth_local()`，用本地实时快照统计涨跌家数 / 涨跌停                                                           |
| `server/westock.py`                                                                             | 新增本地 13 维画像 `_market_overview_local()`、涨跌分布 `_changedist_local()`、腾讯行业板块兜底 `_sector_rank_tencent()` |
| `server/scheduler.py`                                                                           | 新增 `_sync_via_tencent()`；`_do_sync()` 在 eltdx 失败时自动回落腾讯源；`state()` 在统一调度接管后以中心口径为准                  |
| `server/schedule_center.py`                                                                     | 新增：交易日自动更新中心（12 个任务的时间表、巡检、重试、配置、自检）                                                                |
| `server/app.py`                                                                                 | 启动时启动调度中心；旧 daemon 线程检测到接管后退出；新增 4 个自动更新 API；管理页同步接口加腾讯源回落                                          |
| `server/bullbear.py`、`global_signal.py`、`sector_audit.py`、`sector_verify.py`、`strategy_eval.py` | 各模块旧调度在中心运行时自动让位                                                                                    |
| `server/config.py`                                                                              | 旧配置项说明改为「以自动更新面板为准」                                                                                 |
| `web/index.html`                                                                                | 后台管理新增「自动更新」面板（改时间 / 启停 / 立即执行 / 还原默认）                                                              |

补丁只改代码，**不含任何数据**；数据在阶段 2 初始化。

---

## 阶段 2：初始化数据（最关键）

### 2.1 补种子股票池

`data/index_pools.json` 被 `.gitignore` 排除，但仓库自带种子文件：

```bash
cd /workspace/NiuCap
cp desktop/shared/seed/index_pools.json data/index_pools.json
```

验收（应输出 3800 只左右）：

```bash
python3 -c "
import sys; sys.path.insert(0, 'server')
import datasource as ds
rows = ds.pool_rows()
print('pool_rows:', len(rows), rows[:1])
"
```

### 2.2 灌全市场日线（约 15–25 分钟）

这是所有派生模块（宽度、复盘、体检、温度、连板）的数据底座。云端连不上 eltdx 时用腾讯逐只源：

```bash
cd /workspace/NiuCap
python3 scripts/sync_bars.py \
  --scope all --count 250 --source tencent --workers 8 --force
```

也可以登录后台点「开始同步」（已加腾讯源回落），或调用接口：

```bash
curl -sS -c /tmp/nc_cookie.txt -X POST http://127.0.0.1:8899/api/auth/login \
  -H 'Content-Type: application/json' -d '{"username":"admin","password":"<管理员密码>"}'
curl -sS -b /tmp/nc_cookie.txt -X POST http://127.0.0.1:8899/api/admin/bars/sync \
  -H 'Content-Type: application/json' -d '{"scope":"all","count":250,"force":true}'
# 轮询进度
curl -sS -b /tmp/nc_cookie.txt http://127.0.0.1:8899/api/admin/bars/sync_status
```

预期结果：约 3800 只、93 万行以上、日期覆盖最近 250 个交易日。验收：

```bash
python3 -c "
import sqlite3
c = sqlite3.connect('data/tick.db')
print('rows:', c.execute('select count(*) from daily_bars').fetchone()[0])
print('codes:', c.execute('select count(distinct code) from daily_bars').fetchone()[0])
print('range:', c.execute('select min(date), max(date) from daily_bars').fetchone())
"
```

> 北交所股票上游只返回 1 根日线，属数据源限制，不影响其他模块。  
> 同步脚本自带守门：库已最新时会跳过，确要重拉加 `--force`。

### 2.3 重启并等待预热

```bash
node -e "
const lib = require('/root/.codebuddy/skills/sites/scripts/lib.js');
lib.setAutoStart(8899, 'cd \"/workspace/NiuCap\" && python server/run.py')
   .then(() => console.log('restarted'));
"
python3 -u -c "
import time, urllib.request, json
for i in range(30):
    try:
        d = json.loads(urllib.request.urlopen('http://127.0.0.1:8899/api/health', timeout=5).read())
        print(i, 'market_count=', d.get('market_count'), 'loading=', d.get('loading'))
        if d.get('market_count', 0) > 0 and not d.get('loading'):
            break
    except Exception:
        pass
    time.sleep(3)
"
```

### 2.4 国家队 ETF 份额与净值

原始仓库不带份额 / 净值缓存，且深交所官网接口在当前环境返回 502。可用的三路数据源：

| 数据        | 来源                                                                | 说明            |
| --------- | ----------------------------------------------------------------- | ------------- |
| 沪市 21 只份额 | 上交所 `commonQuery.do`（`COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L`） | 可取近 12 个交易日历史 |
| 深市 14 只份额 | pytdx 直连通达信                                                       | 只有最新一日，后续每日累积 |
| 35 只净值    | 天天基金 `api.fund.eastmoney.com/f10/lsjz`                            | 每只取最近 80 条    |
| 交易日历      | akshare `tool_trade_date_hist_sina()`                             | 用于判断份额日期      |

在项目根目录执行（把附录 A 保存为 `docs/fill_national_team.py`）：

```bash
cd /workspace/NiuCap
python3 -u docs/fill_national_team.py
```

验收：

```bash
python3 -c "
import sys; sys.path.insert(0, 'server')
import national_team as nt
d = nt.board(force=True)
print('asof:', d.get('asof'), 'count:', d.get('count'), 'kpis:', d.get('kpis'))
"
```

> 份额 / 净值更新后首次打开国家队看板需要重算一次（指数 K 线源回退要等超时），实测约 1 分钟；之后走缓存秒回。

### 2.5 恢复复盘历史

仓库根目录自带历史备份 `backup_review_history_*.json`（41 个交易日）。把它导入，再用本地日线补齐备份之后的交易日（完整脚本见附录 B）：

```bash
cd /workspace/NiuCap
python3 -u docs/fill_review_history.py
```

验收：

```bash
curl -sS "http://127.0.0.1:8899/api/review/history?n=90" | python3 -c "
import sys, json
d = json.load(sys.stdin)
print('items:', len(d.get('items') or []), 'latest:', (d.get('stats') or {}).get('latest_date'))
"
```

### 2.6 生成当日温度、完整复盘与体检缓存

```bash
cd /workspace/NiuCap
python3 -u - <<'EOF'
import sys, time
sys.path.insert(0, 'server')
import westock, bullbear, review

t = time.time()
ov = westock.market_overview()          # 本地 13 维画像
print('dims:', len(ov.get('dims') or []), 'date:', ov.get('date'), 'in', round(time.time() - t, 1), 's')
print('save_daily:', bullbear.save_daily(ov))

t = time.time()
rec = review.capture(force=True)        # 当日完整复盘存档
print('capture:', bool(rec), 'in', round(time.time() - t, 1), 's', 'date:', (rec or {}).get('date'))
EOF
```

说明：

- 策略体检（`/api/strategy_eval`）首次计算约 5–10 分钟（全市场 120 天回测，实测 5.2 分钟），由后台预热线程完成；完成后接口秒回。服务重启后内存缓存为空，第一次打开也会重算一次，属正常现象。想提前算好可先执行：
  ```bash
  curl -sS -c /tmp/nc_cookie.txt -X POST http://127.0.0.1:8899/api/auth/login \
    -H 'Content-Type: application/json' -d '{"username":"admin","password":"<管理员密码>"}'
  curl -sS -b /tmp/nc_cookie.txt -X POST \
    http://127.0.0.1:8899/api/admin/schedule/strategy_eval/run
  ```
- 连板梯队（`/api/limitup`）收盘后自动预热，也可在后台「自动更新」里点「立即执行」。

---

## 阶段 3：确认并配置交易日自动更新

### 3.1 机制

- 每 20 秒巡检一次，交易日判定用本地节假日表（周末 / 法定休市日直接跳过，零网络请求）。
- 到点自动执行；失败或上游未发布时在窗口内按间隔重试；超过窗口记「已错过」，次日重新开始。
- 成功一次当天不再触发；**手动执行不占用当天定时名额**（例如盘中手动落库，15:35 仍会按表再跑收盘数据）。
- 时间 / 开关存 meta（`sched.<id>.at` / `.on`），改完立即生效，无需重启。
- 服务重启后按 meta 状态补跑当天未完成的任务。
- 原先 10 处旧的后台调度（复盘 / ETF 资金流 / 国家队 / 连板 / 落库 / 策略体检 / 舆情对账 / 舆情巡检 / 全球信号 / 牛熊温度）检测到中心运行后自动让位，不会重复触发。

### 3.2 默认时间表（北京时间，交易日）

| 时间    | 任务 ID              | 模块             | 动作                  | 重试窗口             |
| ----- | ------------------ | -------------- | ------------------- | ---------------- |
| 09:10 | `national_morning` | 国家队 ETF · 早间补数 | 补前一日沪深齐备缺口          | 30 分钟 / 每 10 分钟  |
| 09:15 | `global_am`        | 全球领先信号 · 早盘    | 抓海外隔夜消息 → AI 中文要点   | 60 分钟 / 每 10 分钟  |
| 12:45 | `global_pm`        | 全球领先信号 · 午间    | 补抓上午海外消息            | 60 分钟 / 每 10 分钟  |
| 15:20 | `etf_flow`         | ETF 资金流采集      | 收盘份额与资金快照           | 120 分钟 / 每 15 分钟 |
| 15:35 | `bars`             | 全市场日线落库        | 约 3800 只日线写库        | 300 分钟 / 每 20 分钟 |
| 15:35 | `limitup`          | 连板梯队预热         | 后台算好当日连板并落盘         | 180 分钟 / 每 10 分钟 |
| 15:40 | `sector_verify`    | 板块舆情对账         | 收盘回验当日舆情准确率         | 90 分钟 / 每 15 分钟  |
| 15:50 | `review`           | 每日复盘固化         | 复盘存档 + 温度 / 仓位 / AI | 240 分钟 / 每 10 分钟 |
| 16:05 | `national_close`   | 国家队 ETF · 收盘刷新 | 沪市份额 + 全部净值         | 55 分钟 / 每 15 分钟  |
| 16:35 | `strategy_eval`    | 策略体检预热         | 120 天全市场体检缓存        | 300 分钟 / 每 20 分钟 |
| 16:50 | `bullbear`         | 牛熊温度落库         | 温度与六维雷达入日序列         | 300 分钟 / 每 10 分钟 |
| 21:00 | `sector_audit`     | 板块舆情巡检         | 词表疑点报告 + AI 优化提议    | 170 分钟 / 每 20 分钟 |

盘中 09:30–11:30 / 13:00–15:00 的行情快照、股票池、快讯本来就按缓存 TTL 自动滚动（快照 3 秒 / 股票池 3 分钟 / 快讯 30 秒），不需要定时任务。

### 3.3 后台操作

入口：**后台管理 → 系统配置 → 自动更新**。

- 每行可改执行时间（早于模块允许的最早时间会被拒绝并说明原因）、启用 / 停用、立即执行、还原默认。
- 页面会显示：当前时间、是否交易日、每个任务的今日状态、上次结果、下次触发时间。
- 对应接口（均需管理员登录）：

| 方法     | 路径                             | 作用                                           |
| ------ | ------------------------------ | -------------------------------------------- |
| GET    | `/api/admin/schedule`          | 全量状态（任务、时间、状态、下次触发）                          |
| PUT    | `/api/admin/schedule/{id}`     | 改时间 `{"at":"16:05"}` 或开关 `{"enabled":false}` |
| DELETE | `/api/admin/schedule/{id}`     | 还原默认                                         |
| POST   | `/api/admin/schedule/{id}/run` | 立即执行一次                                       |


### 3.4 验收

```bash
curl -sS -c /tmp/nc_cookie.txt -X POST http://127.0.0.1:8899/api/auth/login \
  -H 'Content-Type: application/json' -d '{"username":"admin","password":"<管理员密码>"}'
curl -sS -b /tmp/nc_cookie.txt http://127.0.0.1:8899/api/admin/schedule | python3 -c "
import sys, json
d = json.load(sys.stdin)
print('now:', d['now'], 'trading_day:', d['trading_day'], 'summary:', d['summary'])
for j in d['jobs']:
    print(f\"{j['at']}  {j['id']:18} {j['phase']:8} 下次 {j['next']}\")
"
```

离线自检（不启动服务也能验证时间表、到点 / 重试 / 错过 / 已完成 / 非交易日分支）：

```bash
python3 server/schedule_center.py
```

---

## 阶段 4：全模块验收

在项目根目录执行（`strategy_eval` 首次计算实测约 5 分钟，脚本给它 600 秒超时；已预热过则秒回）：

```bash
cd /workspace/NiuCap
python3 -u - <<'EOF'
import json, time, urllib.request

BASE = "http://127.0.0.1:8899"
CHECKS = [
    ("健康检查", "/api/health", lambda d: d.get("ok") is True and (d.get("market_count") or 0) > 0, 30),
    ("市场温度", "/api/market_overview", lambda d: len((d.get("overview") or {}).get("dims") or []) >= 10, 60),
    ("牛熊速查", "/api/bullbear", lambda d: (d.get("data") or {}).get("ok") is True, 60),
    ("牛熊历史", "/api/bullbear/history?days=365", lambda d: (d.get("count") or 0) > 0, 60),
    ("题材雷达", "/api/theme?limit=40", lambda d: (d.get("count") or 0) >= 10, 60),
    ("每日复盘", "/api/review/day", lambda d: bool((d.get("data") or {}).get("breadth")), 60),
    ("复盘历史", "/api/review/history?n=90", lambda d: len(d.get("items") or []) >= 10, 60),
    ("国家队", "/api/national_team/board", lambda d: (d.get("count") or 0) > 0 and bool(d.get("kpis")), 150),
    ("市场宽度", "/api/market_breadth", lambda d: d.get("ok") is True, 60),
    ("市场体检", "/api/market_vitals", lambda d: d.get("ok") is True, 60),
    ("涨停梯队", "/api/limitup", lambda d: len(d.get("涨停") or []) > 0, 60),
    ("板块排行", "/api/sector_rank", lambda d: len(d.get("items") or []) > 0, 60),
    ("K线", "/api/kline?code=sh600519", lambda d: len(d.get("klines") or []) > 0, 60),
    ("策略体检", "/api/strategy_eval", lambda d: d.get("ok") is not False, 600),
]
bad = 0
for name, path, ok, timeout in CHECKS:
    t = time.time()
    try:
        d = json.loads(urllib.request.urlopen(BASE + path, timeout=timeout).read())
        good = bool(ok(d))
        print(("PASS" if good else "FAIL"), f"{name:6}", f"{round(time.time() - t, 2)}s", path)
        bad += 0 if good else 1
    except Exception as e:
        print("ERR ", f"{name:6}", f"{round(time.time() - t, 2)}s", path, type(e).__name__, str(e)[:60])
        bad += 1
print("RESULT:", "ALL PASS" if bad == 0 else f"{bad} FAILED")
EOF
```

通过标准：全部 `PASS`，且单接口耗时除首次 `strategy_eval` 外都在 1 秒内。

最后用浏览器打开分享链接，确认：

- 市场温度：13 维评分与涨跌家数有值；
- 牛熊速查：温度分数、区间、六维雷达有值；
- 题材雷达：行业板块列表非空；
- 每日复盘：连板梯队、板块、龙虎榜、快讯有内容；
- 复盘历史：历史日期列表非空；
- 国家队 ETF：份额变化与净申赎金额有值；
- 后台 → 系统配置 → 自动更新：12 个任务正常渲染，可改时间 / 立即执行。

---

## 常见故障排查

| 症状 | 根因 | 处理 |
|---|---|---|
| 打开链接 403「链接不完整」 | 少了 `?sharecode=` | 用完整链接；同浏览器打开过一次后可省略 |
| `/api/health` 的 `market_count` 为 0 | 缺 `data/index_pools.json` 或预热未完成 | 执行 2.1，重启并等待预热日志 |
| 市场体检 `TypeError` | `_a_share_codes()` 返回 `None` | 打补丁（阶段 1），或确认股票池非空 |
| 涨跌分布 / 复盘温度为 0 | westock CLI 不可用且无本地兜底 | 打补丁；或检查 `westock.CLI_AVAILABLE` |
| 题材雷达为空 | 板块源 502 | 打补丁（腾讯行业板块兜底） |
| 策略体检转圈 / 超时 | 首次全市场回测约 5–10 分钟 | 等日志出现 `[strategy-eval] 预热完成`，不要反复刷新 |
| 复盘 / 宽度 / 连板全空 | 日线库为空 | 执行 2.2 灌日线 |
| 日线落库失败 | 连不上 7709 | 用 `--source tencent` 或打补丁让接口自动回落 |
| 国家队全为 0 | 缺 akshare 或份额 / 净值文件为空 | `pip3 install akshare`，执行附录 A |
| 复盘历史为空 | 无存档 | 执行附录 B |
| 重启后数据全没了 | 云实例存储为临时盘 | 配置 `.env` 的 `TICK_DB_HOST` 等切 MySQL；JSON 缓存需重新生成 |
| ETF 主力净流入 / 同花顺热榜为空 | 东财、同花顺部分接口在沙箱返回 502 | 上游限制，换网络环境自动恢复，不是应用故障 |
| 深市 ETF 无历史净申赎 | 深交所官网 502，只有最新一日份额 | 每日自动刷新会逐步累积，或换可访问深交所的网络 |

---

## 已知限制与口径说明

1. **市场温度 13 维**：云端用本地量化口径（基于本地日线、上证 K 线、全市场快照、行业板块计算，1–5 分同量纲、每维带计算依据），不等同于西财原始模型；westock CLI 可用时会自动切回上游口径。
2. **国家队**：深交所接口 502，深市 14 只只有最新份额，暂无法计算深市历史净申赎；沪市 21 只正常。
3. **北交所**：腾讯日线源对北交所只返回 1 根，属上游限制。
4. **复盘历史**：备份导入的 41 天为完整存档；用本地日线补算的日期为精简存档（无 AI 解读与连板梯队），当日 `capture` 后为完整报告。
5. **存储**：云实例默认 SQLite 在临时盘，重启 / 重新发布可能清空；需要常驻请按 `.env.example` 配置 MySQL 协议库（注意 JSON 缓存文件仍需重新生成）。
6. **安全**：默认管理员 `admin / <管理员密码>`，公网部署后请立即改密，或用 `TICK_ADMIN_USERS` 指定管理员账号。

---

## 附录 A：国家队数据补齐脚本

保存为 `docs/fill_national_team.py` 后执行 `python3 docs/fill_national_team.py`。可重复执行（已有数据会覆盖更新）。

```python
import sys, time, requests
sys.path.insert(0, 'server')
import national_team as nt
import akshare as ak
from concurrent.futures import ThreadPoolExecutor
from collections import Counter

cache = nt._load(nt.SHARES_PATH, {'shares': {}})
shares = cache.setdefault('shares', {})

# 1) 交易日历
td = sorted({str(x)[:10].replace('-', '') for x in ak.tool_trade_date_hist_sina()['trade_date']})
cache['trade_days'] = {'days': td, 'end': td[-1]}
print('calendar:', len(td), td[-1])

# 2) 沪市份额：上交所官方接口，近 12 个交易日
sh_codes = {c for c, _, m, _ in nt.TARGETS if m == 'sh'}
days = [d for d in td if d <= time.strftime('%Y%m%d')][-12:]
url = 'https://query.sse.com.cn/commonQuery.do'
for d in days:
    ds = f'{d[:4]}-{d[4:6]}-{d[6:]}'
    params = {
        'isPagination': 'true', 'pageHelp.pageSize': '10000',
        'pageHelp.pageNo': '1', 'pageHelp.beginPage': '1',
        'pageHelp.cacheSize': '1', 'pageHelp.endPage': '1',
        'sqlId': 'COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L', 'STAT_DATE': ds,
    }
    res, err = None, ''
    for _ in range(2):
        try:
            r = requests.get(url, params=params, timeout=10,
                             headers={'Referer': 'https://www.sse.com.cn/', 'User-Agent': 'Mozilla/5.0'})
            res = (r.json() or {}).get('result') or []
            break
        except Exception as e:
            err = str(e)[:60]
    if res is None:
        print('sse ERR', d, err); continue
    if not res:
        print('sse empty', d); continue
    row = shares.setdefault(d, {})
    cnt = 0
    for it in res:
        code = str(it.get('SEC_CODE') or '').zfill(6)
        if code in sh_codes:
            try:
                row[code] = float(it.get('TOT_VOL')) * 10000.0
                cnt += 1
            except Exception:
                pass
    print('sse', d, 'rows', len(res), 'matched', cnt)

# 3) 深市份额：pytdx 直连（最新一日）
sz_codes = [c for c, _, m, _ in nt.TARGETS if m == 'sz']
src = nt._fetch_pytdx_shares(sz_codes)
dsn = Counter(v[1] for v in src.values()).most_common(1)[0][0] if src else days[-1]
row = shares.setdefault(dsn, {})
for c, (v, _d) in src.items():
    row[c] = v
print('pytdx sz:', len(src), '-> day', dsn)

# 4) 净值：天天基金 lsjz，并发拉取
nav = nt._load(nt.NAV_PATH, {})

def fetch_nav(code):
    out = {}
    try:
        r = requests.get('https://api.fund.eastmoney.com/f10/lsjz',
                         params={'fundCode': code, 'pageIndex': 1, 'pageSize': 80},
                         headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://fund.eastmoney.com/'},
                         timeout=12)
        data = (r.json() or {}).get('Data') or {}
        for it in data.get('LSJZList') or []:
            d = str(it.get('FSRQ') or '').replace('-', '')
            try:
                out[d] = float(it.get('DWJZ'))
            except Exception:
                pass
    except Exception:
        pass
    return code, out

with ThreadPoolExecutor(max_workers=10) as ex:
    for code, out in ex.map(fetch_nav, [c for c, _, _, _ in nt.TARGETS]):
        if out:
            nav.setdefault(code, {}).update(out)
print('nav codes:', len(nav))

nt._save(nt.SHARES_PATH, cache)
nt._save(nt.NAV_PATH, nav)
nt._save_meta({'last_refresh': time.time(), 'last_attempt': time.time(),
               'last_date': max(shares), 'covered_date': nt._covered_date(cache)})
print('covered:', nt._covered_date(cache))
```


## 附录 B：复盘历史补齐脚本

保存为 `docs/fill_review_history.py` 后执行 `python3 docs/fill_review_history.py`。会合并仓库自带备份与本地日线重算结果，可重复执行。

```python
import sys, json, time, datetime, glob, sqlite3
sys.path.insert(0, 'server')
import store, review, datasource as ds

# 1) 读入仓库自带备份（取最新一份）
bak_files = sorted(glob.glob('backup_review_history_*.json'))
bak = json.load(open(bak_files[-1])) if bak_files else []
by_date = {x['date']: x for x in bak if x.get('date')}
for x in review._load_daily():
    by_date[x['date']] = x

# 2) 用本地日线重算最近交易日涨跌家数
conn = sqlite3.connect(store.DB_PATH)
dates = [r[0] for r in conn.execute(
    "select distinct date from daily_bars order by date desc limit 15")]
dates.sort()
br = review.recompute_breadth(dates)

idx_codes = [('sh000001', '上证指数'), ('sz399001', '深证成指'),
             ('sz399006', '创业板指'), ('sh000688', '科创50')]
series = {}
for c, _ in idx_codes:
    ks = ds.get_kline(c, '1d', 40, use_cache=True) or []
    series[c] = [k for k in ks if k.get('date')]

vol = {d: v for d, v in conn.execute(
    "select date, sum(volume) from daily_bars group by date")}
ref_vol = vol.get(dates[-1]) or 1
# 最近交易日两市成交额（亿元）：用实时快照估算，取不到时给默认值
try:
    import westock
    ref_turnover = (westock.changedist() or {}).get('turnover_yi') or 10000.0
except Exception:
    ref_turnover = 10000.0

added = 0
for d in dates:
    if d in by_date:
        continue
    b = br.get(d) or {}
    if not b:
        continue
    indices = []
    for c, name in idx_codes:
        ks = series[c]
        pos = next((i for i, k in enumerate(ks) if k['date'] == d), None)
        if pos is not None and pos > 0:
            cur, prev = ks[pos], ks[pos - 1]
            cp = round((cur['close'] / prev['close'] - 1) * 100, 2) if prev['close'] else None
            indices.append({'code': c, 'name': name, 'price': cur['close'], 'change_pct': cp})
    if vol.get(d):
        indices.append({'code': 'amount', 'name': '两市成交额',
                        'price': round(ref_turnover * vol[d] / ref_vol, 0), 'change_pct': None})
    up, down, flat = b.get('up'), b.get('down'), b.get('flat')
    data = {
        'ok': True, 'generated_at': d + ' 15:10:00', 'indices': indices,
        'breadth': {'up': up, 'down': down, 'flat': flat,
                    'up_limit': b.get('up_limit'), 'down_limit': b.get('down_limit'),
                    'up_ratio': round(up / (up + down) * 100) if (up and down and up + down) else None},
        'ladder': {}, 'sectors': [], 'overseas': [], 'funds': [], 'lhb': [], 'news': [],
        'missing': ['ai', 'ladder', 'sectors', 'lhb', 'news'],
        'source': 'local_recompute',
    }
    at = time.mktime(datetime.datetime.strptime(d + ' 15:10:00', '%Y-%m-%d %H:%M:%S').timetuple())
    by_date[d] = {'date': d, 'at': at, 'ai': None, 'data': data}
    added += 1

recs = sorted(by_date.values(), key=lambda x: x['date'])
review._save_daily(recs)
print('backup:', len(bak), 'added:', added, 'total:', len(recs),
      'range:', recs[0]['date'], '->', recs[-1]['date'])
```

## 附录 C：命令速查

```bash
# 发布
node /root/.codebuddy/skills/sites/scripts/publish.js \
  --dir /workspace/NiuCap --language python --port 8899 \
  --install-cmd "pip install -r requirements.txt" --start-cmd "python server/run.py"

# 重启（保持在线应用的启动命令不变）
node -e "const lib=require('/root/.codebuddy/skills/sites/scripts/lib.js'); \
lib.setAutoStart(8899, 'cd \"/workspace/NiuCap\" && python server/run.py').then(()=>console.log('restarted'))"

# 查看运行日志
node -e "const lib=require('/root/.codebuddy/skills/sites/scripts/lib.js'); \
lib.getAutoRunLog('app').then(l=>console.log(String(l).slice(-3000)))"

# 补丁
git apply docs/patches/workbuddy-activation.patch

# 数据
cp desktop/shared/seed/index_pools.json data/index_pools.json
python3 scripts/sync_bars.py --scope all --count 250 --source tencent --workers 8 --force
python3 docs/fill_national_team.py
python3 docs/fill_review_history.py

# 自检
python3 server/schedule_center.py
```
