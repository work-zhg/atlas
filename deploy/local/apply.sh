#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

[ -f .env ] || { echo "缺 .env"; exit 1; }
# shellcheck disable=SC1091
set -a; . ./.env; set +a
DATAPLATFORM="${ATLAS_DATAPLATFORM:-off}"
case "$DATAPLATFORM" in on|off) ;; *) echo "ATLAS_DATAPLATFORM 只能是 on 或 off"; exit 1 ;; esac
ALERTING="${ATLAS_ALERTING:-off}"
case "$ALERTING" in on|off) ;; *) echo "ATLAS_ALERTING 只能是 on 或 off"; exit 1 ;; esac
SEAL="${ATLAS_SEAL:-off}"
case "$SEAL" in on|off) ;; *) echo "ATLAS_SEAL 只能是 on 或 off"; exit 1 ;; esac
UV="$(command -v uv || scripts/tool.sh uv)"

pod_cidrs="${SANDBOX_POD_CIDRS:-}"
if [ -z "$pod_cidrs" ]; then
  pod_cidrs="$(kubectl get ippools.crd.projectcalico.org \
    -o jsonpath='{range .items[*]}{.spec.cidr}{"\n"}{end}' 2>/dev/null || true)"
  [ -n "$pod_cidrs" ] || pod_cidrs="$(kubectl get nodes \
    -o jsonpath='{range .items[*]}{.spec.podCIDRs[*]}{"\n"}{end}' | tr ' ' '\n')"
fi
pod_cidrs="$(printf '%s\n' $pod_cidrs | sed '/^$/d' | sort -u | paste -sd, -)"
[ -n "$pod_cidrs" ] || { echo "取不到 Pod 网段，用 SANDBOX_POD_CIDRS 指定" >&2; exit 1; }

HOST_IP="${ATLAS_HOST_IP:-$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1)}"
[ -n "$HOST_IP" ] || { echo "取不到宿主 LAN IP，手动给 ATLAS_HOST_IP="; exit 1; }
echo "宿主地址 = $HOST_IP"

PG_ADDR="${ATLAS_PG_ADDR:-${HOST_IP}:5433}"
REDIS_ADDR="${ATLAS_REDIS_ADDR:-${HOST_IP}:6380}"
OSS_ADDR="${ATLAS_OSS_ADDR:-${HOST_IP}:9000}"
QDRANT_ADDR="${ATLAS_QDRANT_ADDR:-${HOST_IP}:6333}"
OTEL_ADDR="${ATLAS_OTEL_ADDR:-${HOST_IP}:4318}"
platform_cidrs="${PLATFORM_CIDRS:-}"
if [ -z "$platform_cidrs" ]; then
  svc_cidrs="$(kubectl get servicecidrs -o jsonpath='{range .items[*]}{.spec.cidrs[*]}{"\n"}{end}' 2>/dev/null \
    | tr ' ' '\n' || true)"
  [ -n "$svc_cidrs" ] || svc_cidrs="$(kubectl create service clusterip atlas-cidr-probe --tcp=80:80 \
    --clusterip=1.1.1.1 --dry-run=server -o name 2>&1 \
    | sed -n 's/.*valid IPs is \([0-9a-f.:/,]*\).*/\1/p' | tr ',' '\n' || true)"
  [ -n "$svc_cidrs" ] || { echo "取不到 Service 网段，用 PLATFORM_CIDRS 指定" >&2; exit 1; }
  node_ips="$(kubectl get nodes -o jsonpath='{range .items[*].status.addresses[?(@.type=="InternalIP")]}{.address}{"\n"}{end}{range .items[*].status.addresses[?(@.type=="ExternalIP")]}{.address}{"\n"}{end}')"
  platform_cidrs="$( { printf '%s\n' ${pod_cidrs//,/ } $svc_cidrs
    printf '%s\n' $node_ips "$HOST_IP" | awk 'NF && /\//{print; next} NF && /:/{print $0"/128"; next} NF{print $0"/32"}'
  } | sed '/^$/d' | sort -u | paste -sd, -)"
fi
PLATFORM_NETWORKS="[\"${platform_cidrs//,/\",\"}\"]"
echo "平台网段 = $PLATFORM_NETWORKS"
PUBLIC_ORIGIN="${ATLAS_PUBLIC_ORIGIN:-http://localhost:8080}"
case "$PUBLIC_ORIGIN" in https://*) PUBLIC_HTTPS=true ;; *) PUBLIC_HTTPS=false ;; esac
release() {
  local options=(--images "${ATLAS_IMAGES:-docker}"
    --replace "__HOST_IP__:5433=${PG_ADDR}" --replace "__HOST_IP__:6380=${REDIS_ADDR}"
    --replace "__HOST_IP__:9000=${OSS_ADDR}" --replace "__HOST_IP__:6333=${QDRANT_ADDR}"
    --replace "__HOST_IP__:4318=${OTEL_ADDR}" --replace "__HOST_IP__=${HOST_IP}"
    --replace "__PUBLIC_ORIGIN__=${PUBLIC_ORIGIN}" --replace "__PUBLIC_HTTPS__=${PUBLIC_HTTPS}"
    --replace "__PLATFORM_NETWORKS__=${PLATFORM_NETWORKS}")
  [ "$DATAPLATFORM" = on ] || options+=(--without dataplatform)
  [ "$ALERTING" = on ] || options+=(--without monitoring --without logquery)
  "$UV" run --quiet --script scripts/release.py "$@" "${options[@]}"
}
if [ "${1:-}" = plan ]; then release "$@"; exit; fi

kubectl apply -f deploy/local/00-namespaces.yaml
sed "s#__POD_CIDRS__#${pod_cidrs}#" deploy/local/08-sandbox-network.yaml | kubectl apply -f -
kubectl apply -f deploy/local/50-converter.yaml
deploy/local/secrets.sh
[ "$ALERTING" = off ] || deploy/local/observability.sh
if [ -n "${TENANT_BACKFILL_UUID:-}" ]; then
  kubectl -n atlas-system create configmap atlas-tenancy \
    --from-literal=backfill_uuid="${TENANT_BACKFILL_UUID}" \
    --dry-run=client -o yaml | kubectl apply -f -
fi
retire_base_rules() {
  local ns=atlas-observability
  kubectl -n $ns get configmap atlas-base-rules >/dev/null 2>&1 || return 0
  for _ in $(seq 60); do
    if kubectl -n $ns get configmap atlas-business-rules -o jsonpath='{.data.business\.yaml}' | grep -q 'builtin: '; then
      kubectl -n $ns delete configmap atlas-base-rules
      return
    fi
    sleep 5
  done
  echo "★ 监控告警还没有发布内置规则，先留着上一版的：看 atlas-monitoring 的日志，修好以后再跑 deploy/local/apply.sh monitoring" >&2
}
if [ $# -gt 0 ]; then
  release apply "$@"
  case " $* " in *" monitoring "*) [ "$ALERTING" = off ] || retire_base_rules ;; esac
  exit
fi
if [ "$DATAPLATFORM" = on ]; then
  sed "s#__HOST_IP__#${HOST_IP}#" deploy/local/09-sync-network.yaml | kubectl apply -f -
  ATLAS_HOST_IP="$HOST_IP" ATLAS_OSS_ADDR="$OSS_ADDR" deploy/local/warehouse.sh up
fi

release apply
storage_login() { kubectl -n atlas-system get secret atlas-oss-sandbox -o jsonpath="{.data.$1}" | base64 --decode; }
kubectl -n kube-system create secret generic atlas-oss-csi \
  --from-literal=accessKeyID="$(storage_login username)" \
  --from-literal=secretAccessKey="$(storage_login password)" \
  --from-literal=endpoint="http://${OSS_ADDR}" --from-literal=region="${OSS_REGION:-us-east-1}" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n atlas-system delete --ignore-not-found deployment/atlas-frontends service/atlas-frontends \
  ingress/atlas-frontends job/atlas-server-migrate configmap/atlas-params-atlas \
  secret/atlas-server-creds secret/atlas-oss-creds

if [ "$DATAPLATFORM" = on ]; then
  ATLAS_PG_ADDR="$PG_ADDR" deploy/local/warehouse.sh init
fi
kubectl -n atlas-system exec deploy/atlas-modelgateway -c modelgateway -- \
  python -m atlas_modelgateway kms-migrate
kubectl -n atlas-system exec deploy/atlas-mcpgateway -c mcpgateway -- \
  python -m atlas_mcpgateway kms-migrate
kubectl -n atlas-system exec deploy/atlas-server -c server -- python -m atlas_agent kms-migrate
kubectl -n atlas-system exec deploy/atlas-server -c server -- python -m atlas_agent bind-mcp-keys
kubectl -n atlas-system exec deploy/atlas-mcpgateway -c mcpgateway -- \
  python -m atlas_mcpgateway move-keys
[ "$ALERTING" = off ] || retire_base_rules
[ "$SEAL" = off ] || deploy/local/accounts.sh seal
echo "后端和页面只经 API 网关对外（infra-platform/gateway，宿主机上的 OpenResty）；"
echo "运维直连用 kubectl -n atlas-system port-forward svc/<服务> <端口>（评测见 forward.sh）"
