#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

set -a; [ -f .env ] && . ./.env; set +a
SERVER_IP="${ATLAS_SERVER_IP:-192.168.0.112}"
if [ -z "${ATLAS_KUBECONFIG:-}" ] && [ -r /etc/kubernetes/admin.conf ]; then ATLAS_KUBECONFIG=/etc/kubernetes/admin.conf; fi
export KUBECONFIG="${ATLAS_KUBECONFIG:-$HOME/.kube/atlas-${SERVER_IP}.yaml}"
export NO_PROXY="${NO_PROXY:+${NO_PROXY},}${SERVER_IP}" no_proxy="${no_proxy:+${no_proxy},}${SERVER_IP}"
echo "── 登记知识库（平台服务，REST 转换，集群内的检索接口）"
kubectl -n atlas-system exec -i deploy/atlas-mcpgateway -- \
  python -m atlas_mcpgateway service --platform add --file - < deploy/server/mcp-knowledge.yaml

echo "── 登记 TeamFlow 的流程表单工具（平台服务，REST 转换，集群内的 TeamFlow）"
kubectl -n atlas-system exec -i deploy/atlas-mcpgateway -- \
  python -m atlas_mcpgateway service --platform add --file - < deploy/server/mcp-teamflow.yaml

echo "── 登记 TeamFlow 建流程的工具（平台服务，REST 转换，集群内的 TeamFlow）"
kubectl -n atlas-system exec -i deploy/atlas-mcpgateway -- \
  python -m atlas_mcpgateway service --platform add --file - < deploy/server/mcp-teamflow-flows.yaml

echo "── 登记 Wiki 的工具（平台服务，REST 转换，集群内的 Wiki）"
kubectl -n atlas-system exec -i deploy/atlas-mcpgateway -- \
  python -m atlas_mcpgateway service --platform add --file - < deploy/server/mcp-wiki.yaml

if kubectl -n atlas-system get deploy atlas-monitoring >/dev/null 2>&1; then
  echo "── 登记业务告警的工具（平台服务，REST 转换，集群内的监控告警）"
  kubectl -n atlas-system exec -i deploy/atlas-mcpgateway -- \
    python -m atlas_mcpgateway service --platform add --file - < deploy/server/mcp-business-alerts.yaml
else
  echo "── 没有安装监控告警，不登记业务告警的工具"
fi

if kubectl -n atlas-system get deploy atlas-report >/dev/null 2>&1; then
  echo "── 登记报表看板的工具（平台服务，REST 转换，集群内的报表平台）"
  kubectl -n atlas-system exec -i deploy/atlas-mcpgateway -- \
    python -m atlas_mcpgateway service --platform add --file - < deploy/server/mcp-report-dashboards.yaml
else
  echo "── 没有安装报表平台，不登记报表看板的工具"
fi

[ -n "${SERPAPI_KEY:-}" ] || { echo "✗ .env 没有 SERPAPI_KEY"; exit 1; }
[ -n "${TENANT_BACKFILL_UUID:-}" ] || { echo "✗ .env 没有 TENANT_BACKFILL_UUID（登记到哪个租户）"; exit 1; }

echo "── 登记 serpapi（REST 转换，直连 serpapi.com）"
SERPAPI_KEY="$SERPAPI_KEY" python3 -c '
import os, sys
sys.stdout.write(open("deploy/server/mcp-serpapi.yaml", encoding="utf-8").read()
                 .replace("__SERPAPI_KEY__", os.environ["SERPAPI_KEY"]))' |
  kubectl -n atlas-system exec -i deploy/atlas-mcpgateway -- \
    python -m atlas_mcpgateway service --tenant "$TENANT_BACKFILL_UUID" add --file - --owner-account admin

echo "✓ 完成。到 MCP 管理端给智能体的 Key 分配 serpapi：${ATLAS_PUBLIC_SCHEME:-http}://${ATLAS_PUBLIC_HOST:-atlas.${SERVER_IP}.nip.io}/atlas/mcp"
