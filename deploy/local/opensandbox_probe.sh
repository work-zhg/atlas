#!/usr/bin/env bash
# 在集群内跑对真 OpenSandbox 的实测。
#
#   deploy/local/opensandbox_probe.sh [镜像] [--restart-server]   原生沙箱（opensandbox_probe.py）
#   deploy/local/opensandbox_probe.sh [镜像] cli                  会话 Pod（opensandbox_cli_probe.py）
#
# 镜像默认 atlas-app:dev，要包含 sandbox/（沙箱组件）。
# --restart-server：脚本跑到「现在重启 opensandbox-sbx」时，在另一个终端执行
#   kubectl -n opensandbox-system rollout restart deploy/opensandbox-sbx
# cli：用 CLI 镜像 ${PROBE_CLI_IMAGE:-atlas-cli-bridge:0.4.0}；PROBE_GIT_REPO 给一个公开仓库才测 git（只读）。
# ★ Redis 用测试库（db 14）；沙箱先登记再建，要连测试库（迁移到最新）。跑完 release 掉建的沙箱。
set -euo pipefail
cd "$(dirname "$0")/../.."
IMAGE="${1:-atlas-app:dev}"; shift || true
HOST_IP="${ATLAS_HOST_IP:-$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1)}"
# shellcheck disable=SC1091
[ -f .env ] && { set -a; . ./.env; set +a; }
# 服务器上（deploy/server）Redis 在集群内：PROBE_REDIS_URL=redis://redis.atlas-infra.svc.cluster.local:6379/14
PROBE_REDIS_URL="${PROBE_REDIS_URL:-redis://${HOST_IP}:6380/14}"
SCRIPT=opensandbox_probe.py
if [ "${1:-}" = "cli" ]; then SCRIPT=opensandbox_cli_probe.py; shift; fi
ARGS=$(printf '"%s",' "$@"); ARGS="[\"python\", \"/probe/${SCRIPT}\"${ARGS:+, ${ARGS%,}}]"

kubectl -n atlas-system delete pod opensandbox-probe --ignore-not-found >/dev/null
kubectl -n atlas-system create configmap opensandbox-probe \
  --from-file=opensandbox_probe.py=deploy/local/opensandbox_probe.py \
  --from-file=opensandbox_cli_probe.py=deploy/local/opensandbox_cli_probe.py \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl apply -f - <<YAML
apiVersion: v1
kind: Pod
metadata: {name: opensandbox-probe, namespace: atlas-system}
spec:
  restartPolicy: Never
  # 命名空间按 restricted 校验（00-namespaces.yaml）
  securityContext: {runAsNonRoot: true, runAsUser: 10001, seccompProfile: {type: RuntimeDefault}}
  containers:
    - name: probe
      image: ${IMAGE}
      imagePullPolicy: Never
      securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
      command: ${ARGS}
      env:
        - {name: DATABASE_URL, value: "postgresql+asyncpg://atlas:atlas@${HOST_IP}:5433/atlas_server_test"}
        - {name: REDIS_URL, value: "${PROBE_REDIS_URL}"}
        # 沙箱服务的地址是 Atlas 的系统参数（不读环境变量）：探测脚本按 PROBE_* 自己设
        - {name: PROBE_SBX_URL, value: "http://opensandbox-sbx.opensandbox-system"}
        - name: OPENSANDBOX_SBX_API_KEY
          valueFrom: {secretKeyRef: {name: atlas-opensandbox, key: sbx_api_key}}
        - {name: PROBE_CLI_URL, value: "http://opensandbox-cli.opensandbox-system"}
        - name: OPENSANDBOX_CLI_API_KEY
          valueFrom: {secretKeyRef: {name: atlas-opensandbox, key: cli_api_key}}
        - {name: CLI_IMAGE, value: "${PROBE_CLI_IMAGE:-atlas-cli-bridge:0.4.0}"}
        - {name: ADAPTER, value: "node /opt/acp-cli/bin/claude-acp"}
        - {name: PROBE_GIT_REPO, value: "${PROBE_GIT_REPO:-}"}
      volumeMounts: [{name: probe, mountPath: /probe}]
  volumes: [{name: probe, configMap: {name: opensandbox-probe}}]
YAML
kubectl -n atlas-system wait --for=condition=Ready pod/opensandbox-probe --timeout=60s >/dev/null || true
kubectl -n atlas-system logs -f opensandbox-probe
kubectl -n atlas-system delete pod opensandbox-probe --wait=false >/dev/null
kubectl -n atlas-system delete configmap opensandbox-probe >/dev/null
