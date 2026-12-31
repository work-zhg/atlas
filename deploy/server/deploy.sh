#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

MODE="${1:-all}"
case "$MODE" in all|infra|app|plan) ;; *) echo "用法：deploy/server/deploy.sh [infra | app [服务…] | plan]"; exit 1 ;; esac
[ $# -eq 0 ] || shift
[ $# -eq 0 ] || [ "$MODE" = app ] || { echo "只有 app 能指定服务"; exit 1; }
if [ -f .env ]; then set -a; . ./.env; set +a; fi
SERVER_IP="${ATLAS_SERVER_IP:-192.168.0.112}"
if [ -z "${ATLAS_SERVER:-}" ] && [ -r /etc/kubernetes/admin.conf ]; then ATLAS_SERVER=local; fi
TARGET="${ATLAS_SERVER:-root@${SERVER_IP}}"
on_server() { if [ "$TARGET" = local ]; then bash -c "$1"; else ssh "$TARGET" "$1"; fi; }
PUBLIC_HOST="${ATLAS_PUBLIC_HOST:-atlas.${SERVER_IP}.nip.io}"
PUBLIC_SCHEME="${ATLAS_PUBLIC_SCHEME:-https}"
LANGFUSE_HOST="${ATLAS_LANGFUSE_HOST:-langfuse.${SERVER_IP}.nip.io}"
OBSERVABILITY="${ATLAS_OBSERVABILITY:-full}"
case "$OBSERVABILITY" in full|none) ;; *) echo "ATLAS_OBSERVABILITY 只能是 full 或 none"; exit 1 ;; esac
export NO_PROXY="${NO_PROXY:+${NO_PROXY},}${SERVER_IP}" no_proxy="${no_proxy:+${no_proxy},}${SERVER_IP}"

missing=()
for cmd in kubectl ssh openssl curl python3; do
  command -v "$cmd" >/dev/null || missing+=("本机命令 $cmd")
done
if [ "$MODE" = all ] && ! command -v "${HELM:-helm}" >/dev/null; then
  missing+=("helm（OpenSandbox 的 chart 与 values 没变时可以 HELM=true 跳过这一步）")
fi
if [ -f .env ]; then
  # shellcheck disable=SC1091
  set -a; . ./.env; set +a
  for v in OSS_ACCESS_KEY_ID OSS_ACCESS_KEY_SECRET; do
    [ -n "${!v:-}" ] || missing+=(".env 的 $v")
  done
else
  missing+=("仓库根的 .env")
fi
KCFG="${ATLAS_KUBECONFIG:-$HOME/.kube/atlas-${SERVER_IP}.yaml}"
[ "$TARGET" != local ] || KCFG="${ATLAS_KUBECONFIG:-/etc/kubernetes/admin.conf}"
if [ "$TARGET" = local ] || ssh -o BatchMode=yes -o ConnectTimeout=5 "$TARGET" true 2>/dev/null; then
  if [ ! -s "$KCFG" ]; then
    mkdir -p "$(dirname "$KCFG")"
    ssh "$TARGET" cat /etc/kubernetes/admin.conf > "$KCFG"
    chmod 600 "$KCFG"
  fi
  export KUBECONFIG="$KCFG" ATLAS_KUBECONFIG="$KCFG"
  kubectl get nodes >/dev/null 2>&1 || missing+=("kubectl 连不上 ${SERVER_IP}（kubeconfig：${KCFG}）")
  if [ "$MODE" != infra ] && kubectl -n atlas-infra exec statefulset/postgres -- psql -U atlas -d atlas -tAc \
       "SELECT 1 FROM pg_database WHERE datname='atlas_config'" 2>/dev/null | grep -q 1; then
    missing+=("库 atlas_config 还在：先跑 deploy/server/skill-cutover.sh（配置服务改为技能应用的一次性切换）")
  fi
  if [ "$MODE" = app ] && ! kubectl -n atlas-infra get statefulset redis \
       -o jsonpath='{.spec.template.spec.containers[0].args}' 2>/dev/null | grep -q aclfile; then
    missing+=("Redis 还没配账号文件：先跑一次 deploy/server/deploy.sh infra（会重启 Redis 几秒钟）")
  fi
  if [ "$MODE" != infra ]; then
    out="$(ATLAS_SERVER="$TARGET" ATLAS_OBSERVABILITY="$OBSERVABILITY" \
      ATLAS_DATAPLATFORM="${ATLAS_DATAPLATFORM:-off}" deploy/server/images.sh check 2>&1)" \
      || missing+=("$out")
    if [ "${ATLAS_GATEWAY_CUTOVER:-}" != 1 ] && ! on_server "test -f /etc/systemd/system/atlas-gateway.service"; then
      missing+=("服务器上没装 API 网关：第一次从 Traefik 对外换过来，跑 deploy/server/apigateway-cutover.sh")
    fi
  fi
else
  missing+=("ssh $TARGET 免密登录")
fi
if [ ${#missing[@]} -gt 0 ]; then
  echo "前置检查没通过，什么都没改："
  printf '  · %s\n' "${missing[@]}"
  exit 1
fi

INFRA=atlas-infra.svc.cluster.local
apply_app() {
  ATLAS_HOST_IP="$SERVER_IP" \
  ATLAS_PG_ADDR="postgres.${INFRA}:5432" ATLAS_REDIS_ADDR="redis.${INFRA}:6379" \
  ATLAS_OSS_ADDR="minio.${INFRA}:9000" ATLAS_QDRANT_ADDR="qdrant.${INFRA}:6333" \
  ATLAS_OTEL_ADDR="otel-collector.${INFRA}:4318" \
  ATLAS_PG_EXEC="kubectl -n atlas-infra exec -i statefulset/postgres --" \
  ATLAS_PUBLIC_ORIGIN="${PUBLIC_SCHEME}://${PUBLIC_HOST}" ATLAS_IMAGES=registry ATLAS_SEAL=on \
    deploy/local/apply.sh "$@"
}
[ "$MODE" = infra ] || apply_app plan
[ "$MODE" != plan ] || exit 0

secret_value() {
  kubectl -n "$1" get secret "$2" -o jsonpath="{.data.$3}" 2>/dev/null | base64 --decode || true
}
keep_or_new() {
  local v; v="$(secret_value "$1" "$2" "$3")"
  [ -n "$v" ] || v="$(eval "$4")"
  echo "$v"
}

langfuse_database_url() {
  local password=atlas
  if [ "$(kubectl -n atlas-system get secret atlas-accounts -o jsonpath='{.metadata.labels.sealed}' 2>/dev/null)" = true ]; then
    password="$(secret_value atlas-system atlas-accounts database_admin_password)"
  fi
  echo "postgresql://atlas:${password}@postgres:5432/langfuse"
}
langfuse_storage() {
  local v; v="$(secret_value atlas-system atlas-oss-langfuse "$1")"
  [ "$1" = username ] && echo "${v:-$OSS_ACCESS_KEY_ID}" || echo "${v:-$OSS_ACCESS_KEY_SECRET}"
}

if [ "$MODE" != app ]; then
kubectl apply -f deploy/local/00-namespaces.yaml
kubectl create namespace atlas-infra --dry-run=client -o yaml | kubectl apply -f -
kubectl -n atlas-infra create secret generic minio \
  --from-literal=user="${OSS_ACCESS_KEY_ID}" --from-literal=password="${OSS_ACCESS_KEY_SECRET}" \
  --dry-run=client -o yaml | kubectl apply -f -

CH_PW="$(keep_or_new atlas-infra langfuse clickhouse_password 'openssl rand -hex 16')"
LF_REDIS_PW="$(keep_or_new atlas-infra langfuse redis_password 'openssl rand -hex 16')"
LF_PK="$(keep_or_new atlas-infra langfuse public_key 'echo pk-lf-$(openssl rand -hex 12)')"
LF_SK="$(keep_or_new atlas-infra langfuse secret_key 'echo sk-lf-$(openssl rand -hex 24)')"
LF_PW="$(keep_or_new atlas-infra langfuse admin_password 'openssl rand -base64 12 | tr -d /+=')"
LF_SALT="$(keep_or_new atlas-infra langfuse salt 'openssl rand -hex 16')"
LF_ENC="$(keep_or_new atlas-infra langfuse encryption_key 'openssl rand -hex 32')"
LF_NEXTAUTH="$(keep_or_new atlas-infra langfuse nextauth_secret 'openssl rand -hex 24')"
kubectl -n atlas-infra create secret generic langfuse \
  --from-literal=clickhouse_password="$CH_PW" --from-literal=redis_password="$LF_REDIS_PW" \
  --from-literal=public_key="$LF_PK" --from-literal=secret_key="$LF_SK" \
  --from-literal=admin_password="$LF_PW" --from-literal=salt="$LF_SALT" \
  --from-literal=encryption_key="$LF_ENC" --from-literal=nextauth_secret="$LF_NEXTAUTH" \
  --from-literal=otlp_auth="Basic $(printf '%s:%s' "$LF_PK" "$LF_SK" | base64)" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n atlas-infra create secret generic langfuse-runtime \
  --from-literal=DATABASE_URL="$(langfuse_database_url)" \
  --from-literal=SALT="$LF_SALT" --from-literal=ENCRYPTION_KEY="$LF_ENC" \
  --from-literal=CLICKHOUSE_PASSWORD="$CH_PW" --from-literal=REDIS_AUTH="$LF_REDIS_PW" \
  --from-literal=NEXTAUTH_URL="${PUBLIC_SCHEME}://${LANGFUSE_HOST}" --from-literal=NEXTAUTH_SECRET="$LF_NEXTAUTH" \
  --from-literal=LANGFUSE_INIT_PROJECT_PUBLIC_KEY="$LF_PK" --from-literal=LANGFUSE_INIT_PROJECT_SECRET_KEY="$LF_SK" \
  --from-literal=LANGFUSE_INIT_USER_PASSWORD="$LF_PW" \
  --from-literal=LANGFUSE_S3_EVENT_UPLOAD_ACCESS_KEY_ID="$(langfuse_storage username)" \
  --from-literal=LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY="$(langfuse_storage password)" \
  --from-literal=LANGFUSE_S3_MEDIA_UPLOAD_ACCESS_KEY_ID="$(langfuse_storage username)" \
  --from-literal=LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY="$(langfuse_storage password)" \
  --dry-run=client -o yaml | kubectl apply -f -
COLLECTOR_CONFIG=deploy/server/collector.yaml
[ "$OBSERVABILITY" = full ] || COLLECTOR_CONFIG=deploy/server/collector-none.yaml
kubectl -n atlas-infra create configmap otel-collector \
  --from-file=config.yaml="$COLLECTOR_CONFIG" --dry-run=client -o yaml | kubectl apply -f -

kubectl apply -f deploy/server/10-infra.yaml
if [ "$OBSERVABILITY" = full ]; then
  kubectl apply -f deploy/server/11-observability.yaml
fi
for sts in postgres redis minio qdrant; do
  kubectl -n atlas-infra rollout status "statefulset/$sts" --timeout=600s
done
kubectl -n atlas-infra wait --for=condition=complete job/minio-init --timeout=300s
fi
[ "$MODE" != infra ] || exit 0

if [ "$MODE" = all ]; then
if [ -z "${OPENSANDBOX_SRC:-}" ]; then
  OPENSANDBOX_SRC="$HOME/.cache/atlas/opensandbox"
  [ -d "$OPENSANDBOX_SRC/manifests" ] || git -c http.proxy="${HTTPS_PROXY:-}" clone --depth 1 \
    --branch release-1.1.1 https://github.com/opensandbox-group/OpenSandbox.git "$OPENSANDBOX_SRC"
fi
OPENSANDBOX_SRC="$OPENSANDBOX_SRC" deploy/local/opensandbox.sh
fi

apply_app "$@"
keep="$("$(command -v uv || scripts/tool.sh uv)" run --quiet --script scripts/release.py in-use)"
on_server "crictl images -o json" | KEEP="$keep" python3 -c 'import json, os, sys
keep = set(os.environ["KEEP"].split())
for image in json.load(sys.stdin)["images"]:
    names = (image.get("repoTags") or []) + (image.get("repoDigests") or [])
    ours = [n for n in names if n.startswith("ghcr.io/work-zhg/atlas-")]
    if ours and not keep & set(ours):
        print(image["id"])' | on_server "xargs -r crictl --timeout 120s rmi >/dev/null" \
  || echo "★ 旧镜像没清完，下次部署会接着清；磁盘紧的话看 crictl images" >&2
[ $# -eq 0 ] || exit 0
if kubectl -n atlas-infra get deploy/langfuse-web >/dev/null 2>&1 \
   && { [ "$(secret_value atlas-infra langfuse-runtime DATABASE_URL)" != "$(langfuse_database_url)" ] \
     || [ "$(secret_value atlas-infra langfuse-runtime LANGFUSE_S3_EVENT_UPLOAD_ACCESS_KEY_ID)" != "$(langfuse_storage username)" ]; }; then
  langfuse_user="$(langfuse_storage username)" langfuse_password="$(langfuse_storage password)"
  kubectl -n atlas-infra patch secret langfuse-runtime --type=merge -p "{\"stringData\":{
    \"DATABASE_URL\":\"$(langfuse_database_url)\",
    \"LANGFUSE_S3_EVENT_UPLOAD_ACCESS_KEY_ID\":\"${langfuse_user}\",
    \"LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY\":\"${langfuse_password}\",
    \"LANGFUSE_S3_MEDIA_UPLOAD_ACCESS_KEY_ID\":\"${langfuse_user}\",
    \"LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY\":\"${langfuse_password}\"}}"
  kubectl -n atlas-infra rollout restart deploy/langfuse-web deploy/langfuse-worker
fi
if [ "${ATLAS_GATEWAY_CUTOVER:-}" = 1 ]; then
  :
elif [ "$TARGET" = local ]; then
  LF_SITE=""; [ "$OBSERVABILITY" = full ] && LF_SITE="$LANGFUSE_HOST"
  ATLAS_PUBLIC_HOST="$PUBLIC_HOST" ATLAS_LANGFUSE_HOST="$LF_SITE" deploy/server/gateway.sh
else
  echo "★ routes.yaml 有改动时，在服务器的仓库里以 root 跑 deploy/server/gateway.sh"
fi

if [ "$MODE" = app ]; then
  :
elif kubectl -n atlas-system exec deploy/atlas-usercenter -- python -m atlas_usercenter bootstrap \
     --company "${UC_COMPANY:-星海科技}" --account admin --name 管理员 --email "${UC_ADMIN_EMAIL:-admin@xinghai.com}" \
     2>/tmp/uc-bootstrap.err; then
  echo "↑ 超级管理员 admin 的临时密码只显示这一次，请记下（首次登录须修改）"
elif grep -q "已经有用户" /tmp/uc-bootstrap.err; then
  echo "用户中心已有用户，跳过初始化"
else
  cat /tmp/uc-bootstrap.err; exit 1
fi
if kubectl -n atlas-system exec deploy/atlas-usercenter -- python -m atlas_usercenter bootstrap-system \
     --code "${UC_SYSTEM_TENANT:-platform}" --company "${UC_SYSTEM_COMPANY:-平台运营}" --account admin \
     --name 运营管理员 --email "${UC_SYSTEM_EMAIL:-ops@xinghai.com}" 2>/tmp/uc-system.err; then
  echo "↑ 系统租户 ${UC_SYSTEM_TENANT:-platform} 的 admin 临时密码只显示这一次，请记下（首次登录须修改）"
elif grep -q "已经有系统租户" /tmp/uc-system.err; then
  echo "已有系统租户，跳过"
else
  cat /tmp/uc-system.err; exit 1
fi

echo
echo "★ 首次部署：admin 登录 ${PUBLIC_SCHEME}://${PUBLIC_HOST}/uc-ui/login 改密码；应用目录在运营中心录入"
echo "Atlas     → ${PUBLIC_SCHEME}://${PUBLIC_HOST}/atlas-ui/"
echo "用户中心  → ${PUBLIC_SCHEME}://${PUBLIC_HOST}/uc-ui/"
echo "TeamFlow  → ${PUBLIC_SCHEME}://${PUBLIC_HOST}/teamflow-ui/"
echo "运营中心  → ${PUBLIC_SCHEME}://${PUBLIC_HOST}/opscenter-ui/（系统租户的人登录）"
echo "代码仓库  → ${PUBLIC_SCHEME}://${PUBLIC_HOST}/coderepo-ui/（接入实例要「代码仓库实例」全部读写；应用目录见 coderepo README）"
echo "报表平台  → ${PUBLIC_SCHEME}://${PUBLIC_HOST}/report-ui/（添加分析库、建数据集要「报表管理员」角色；应用目录见 report README）"
echo "消息服务  → ${PUBLIC_SCHEME}://${PUBLIC_HOST}/message-ui/（员工验证自己的渠道账号；应用目录见 message README）"
if [ "${ATLAS_ALERTING:-off}" = on ]; then
  echo "监控告警  → ${PUBLIC_SCHEME}://${PUBLIC_HOST}/monitoring-ui/（装了数据平台才能用数据视图；应用目录见 monitoring README）"
fi
echo "Wiki      → ${PUBLIC_SCHEME}://${PUBLIC_HOST}/wiki-ui/（应用目录见 wiki README）"
echo "密钥管理  → 运营中心「系统 → 密钥管理」（要「密钥管理运营」的权限；根密钥 Secret atlas-kms-root 要离线备份）"
if [ "$OBSERVABILITY" = full ]; then
  echo "Langfuse  → ${PUBLIC_SCHEME}://${LANGFUSE_HOST}（admin@atlas.local / Secret atlas-infra/langfuse 的 admin_password）"
  echo "Jaeger    → kubectl -n atlas-infra port-forward svc/jaeger 16686"
fi
