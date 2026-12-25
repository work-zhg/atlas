#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

: "${OPENSANDBOX_SRC:?OPENSANDBOX_SRC 要指向 OpenSandbox 源码（release-1.1.1）}"
HELM="${HELM:-helm}"
CHARTS="$OPENSANDBOX_SRC/manifests/charts"
[ -d "$CHARTS/server" ] || { echo "$CHARTS 下没有 chart"; exit 1; }

[ -f .env ] || { echo "缺 .env"; exit 1; }
# shellcheck disable=SC1091
set -a; . ./.env; set +a

kubectl apply -f deploy/local/00-namespaces.yaml

kubectl apply -f deploy/local/05-csi-s3.yaml
kubectl -n kube-system rollout status ds/csi-s3 --timeout=180s
kubectl apply -f deploy/local/06-sbx-storage.yaml
kubectl apply -f deploy/local/07-cli-storage.yaml

"$HELM" upgrade --install opensandbox-base "$CHARTS/base"
"$HELM" upgrade --install opensandbox-controller "$CHARTS/controller" -n opensandbox-system
kubectl -n opensandbox-system rollout status deploy/opensandbox-controller-manager --timeout=180s

api_key() {
  local key
  key="$(kubectl -n opensandbox-system get secret "opensandbox-$1-api-key" \
    -o jsonpath='{.data.api-key}' 2>/dev/null | base64 --decode || true)"
  [ -n "$key" ] || key="$(openssl rand -hex 24)"
  echo "$key"
}

SEED=agent-platform/services/agent/src/atlas_agent/sandbox/base/lifecycle/seed

install_server() {
  local kind="$1" key="$2" code="$3" sha
  kubectl -n opensandbox-system create secret generic "opensandbox-${kind}-api-key" \
    --from-literal=api-key="${key}" --dry-run=client -o yaml | kubectl apply -f -
  if ! kubectl -n opensandbox-system get configmap "opensandbox-${kind}-template" >/dev/null 2>&1; then
    kubectl -n opensandbox-system create configmap "opensandbox-${kind}-template" \
      --from-file="${kind}.yaml=${SEED}/${code}.yaml"
  fi
  sha="$(kubectl -n opensandbox-system get configmap "opensandbox-${kind}-template" \
    -o jsonpath="{.data.${kind}\.yaml}" | shasum -a 256 | cut -c1-16)"
  "$HELM" upgrade --install "opensandbox-${kind}" "$CHARTS/server" -n opensandbox-system \
    -f "deploy/local/opensandbox/${kind}-values.yaml" \
    --set-string "server.podAnnotations.atlas/template-sha=${sha}"
  kubectl -n opensandbox-system rollout status "deploy/opensandbox-${kind}" --timeout=180s
}

SBX_KEY="$(api_key sbx)"
CLI_KEY="$(api_key cli)"
BENCH_ARGS=()
if [ "${OPENSANDBOX_BENCH:-0}" = 1 ] \
  || kubectl -n opensandbox-system get secret opensandbox-bench-api-key >/dev/null 2>&1; then
  BENCH_KEY="$(api_key bench)"
  BENCH_ARGS=(--from-literal=bench_api_key="${BENCH_KEY}")
fi
kubectl -n atlas-system create secret generic atlas-opensandbox \
  --from-literal=sbx_api_key="${SBX_KEY}" --from-literal=cli_api_key="${CLI_KEY}" \
  ${BENCH_ARGS[@]+"${BENCH_ARGS[@]}"} --dry-run=client -o yaml | kubectl apply -f -
kubectl -n atlas-cli delete secret atlas-cli-model --ignore-not-found

install_server sbx "$SBX_KEY" sbx-strict
install_server cli "$CLI_KEY" cli
echo "就绪：集群内 http://opensandbox-sbx.opensandbox-system、http://opensandbox-cli.opensandbox-system"

if [ "${OPENSANDBOX_BENCH:-0}" = 1 ]; then
  install_server bench "$BENCH_KEY" bench
  kubectl -n atlas-system delete configmap atlas-sandbox-bench --ignore-not-found
  printf '{"sandbox.bench_server_url": "%s", "sandbox.bench_image_allow_prefixes": %s}' \
    "http://opensandbox-bench.opensandbox-system.svc.cluster.local" \
    "${OPENSANDBOX_BENCH_IMAGE_PREFIXES:-[\"alexgshaw/\"]}" \
    | kubectl -n atlas-system exec -i deploy/atlas-server -c server -- \
      python -m atlas_agent params seed - \
    || echo "atlas-server 还没起来，评测档的地址没写进去：apply.sh 部署完再跑一次本脚本" >&2
  echo "评测档就绪：http://opensandbox-bench.opensandbox-system（沙箱建在 atlas-sbx，标签 atlas.profile=bench）"
fi
