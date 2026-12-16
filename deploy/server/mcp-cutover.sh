#!/usr/bin/env bash
# MCP 网关改为直连上游（原型 agent-platform/doc/prototype/mcp-gateway.html）之后的一次性步骤。可重复执行。
#
#   deploy/server/mcp-cutover.sh
#
# 前置（deploy.sh 与 register.sh 已经做完）：
#   · atlas-mcpgateway 已是新版本：迁移 g0002 重建了网关的表 —— 原来登记的服务、Key、复核结论都清掉了
#   · register.sh 已把 MCP 网关登记到用户中心（数据编码 McpServer、McpTool；「全部 MCP 服务 · 所有者」
#     同步为「全部 MCP 工具 · 所有者」）
#   · 仓库根 .env 有 SERPAPI_KEY
#
# 做这几件事（已存在就跳过）：
#   · 把知识库登记成平台服务（deploy/server/mcp-knowledge.yaml）：CLI 智能体经它调知识库的检索接口，
#     所有租户可见，不用分配
#   · 把 TeamFlow 的流程表单登记成平台服务（deploy/server/mcp-teamflow.yaml）：数字员工读、改流程表单
#   · 把 serpapi 登记成 REST 转换（deploy/server/mcp-serpapi.yaml，直连 serpapi.com，私有），
#     登记人 / 所有者 = 用户中心的 admin
#
# ★ 之后在 MCP 管理端「API Key · 智能体 Key」里给要用它的智能体分配 serpapi（智能体的 Key 由 Atlas
#   在编辑、运行智能体时自动申请）。也可以在服务详情里把它改成公开：任何 Key 都能用。
set -euo pipefail
cd "$(dirname "$0")/../.."

set -a; [ -f .env ] && . ./.env; set +a
SERVER_IP="${ATLAS_SERVER_IP:-192.168.0.112}"
# 在服务器上直接运行时用本机的 admin.conf
if [ -z "${ATLAS_KUBECONFIG:-}" ] && [ -r /etc/kubernetes/admin.conf ]; then ATLAS_KUBECONFIG=/etc/kubernetes/admin.conf; fi
export KUBECONFIG="${ATLAS_KUBECONFIG:-$HOME/.kube/atlas-${SERVER_IP}.yaml}"
export NO_PROXY="${NO_PROXY:+${NO_PROXY},}${SERVER_IP}" no_proxy="${no_proxy:+${no_proxy},}${SERVER_IP}"
echo "── 登记知识库（平台服务，REST 转换，集群内的检索接口）"
kubectl -n atlas-system exec -i deploy/atlas-mcpgateway -- \
  python -m atlas_mcpgateway service --platform add --file - < deploy/server/mcp-knowledge.yaml

echo "── 登记 TeamFlow 的流程表单工具（平台服务，REST 转换，集群内的 TeamFlow）"
kubectl -n atlas-system exec -i deploy/atlas-mcpgateway -- \
  python -m atlas_mcpgateway service --platform add --file - < deploy/server/mcp-teamflow.yaml

[ -n "${SERPAPI_KEY:-}" ] || { echo "✗ .env 没有 SERPAPI_KEY"; exit 1; }
# 服务归租户（多租户）：登记到哪个租户。用户中心里 SELECT uuid FROM uc_tenant WHERE code = 'default'
[ -n "${TENANT_BACKFILL_UUID:-}" ] || { echo "✗ .env 没有 TENANT_BACKFILL_UUID（登记到哪个租户）"; exit 1; }

echo "── 登记 serpapi（REST 转换，直连 serpapi.com）"
# ★ key 经标准输入进 Pod：不出现在命令行参数里
SERPAPI_KEY="$SERPAPI_KEY" python3 -c '
import os, sys
sys.stdout.write(open("deploy/server/mcp-serpapi.yaml", encoding="utf-8").read()
                 .replace("__SERPAPI_KEY__", os.environ["SERPAPI_KEY"]))' |
  kubectl -n atlas-system exec -i deploy/atlas-mcpgateway -- \
    python -m atlas_mcpgateway service --tenant "$TENANT_BACKFILL_UUID" add --file - --owner-account admin

echo "✓ 完成。到 MCP 管理端给智能体的 Key 分配 serpapi：${ATLAS_PUBLIC_SCHEME:-http}://${ATLAS_PUBLIC_HOST:-atlas.${SERVER_IP}.nip.io}/atlas/mcp"
