#!/usr/bin/env bash
set -euo pipefail

IMAGE="${1:-atlas-cli-bridge:0.3.0}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${TMPDIR:-/tmp}/${IMAGE//[:\/]/-}.tar"

command -v buildctl >/dev/null || {
  echo "缺 buildctl。装法（独立二进制，自带 runc）：" >&2
  echo "  VER=v0.33.0" >&2
  echo "  curl -sL https://github.com/moby/buildkit/releases/download/\$VER/buildkit-\$VER.linux-amd64.tar.gz \\" >&2
  echo "    | tar xz -C /usr/local" >&2
  exit 1
}

if ! buildctl debug workers >/dev/null 2>&1; then
  echo "==> 启动 buildkitd"
  buildkitd --oci-worker=true --containerd-worker=false >/tmp/buildkitd.log 2>&1 &
  for _ in $(seq 1 30); do
    buildctl debug workers >/dev/null 2>&1 && break
    sleep 1
  done
  buildctl debug workers >/dev/null 2>&1 || { echo "buildkitd 起不来，看 /tmp/buildkitd.log" >&2; exit 1; }
fi

echo "==> 构建 ${IMAGE}"
buildctl build \
  --frontend dockerfile.v0 \
  --local "context=${ROOT}" \
  --local "dockerfile=${ROOT}/docker/bridge" \
  --output "type=oci,dest=${OUT},name=${IMAGE}"

echo "==> 导入 k3s containerd"
k3s ctr images import "${OUT}"
rm -f "${OUT}"

if crictl inspecti -q "docker.io/library/${IMAGE}" >/dev/null 2>&1; then
  echo "==> 就绪：docker.io/library/${IMAGE}"
else
  echo "导入后仍查不到镜像：docker.io/library/${IMAGE}" >&2
  exit 1
fi
