#!/bin/sh
# 同步并核验本机 Antigravity 已安装的 letsgo 插件版本与仓库清单一致，并在正常同步后刷新仓外 Gemini 导出包。
# 用法：scripts/sync-local-clients.sh [--check-only]
# 环境变量（均可选，用于指定仓库目录、导出目录或替换 agy 可执行文件）：
#   LETSGO_REPO_ROOT      仓库根目录（默认取脚本所在目录的上一级）
#   AGY_BIN               Antigravity CLI 命令或路径（默认 agy；设为空字符串表示跳过）
#   LETSGO_GEMINI_OUT_DIR Gemini 导出包输出目录（默认 ~/.agents/letsgo/generated/gemini；设为空字符串表示跳过）
#   LETSGO_PERSONAL_DIR   本机私人资料目录（默认 ~/.agents/letsgo/personal）

set -eu

CHECK_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --check-only)
      CHECK_ONLY=1
      ;;
    *)
      printf '用法：scripts/sync-local-clients.sh [--check-only]\n' >&2
      exit 1
      ;;
  esac
done

REPO_ROOT=${LETSGO_REPO_ROOT:-$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)}
MANIFEST="$REPO_ROOT/plugins/letsgo/plugin.json"
VERSION=$(python3 -B -c 'import json, sys; from pathlib import Path; print(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")).get("version", ""))' "$MANIFEST")

if ! printf '%s\n' "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'; then
  printf '错误：清单版本号无效：%s\n' "$VERSION" >&2
  exit 1
fi

resolve_bin() {
  raw=$1
  [ -n "$raw" ] || return 1
  case "$raw" in
    */*) [ -x "$raw" ] && printf '%s\n' "$raw" ;;
    *) command -v "$raw" 2>/dev/null ;;
  esac
}

extract_agy_version() {
  python3 -B -c '
import re
import sys

text = sys.stdin.read()
for line in text.splitlines():
    m = re.match(r"^-\s+letsgo\s+\([^)]*?\b([0-9]+\.[0-9]+\.[0-9]+)\b", line)
    if m:
        print(m.group(1))
        sys.exit(0)
'
}

raw_bin=${AGY_BIN-agy}
if ! bin=$(resolve_bin "$raw_bin"); then
  printf 'Antigravity：跳过（未安装 CLI）\n'
  exit 0
fi

if ! list_out=$("$bin" plugin list 2>&1); then
  printf 'Antigravity：失败（无法列出插件：%s）\n' "$list_out" >&2
  exit 1
fi

installed_ver=$(printf '%s\n' "$list_out" | extract_agy_version)
if [ -z "$installed_ver" ]; then
  printf 'Antigravity：跳过（尚未安装 letsgo）\n'
  exit 0
fi

if [ "$CHECK_ONLY" -eq 0 ]; then
  if ! "$bin" plugin install "$REPO_ROOT/plugins/letsgo" >/dev/null; then
    printf 'Antigravity：失败（安装命令执行失败）\n' >&2
    exit 1
  fi
  list_out=$("$bin" plugin list 2>&1) || true
  installed_ver=$(printf '%s\n' "$list_out" | extract_agy_version)
fi

if [ "$installed_ver" != "$VERSION" ]; then
  printf 'Antigravity：失败（当前版本 %s != 目标版本 %s）\n' "${installed_ver:-unknown}" "$VERSION" >&2
  exit 1
fi

printf 'Antigravity：已核验为 %s\n' "$installed_ver"
if [ "$CHECK_ONLY" -eq 1 ]; then
  printf 'Antigravity 核验完成（当前版本 %s）。\n' "$VERSION"
else
  printf 'Antigravity 同步与核验完成（版本 %s），请开启新会话使更新生效。\n' "$VERSION"
  gemini_out=${LETSGO_GEMINI_OUT_DIR-$HOME/.agents/letsgo/generated/gemini}
  if [ -n "$gemini_out" ] && [ -f "$REPO_ROOT/scripts/export_gemini.py" ]; then
    python3 -B "$REPO_ROOT/scripts/export_gemini.py" --repo-root "$REPO_ROOT" --out-dir "$gemini_out"
  fi
fi
