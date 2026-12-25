#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

SERVER_IP="${ATLAS_SERVER_IP:-192.168.0.112}"
if [ -z "${ATLAS_KUBECONFIG:-}" ] && [ -r /etc/kubernetes/admin.conf ]; then ATLAS_KUBECONFIG=/etc/kubernetes/admin.conf; fi
export KUBECONFIG="${ATLAS_KUBECONFIG:-$HOME/.kube/atlas-${SERVER_IP}.yaml}"

[ -f .env ] || { echo "缺 .env"; exit 1; }
# shellcheck disable=SC1091
set -a; . ./.env; set +a
TENANT="${TENANT:-${TENANT_BACKFILL_UUID:-}}"
[ -n "$TENANT" ] || { echo "✗ 没有租户：给 TENANT= 或在 .env 写 TENANT_BACKFILL_UUID"; exit 1; }
SERVICE_MODEL="${SERVICE_MODEL:-deepseek-flash}"

platform() { kubectl -n atlas-system exec -i deploy/atlas-modelgateway -c modelgateway -- "$@"; }
gateway() { kubectl -n atlas-system exec deploy/atlas-llmgateway -c gateway -- "$@"; }

echo "── 1. 已有 Key 的原文"
platform python -m atlas_modelgateway encrypt-secrets

echo "── 2. 模型与线路"
MODELS="$(platform python -m atlas_modelgateway model list --tenant "$TENANT")"
printf '%s\n' "$MODELS"
if printf '%s\n' "$MODELS" | grep -P '\t启用\t（没有线路）$' >/dev/null; then
  echo "✗ 上面有启用的模型没有线路：在模型管理端给它们加直连账号的线路后再运行"
  exit 1
fi

echo "── 3. 重算用户 Key 的有效模型"
platform python -m atlas_modelgateway refresh-keys

echo "── 4. 冒烟（经网关调一次 ${SERVICE_MODEL}）"
gateway python -m atlas_modelgateway smoke --tenant "$TENANT" \
  --client Service:session-title --model "$SERVICE_MODEL"

echo "✓ 完成。Atlas（含 Pod 里的 CLI）、知识库的模型调用都经 atlas-llmgateway 直连供应商。"
