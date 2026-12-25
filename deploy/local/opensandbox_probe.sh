#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
IMAGE="${1:-atlas-app:dev}"; shift || true
HOST_IP="${ATLAS_HOST_IP:-$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1)}"
# shellcheck disable=SC1091
[ -f .env ] && { set -a; . ./.env; set +a; }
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
