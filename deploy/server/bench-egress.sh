#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

SERVER_IP="${ATLAS_SERVER_IP:-192.168.0.112}"
export KUBECONFIG="${ATLAS_KUBECONFIG:-$HOME/.kube/atlas-${SERVER_IP}.yaml}"
export NO_PROXY="${NO_PROXY:+${NO_PROXY},}${SERVER_IP}" no_proxy="${no_proxy:+${no_proxy},}${SERVER_IP}"

if [ "${1:-}" = "off" ]; then
  kubectl -n atlas-system delete secret atlas-sandbox-bench-proxy atlas-litellm-egress --ignore-not-found
  kubectl -n atlas-infra delete -f deploy/server/26-bench-egress.yaml --ignore-not-found
  kubectl -n atlas-infra delete secret bench-egress --ignore-not-found
  kubectl -n atlas-system rollout restart deploy/atlas-server
  exit 0
fi

password="$(kubectl -n atlas-infra get secret bench-egress -o jsonpath='{.data.password}' 2>/dev/null \
  | base64 --decode || true)"
[ -n "$password" ] || password="$(openssl rand -hex 16)"
kubectl -n atlas-infra create secret generic bench-egress --from-literal=password="${password}" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f deploy/server/26-bench-egress.yaml
kubectl -n atlas-infra rollout status deploy/bench-egress --timeout=180s

kubectl -n atlas-system create secret generic atlas-sandbox-bench-proxy \
  --from-literal=url="http://bench:${password}@${SERVER_IP}:28118" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n atlas-system delete secret atlas-litellm-egress --ignore-not-found
kubectl -n atlas-system rollout restart deploy/atlas-server
kubectl -n atlas-system rollout status deploy/atlas-server --timeout=300s
echo "✓ 评测档沙箱出网经 ${SERVER_IP}:28118（新建的沙箱才带上；已在跑的要等回收后重建）"
