#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

if [ -z "${ATLAS_SERVER:-}" ] && [ -r /etc/kubernetes/admin.conf ]; then ATLAS_SERVER=local; fi
TARGET="${ATLAS_SERVER:-root@192.168.0.112}"
on_server() { if [ "$TARGET" = local ]; then bash -c "$1"; else ssh "$TARGET" "$1"; fi; }
if [ "$TARGET" = local ]; then
  PROXY="${BUILD_PROXY-}"
else
  PROXY="${BUILD_PROXY-http://host.docker.internal:58591}"
fi
PROXY_ARGS=()
[ -z "$PROXY" ] || PROXY_ARGS=(--build-arg "HTTP_PROXY=$PROXY" --build-arg "HTTPS_PROXY=$PROXY"
                               --build-arg "http_proxy=$PROXY" --build-arg "https_proxy=$PROXY")

spec() {
  case "$1" in
    bridge)    echo "atlas-cli-bridge:0.4.0-amd64|atlas-cli-bridge:0.4.0|docker/bridge/Dockerfile|." ;;
    sandbox)   echo "atlas-sandbox:dev-amd64|atlas-sandbox:dev|docker/sandbox/Dockerfile|docker/sandbox" ;;
    csi)       echo "atlas-csi-s3:0.43.7-amd64|atlas-csi-s3:0.43.7|docker/csi-s3/Dockerfile|docker/csi-s3" ;;
    egress)    echo "atlas-egress:release-1.1.1-amd64|atlas-egress:release-1.1.1|docker/egress/Dockerfile|docker/egress|baseline" ;;
    egress-cli) echo "atlas-egress-cli:release-1.1.1-amd64|atlas-egress-cli:release-1.1.1|docker/egress/Dockerfile|docker/egress|proxy" ;;
    sandbox-browser) echo "atlas-sandbox-browser:dev-amd64|atlas-sandbox-browser:dev|docker/browser/Dockerfile.sandbox|." ;;
    cli-browser) echo "atlas-cli-browser:0.4.0-amd64|atlas-cli-browser:0.4.0|docker/browser/Dockerfile.cli|." ;;
    seatunnel) echo "atlas-seatunnel:2.3.13-amd64|atlas-seatunnel:2.3.13|docker/seatunnel/Dockerfile|docker/seatunnel" ;;
    *) echo "未知镜像 $1" >&2; exit 1 ;;
  esac
}

THIRD=(
  docker.io/library/postgres:16-alpine
  docker.io/library/redis:7-alpine
  docker.io/qdrant/qdrant:v1.19.1
  docker.io/otel/opentelemetry-collector:0.160.0
  registry.k8s.io/sig-storage/csi-node-driver-registrar:v2.16.0
  sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/server:release-1.1.1
  sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/controller:release-1.1.1
  sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/execd:release-1.1.1
  sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/egress:release-1.1.1
)
[ -n "${ATLAS_OBSERVABILITY:-}" ] || ATLAS_OBSERVABILITY="$(set -a; [ ! -f .env ] || . ./.env; printf '%s' "${ATLAS_OBSERVABILITY:-full}")"
[ "$ATLAS_OBSERVABILITY" = none ] || THIRD+=(
  docker.io/jaegertracing/jaeger:2.21.0
  docker.io/clickhouse/clickhouse-server:25.8
  docker.io/langfuse/langfuse:3
  docker.io/langfuse/langfuse-worker:3
)
[ -n "${ATLAS_DATAPLATFORM:-}" ] || ATLAS_DATAPLATFORM="$(set -a; [ ! -f .env ] || . ./.env; printf '%s' "${ATLAS_DATAPLATFORM:-off}")"
[ "$ATLAS_DATAPLATFORM" != on ] || THIRD+=(
  docker.io/starrocks/fe-ubuntu:4.1.9
  docker.io/starrocks/cn-ubuntu:4.1.9
)
THIRD_DIGEST=(
  "$(sed -n 's/^ *image: \(cgr.dev\/chainguard\/minio@sha256:[0-9a-f]*\)$/\1/p' deploy/server/10-infra.yaml | head -1)"
  "$(sed -n 's/^ *image: \(cgr.dev\/chainguard\/minio-client@sha256:[0-9a-f]*\)$/\1/p' deploy/server/10-infra.yaml | head -1)"
)

FIXED=(atlas-cli-bridge:0.4.0 atlas-sandbox:dev atlas-csi-s3:0.43.7 atlas-egress:release-1.1.1
       atlas-egress-cli:release-1.1.1)
[ "$ATLAS_DATAPLATFORM" != on ] || FIXED+=(atlas-seatunnel:2.3.13)

if [ "${1:-}" = "check" ]; then
  have="$(on_server "ctr -n k8s.io images ls -q")"
  missing=()
  for img in "${THIRD[@]}" "${THIRD_DIGEST[@]}"; do
    grep -qxF "$img" <<<"$have" || missing+=("${img}（images.sh third）")
  done
  for img in "${FIXED[@]}"; do
    grep -qxF "docker.io/library/$img" <<<"$have" || missing+=("${img}（images.sh ${img%%:*}）")
  done
  if [ ${#missing[@]} -gt 0 ]; then
    printf '服务器上缺镜像：\n'; printf '  · %s\n' "${missing[@]}"; exit 1
  fi
  echo "✓ 镜像齐全"
  exit 0
fi

if [ "$TARGET" = local ]; then
  SERVER_PROXY="${SERVER_PROXY-}"
else
  SERVER_PROXY="${SERVER_PROXY-socks5://127.0.0.1:1080}"
fi

if [ "${1:-}" = "third" ] || [ "${1:-}" = "pull" ]; then
  if [ "$1" = "pull" ]; then
    shift
    [ $# -gt 0 ] || { echo "用法：images.sh pull <镜像…>"; exit 1; }
    IMAGES=("$@")
  else
    IMAGES=("${THIRD[@]}")
  fi
  on_server "[ -x /tmp/crane ] || (cd /tmp && curl -fsSL -x '${SERVER_PROXY/socks5:/socks5h:}' -o crane.tgz \
    https://github.com/google/go-containerregistry/releases/latest/download/go-containerregistry_Linux_x86_64.tar.gz \
    && tar xzf crane.tgz crane && rm crane.tgz)"
  for img in "${IMAGES[@]}"; do
    case "$img" in
      *.aliyuncs.com/*) proxy="" ;;
      *) proxy="${SERVER_PROXY:+HTTPS_PROXY=${SERVER_PROXY}}" ;;
    esac
    echo "── $img${proxy:+（经服务器代理）}"
    if on_server "ctr -n k8s.io images ls -q | grep -qxF '$img'"; then echo "   已存在"; continue; fi
    on_server "set -e; f=\$(mktemp /tmp/img-XXXXXX.tar); trap 'rm -f \$f' EXIT
      $proxy /tmp/crane pull --platform linux/amd64 '$img' \$f
      ctr -n k8s.io images import --platform linux/amd64 \$f >/dev/null"
  done
  if [ "${1:-}" = "third" ]; then
    for img in "${THIRD_DIGEST[@]}"; do
      echo "── ${img}（containerd 直连）"
      on_server "crictl pull '$img' >/dev/null"
    done
  fi
  on_server "crictl images | wc -l"
  exit 0
fi

NAMES=("$@")
if [ ${#NAMES[@]} -eq 0 ]; then
  NAMES=(bridge sandbox csi egress egress-cli)
  [ "$ATLAS_DATAPLATFORM" != on ] || NAMES+=(seatunnel)
fi
for name in "${NAMES[@]}"; do
  if [ "$name" = egress ] && [ -z "${SKIP_BUILD:-}" ] && [ ! -s docker/egress/deny.always ]; then
    echo "缺 docker/egress/deny.always：先把 kubectl 上下文指向服务器集群，跑 deploy/local/egress-rules.sh"
    exit 1
  fi
done

for name in "${NAMES[@]}"; do
  IFS='|' read -r local_tag remote_tag dockerfile context stage <<<"$(spec "$name")"
  if [ -z "${SKIP_BUILD:-}" ]; then
    BASE_ARGS=()
    case "$name" in
      sandbox-browser) BASE_ARGS=(--build-arg "BASE=$(spec sandbox | cut -d'|' -f1)") ;;
      cli-browser)     BASE_ARGS=(--build-arg "BASE=$(spec bridge | cut -d'|' -f1)") ;;
    esac
    echo "── 构建 $local_tag"
    docker build --platform linux/amd64 -f "$dockerfile" -t "$local_tag" ${PROXY_ARGS[@]+"${PROXY_ARGS[@]}"} \
      ${BASE_ARGS[@]+"${BASE_ARGS[@]}"} ${stage:+--target "$stage"} "$context"
  fi
  echo "── 导入 $remote_tag → $TARGET"
  docker save "$local_tag" | on_server "ctr -n k8s.io images import --platform linux/amd64 -"
  on_server "ctr -n k8s.io images tag --force docker.io/library/${local_tag} docker.io/library/${remote_tag}"
done
on_server "crictl images | grep -E 'atlas-' || true"
