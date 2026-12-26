#!/usr/bin/env bash
# One-click installer for this repo's Hex customization.
#
# Installs:
#   ~/.config/hex/hex.config.ts
#   ~/Library/Application Support/hex/transform-trust.json
#   zh-cleanup-ollama in dictation_processing.default_mode.transformations
set -euo pipefail

REPO_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_NAME="hex.config.ts"
CONFIG_SRC="$REPO_DIR/$CONFIG_NAME"
CONFIG_DIR="$HOME/.config/hex"
CONFIG_DST="$CONFIG_DIR/$CONFIG_NAME"
SUPPORT_DIR="$HOME/Library/Application Support/hex"
TRUST_DST="$SUPPORT_DIR/transform-trust.json"
TRANSFORM_ID="zh-cleanup-ollama"
MODEL="qwen3.5:4b"
WITH_MODEL=0
OLLAMA_URL="http://127.0.0.1:11434"

usage() {
  cat <<'EOF'
用法: ./install.sh [--with-model]

  --with-model   还启动 Ollama（若需要）并确保 qwen3.5:4b 已下载
  -h, --help     显示这份说明

把本仓库的 Hex 中文清理配置装到当前用户的 Hex：
  - 复制 hex.config.ts 到 ~/.config/hex/hex.config.ts（旧文件会先备份）
  - 写入 ~/Library/Application Support/hex/transform-trust.json，授权 fetch 127.0.0.1
  - 把 zh-cleanup-ollama 加入 Global mode 的 transformations
EOF
}

for arg in "$@"; do
  case "$arg" in
    --with-model) WITH_MODEL=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数: $arg" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "这个仓库按 macOS 的 Hex 路径编写；当前系统 $(uname -s) 不支持。" >&2
  exit 1
fi
if ! command -v hex >/dev/null 2>&1; then
  cat >&2 <<'EOF'
找不到 hex 命令。请先安装 Hex 并启动一次（麦克风/辅助功能授权完成后），再运行本脚本。
  macOS 安装：https://anoma.ly/hex/ 或 brew install --cask anomalyco/tap/hex
EOF
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "找不到 python3：脚本用它合并 Hex 的 JSON 设置。" >&2
  exit 1
fi
if [[ ! -f "$CONFIG_SRC" ]]; then
  echo "找不到 $CONFIG_SRC" >&2
  exit 1
fi

# --- 1. Config file ---------------------------------------------------------
mkdir -p "$CONFIG_DIR" "$SUPPORT_DIR"
if [[ -f "$CONFIG_DST" ]] && ! cmp -s "$CONFIG_SRC" "$CONFIG_DST"; then
  backup="${CONFIG_DST}.bak.$(date +%Y%m%d-%H%M%S)"
  cp -p "$CONFIG_DST" "$backup"
  echo "已备份原来的 $CONFIG_NAME → $backup"
fi
install -m 600 "$CONFIG_SRC" "$CONFIG_DST"
echo "已写入 $CONFIG_DST"

# --- 2. Transform trust hash ------------------------------------------------
# Matches Hex's hash: sha256("hex.config.ts\0" + file bytes + "\0").
HASH="$({ printf '%s\0' "$CONFIG_NAME"; cat "$CONFIG_DST"; printf '\0'; } | shasum -a 256 | awk '{print $1}')"
printf '{"approved":"%s"}\n' "$HASH" > "$TRUST_DST"
chmod 600 "$TRUST_DST"
echo "已写入 ${TRUST_DST}（授权 fetch → 127.0.0.1）"

hex commands check

# --- 3. Hex must be running to write settings -------------------------------
if ! hex status --json >/dev/null 2>&1; then
  echo "Hex 未运行，正在启动..."
  hex start --json >/dev/null 2>&1 || true
  for _ in $(seq 1 30); do
    if hex status --json >/dev/null 2>&1; then break; fi
    sleep 1
  done
fi
if ! hex status --json >/dev/null 2>&1; then
  echo "Hex 仍未就绪。完成 Hex 的首次设置后再运行一次本脚本。" >&2
  exit 1
fi

python3 - "$TRANSFORM_ID" <<'PY'
import json
import subprocess
import sys

transform = sys.argv[1]
get = subprocess.run(
    ["hex", "settings", "get", "dictation_processing.default_mode", "--json"],
    capture_output=True, text=True, check=True,
)
mode = json.loads(get.stdout)["settings"][0]["value"]
transformations = mode.setdefault("transformations", [])
if transform in transformations:
    print(f"Global mode 已包含 {transform}，无需修改")
    raise SystemExit(0)

transformations.append(transform)
set_ = subprocess.run(
    ["hex", "settings", "set", "dictation_processing.default_mode",
     json.dumps(mode, ensure_ascii=False)],
    capture_output=True, text=True,
)
if set_.returncode != 0:
    sys.stderr.write(set_.stderr)
    raise SystemExit(set_.returncode)
print(f"已把 {transform} 加入 Global mode")
PY

# --- 4. Optional Ollama model -----------------------------------------------
has_model() {
  curl -fsS --max-time 2 "$OLLAMA_URL/api/tags" 2>/dev/null \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if any(m.get("name") == sys.argv[1] for m in d.get("models", [])) else 1)' "$MODEL"
}

if [[ "$WITH_MODEL" -eq 1 ]] && ! has_model; then
  if ! curl -fsS --max-time 2 "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then
    if [[ -d /Applications/Ollama.app ]]; then
      echo "正在启动 Ollama..."
      open -a Ollama
      for _ in $(seq 1 20); do
        if curl -fsS --max-time 2 "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then break; fi
        sleep 1
      done
    fi
  fi
  if ! command -v ollama >/dev/null 2>&1; then
    echo "找不到 ollama 命令：请安装 Ollama，然后运行 ollama pull $MODEL" >&2
    exit 1
  fi
  if ! has_model; then
    ollama pull "$MODEL"
  fi
fi

if has_model; then
  echo "Ollama 已有模型 $MODEL"
else
  echo "提醒：尚未检测到 Ollama 的 ${MODEL}。运行：ollama pull $MODEL"
  echo "       或重新运行 ./install.sh --with-model"
fi

echo
echo "完成。Global mode 的 transformations:"
hex settings get dictation_processing.default_mode --json \
  | python3 -c 'import json,sys; m=json.load(sys.stdin)["settings"][0]["value"]; print(" ", m.get("transformations"))'
echo "Ollama 需要保持运行。"
