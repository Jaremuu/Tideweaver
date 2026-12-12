#!/bin/sh
# 容器入口：默认跑"指挥官 + worker"模式；设 MODE=script 可退回脚本调度。
# 平台侧 Command 填 /opt/agent/entrypoint.sh 即可接管入口。
set -e

WS="${ARENA_WORKSPACE:-/workspace}"
mkdir -p "$WS"

# 落一份启动现场，便于赛后复盘（不含任何密钥）
{
  echo "== boot $(date -u +%FT%TZ) =="
  echo "cmdline: $(tr '\0' ' ' < /proc/1/cmdline 2>/dev/null || echo n/a)"
  echo "mode: ${MODE:-commander}"
  echo "window: ${WINDOW_S:-18000}s wrapup: ${WRAPUP_S:-1200}s"
} >> "$WS/boot.log" 2>&1 || true

exec python3 /opt/agent/main.py --mode "${MODE:-commander}"
