# NiuCap 部署指南（小白版）

不用懂代码，跟着走。三种部署方式选一种：

## 方式一：WorkBuddy 在线应用（最省事，推荐小白）

1. 打开 https://workbuddy.ai/app ，点「Log in with Google」登录。
2. 新建会话，把这句话发给它：
   > https://github.com/jangviktor-web/NiuCap ，安装到在线应用。克隆后在项目根目录执行 `python3 scripts/deploy_wizard.py --yes` 一键点亮全部模块，完成后给我带 sharecode 的在线地址，并汇报全模块验收结果。
3. 等它跑完（日线灌库约 15–30 分钟），拿到 `https://<应用ID>.app.workbuddy.cc/?sharecode=XXXX` 链接打开即可。
   ⚠️ 链接必须带 `?sharecode=`，去掉会 403。
4. 首次登录：admin / 123456，登录后立刻在后台改掉。

## 方式二：自己电脑本地运行

前提：装好 Python 3.10+（https://www.python.org/downloads/，安装时勾选 Add to PATH）。Windows 把下面命令里的 `python3` 换成 `python`。首次登录：admin / 123456，登录后立刻改。

```bash
git clone https://github.com/jangviktor-web/NiuCap.git
cd NiuCap
python3 scripts/deploy_wizard.py
```

引导程序共 7 步：环境检查 → 装依赖 → 种子股票池 → 一键点亮数据 → 启动服务 → 健康验收 → 完成指引。
每步按回车继续；想先看界面可加 `--skip-bars` 跳过日线灌库（模块数据会不全，之后重跑补齐）。

完成后浏览器打开 http://127.0.0.1:8899 。

## 方式三：云服务器 / 云项目

```bash
git clone https://github.com/jangviktor-web/NiuCap.git
cd NiuCap
python3 scripts/deploy_wizard.py --yes            # 全自动
# 平台要求固定端口时：PORT=8899 python3 scripts/deploy_wizard.py --yes --port 8899
```

## 点亮了什么

代码层兜底已合并进仓库（云环境连不上通达信 eltdx、westock CLI 不可用时自动回落本地计算/腾讯源），
引导程序再自动完成：种子股票池、全市场日线、国家队 ETF 份额净值、复盘历史、当日温度/复盘缓存、
自动更新中心自检（12 个交易日定时任务，默认全开，后台「管理 → 系统配置 → 自动更新」可改）。

## 常见问题

| 现象 | 处理 |
|---|---|
| 模块空白/无法加载 | 重跑 `python3 scripts/one_click_activate.py`，看汇总哪项 FAIL |
| 日线灌库很慢 | 正常，腾讯逐只源约 15–30 分钟；先 `--skip-bars` 看界面 |
| 端口被占 | `python3 scripts/deploy_wizard.py --port 8900` |
| 策略体检第一次打开慢 | 首次全市场回测约 5–10 分钟，之后走缓存 |
| 依赖装不上 | 检查网络/换 pip 镜像；可选依赖（eltdx 等）装不上不影响运行 |
| 更新代码后 | `git pull` 后重跑 `python3 scripts/deploy_wizard.py --yes --skip-bars` |

技术细节与故障排查表：[workbuddy-first-deploy-activation.md](workbuddy-first-deploy-activation.md)
