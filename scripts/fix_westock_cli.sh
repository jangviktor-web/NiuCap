#!/usr/bin/env bash
# 恢复/固定 westock CLI 0.0.2，并封堵其自动升级源。
#
# 背景：0.0.2 有每日自检自动升级（曾因 rollout 被升到 0.0.3），而 0.0.3 的
# `market-overview` 输出为空、`lhb` 命令变参，直接导致面板「市场温度」
# 与「牛熊速查」不可用。本脚本把 0.0.2 解包后把升级源域名替换为不可解析的
# 占位域名（等长替换，不改变二进制其余部分），安装到固定副本路径；
# server/westock.py 会优先使用该副本，重启服务即生效。
set -euo pipefail

BIN_DIR="${WESTOCK_INSTALL_DIR:-/root/.local/bin}"
STABLE="$BIN_DIR/westock.0.0.2_stable"
TARGET="$BIN_DIR/westock"
CACHE_FILE="/root/.cache/westock/.westock_au_wuji_skillhub.json"
OLD_URL='https://stockbuddy.qq.com/release/skillhub/cli'
NEW_URL='https://127.0.0.1.invalid/release/skillhub/cli'  # 与 OLD_URL 等长（46）

mkdir -p "$BIN_DIR"

# 1) 找到一份 0.0.2 源二进制（按优先级：已有 stable > 备份 > 下载官方 v0.0.2）
SRC=""
for cand in "$STABLE" "$BIN_DIR/westock.0.0.2_backup_20261218" "$BIN_DIR/westock.bak"; do
  if [[ -f "$cand" ]]; then SRC="$cand"; break; fi
done
TMP="$(mktemp)"
trap 'rm -f "$TMP" "$TMP.raw"' EXIT
if [[ -n "$SRC" ]]; then
  cp -p "$SRC" "$TMP.raw"
else
  echo "未找到本地 0.0.2 备份，从官方发布源下载 v0.0.2 ..."
  curl -fsSL "https://stockbuddy.qq.com/release/skillhub/cli/v0.0.2/westock-linux-amd64" -o "$TMP.raw"
fi

# 2) UPX 壳则解包（补丁需作用于未压缩代码段）
if head -c 4 "$TMP.raw" | grep -q "UPX"; then
  if ! command -v upx-ucl >/dev/null 2>&1 && ! command -v upx >/dev/null 2>&1; then
    echo "需要 upx-ucl 解包：apt-get install -y upx-ucl" >&2; exit 1
  fi
  UPX_BIN="$(command -v upx-ucl || command -v upx)"
  "$UPX_BIN" -d "$TMP.raw" -o "$TMP" >/dev/null
else
  cp "$TMP.raw" "$TMP"
fi

# 3) 等长替换升级源域名，阻断自动升级检查（已是封堵态则跳过）
python3 - "$TMP" "$OLD_URL" "$NEW_URL" <<'PY'
import sys
path, old, new = sys.argv[1], sys.argv[2].encode(), sys.argv[3].encode()
assert len(old) == len(new), "域名必须等长"
b = open(path, "rb").read()
cnt = b.count(old)
if cnt == 0 and new in b:
    print("升级源已是封堵态，跳过替换")
elif cnt == 1:
    open(path, "wb").write(b.replace(old, new))
else:
    raise SystemExit(f"升级源 URL 出现次数异常: {cnt}")
PY

# 4) 安装固定副本 + 覆盖默认路径
install -m 755 "$TMP" "$STABLE"
install -m 755 "$TMP" "$TARGET"
rm -f "$CACHE_FILE"

# 5) 自检
VER="$("$STABLE" -v 2>&1)"
echo "$VER"
[[ "$VER" == *"0.0.2"* ]] || { echo "版本校验失败" >&2; exit 1; }
echo "已固定 $STABLE，并封堵自动升级源（$OLD_URL -> $NEW_URL）"
echo "请重启 8899 服务使 server/westock.py 重新加载"
