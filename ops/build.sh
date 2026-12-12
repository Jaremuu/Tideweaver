#!/usr/bin/env bash
# 构建并打包 Harness 镜像（平台要求：tar / tar.gz / tgz，单包 ≤ 3 GB）
#
# 在有 Docker 的 Linux（或 Docker Desktop）上跑：
#   bash ops/build.sh                 # 默认 tag tideweaver:v1
#   TAG=tideweaver:v2 bash ops/build.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TAG="${TAG:-tideweaver:v1}"
OUT="${ROOT}/dist"
LIMIT_BYTES=$((3 * 1024 * 1024 * 1024))

mkdir -p "$OUT"

# 密钥扫描闸门：make-package.ps1 有这道检查，Linux 主路径以前没有。
# 命中真实凭据形态就中止 —— 镜像一旦上传就是公开分发物。
echo "== 密钥扫描（arena_pat_ / sk- / BENCHMARK_TOKEN= 明文）=="
if grep -rInE '(arena_pat_[A-Za-z0-9_-]{16,}|\bsk-[A-Za-z0-9]{24,}|BENCHMARK_TOKEN=[A-Za-z0-9])' \
     "${ROOT}/agent" "${ROOT}/contracts" 2>/dev/null; then
  echo "!! 上面这些文件里疑似有真实凭据，先清掉再构建" >&2
  exit 2
fi
echo "   扫描通过"

echo "== 构建 $TAG（linux/amd64）=="
docker build \
  --platform linux/amd64 \
  -f "${ROOT}/agent/Dockerfile" \
  -t "$TAG" \
  "${ROOT}/agent"

echo "== 体积检查（未压缩）=="
docker image inspect "$TAG" --format '{{.Size}}' | awk '{printf "image size: %.2f GiB\n", $1/1024/1024/1024}'

PKG="${OUT}/$(echo "$TAG" | tr '/:' '__').tar.gz"
echo "== 导出 $PKG =="
docker save "$TAG" | gzip -9 > "$PKG"

SIZE=$(wc -c < "$PKG")
printf "package: %.2f GiB  (%s bytes)\n" "$(echo "$SIZE" | awk '{print $1/1024/1024/1024}')" "$SIZE"
if [ "$SIZE" -gt "$LIMIT_BYTES" ]; then
  echo "!! 超过平台 3 GiB 上限，需要裁剪（见下方提示）" >&2
fi

echo "== sha256 =="
sha256sum "$PKG" | tee "${PKG}.sha256"

cat <<'TIP'

上传到平台的步骤：
  1. 打开「新建镜像」→ 手动上传 → 把上面这个 tar.gz 拖进去
  2. 名称：tideweaver-v1（不填则用文件名）
  3. 包内镜像（可选）：tideweaver:v1（包里只有一个镜像时可不填）
  4. 上传后平台会立刻拉取并推送 TCR；只有推送成功才能被"新建狩猎镜"选中

超过 3 GiB 时的裁剪顺序（从最不痛到最痛）：
  - 去掉 gdb 的 debug 符号：apt-get install --no-install-recommends gdb-minimal 或后置 strip
  - pwntools 换成按需安装（把 pip 层合并、清 pip 缓存：pip --no-cache-dir 已做）
  - z3-solver 单独一层，失败不阻塞（本 Dockerfile 已用 `|| true`）
  - 删除 npm 缓存：npm cache clean --force（构建末尾加一行）
  - 最终手段：去掉 gdb，改用 pwntools + ropper 的纯 python 路线
TIP
