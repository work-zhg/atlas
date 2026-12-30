#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

[ -f .env ] || { echo "缺 .env"; exit 1; }
# shellcheck disable=SC1091
set -a; . ./.env; set +a

NS=atlas-system
put() { kubectl -n "$NS" create secret generic "$@" --dry-run=client -o yaml | kubectl apply -f -; }
secret_value() { kubectl -n "$NS" get secret "$1" --ignore-not-found -o jsonpath="{.data.$2}" | base64 --decode; }

put atlas-storage-admin \
  --from-literal=username="${OSS_ACCESS_KEY_ID}" \
  --from-literal=password="${OSS_ACCESS_KEY_SECRET}"

QDRANT_KEY="$(secret_value atlas-qdrant api_key)"
[ -n "$QDRANT_KEY" ] || QDRANT_KEY="$(openssl rand -hex 24)"
put atlas-qdrant \
  --from-literal=api_key="${QDRANT_KEY}"

GRANT_SECRET="${ATLAS_MCP_IDENTITY_GRANT_SECRET:-$(secret_value atlas-mcp-identity-grant secret)}"
[ -n "$GRANT_SECRET" ] || GRANT_SECRET="$(openssl rand -hex 24)"
put atlas-mcp-identity-grant \
  --from-literal=secret="${GRANT_SECRET}"

OPS_ARGS=()
OPS_JSON=""
for sys_code in usercenter atlas knowledge skill mcpgateway modelgateway memory teamflow coderepo report \
    dataplatform devicegw monitoring logquery message kms wiki opscenter; do
  key="$(secret_value atlas-ops-keys "$sys_code")"
  [ -n "$key" ] || key="$(openssl rand -hex 32)"
  OPS_ARGS+=(--from-literal="${sys_code}=${key}")
  OPS_JSON="${OPS_JSON:+${OPS_JSON},}\"${sys_code}\":\"${key}\""
done
put atlas-ops-keys "${OPS_ARGS[@]}" \
  --from-literal=system_keys="{${OPS_JSON}}"

PUSH_KEY="$(secret_value atlas-coderepo-push key)"
[ -n "$PUSH_KEY" ] || PUSH_KEY="$(openssl rand -hex 32)"
put atlas-coderepo-push \
  --from-literal=key="${PUSH_KEY}"

READER_KEY="$(secret_value atlas-report-providers dataplatform)"
[ -n "$READER_KEY" ] || READER_KEY="$(openssl rand -hex 32)"
put atlas-report-providers \
  --from-literal=dataplatform="${READER_KEY}" \
  --from-literal=provider_keys="{\"dataplatform\":\"${READER_KEY}\"}"

ALERT_KEY="$(secret_value atlas-alert-providers dataplatform)"
[ -n "$ALERT_KEY" ] || ALERT_KEY="$(openssl rand -hex 32)"
put atlas-alert-providers \
  --from-literal=dataplatform="${ALERT_KEY}" \
  --from-literal=provider_keys="{\"dataplatform\":\"${ALERT_KEY}\"}"

MODELGW_KEYS="${ATLAS_MODELGW_SECRET_KEYS:-$(secret_value atlas-modelgw-creds secret_keys)}"
[ -n "$MODELGW_KEYS" ] || MODELGW_KEYS="$(openssl rand -base64 32 | tr '+/' '-_')"
MODELGW_PROXY="${ATLAS_MODELGW_EGRESS_PROXY:-$(secret_value atlas-modelgw-creds egress_proxy)}"
put atlas-modelgw-creds \
  --from-literal=secret_keys="${MODELGW_KEYS}" \
  --from-literal=egress_proxy="${MODELGW_PROXY}"

UC_JWT_KEY="$(secret_value atlas-uc-jwt signing_key)"
[ -n "$UC_JWT_KEY" ] || UC_JWT_KEY="$(openssl genpkey -algorithm ed25519)"
UC_JWT_PUBLISHED="$(secret_value atlas-uc-jwt published_keys)"
[ -n "$UC_JWT_PUBLISHED" ] || UC_JWT_PUBLISHED='{}'
put atlas-uc-jwt \
  --from-literal=signing_key="${UC_JWT_KEY}" \
  --from-literal=published_keys="${UC_JWT_PUBLISHED}"

if ! kubectl -n "$NS" get secret atlas-kms-root >/dev/null 2>&1; then
  kubectl -n "$NS" create secret generic atlas-kms-root \
    --from-literal=root_keys="r1=$(openssl rand -base64 32)"
  echo "已生成 KMS 根密钥 r1（Secret atlas-kms-root）：现在就离线备份一份"
fi

if ! kubectl -n "$NS" get secret atlas-accounts >/dev/null 2>&1; then
  kubectl -n "$NS" create secret generic atlas-accounts \
    --from-literal=database_admin_password="$(openssl rand -hex 24)" \
    --from-literal=redis_admin_password="$(openssl rand -hex 24)"
fi

DEVICEGW_TOKEN="$(secret_value atlas-devicegw internal_token)"
[ -n "$DEVICEGW_TOKEN" ] || DEVICEGW_TOKEN="$(openssl rand -hex 24)"
put atlas-devicegw \
  --from-literal=internal_token="${DEVICEGW_TOKEN}"

ALERT_TOKEN="$(secret_value atlas-monitoring alert_token)"
[ -n "$ALERT_TOKEN" ] || ALERT_TOKEN="$(openssl rand -hex 24)"
MONITORING_ARGS=(--from-literal=alert_token="${ALERT_TOKEN}")
[ -z "${ATLAS_OPS_BOT_URL:-}" ] || MONITORING_ARGS+=(--from-literal=ops_bot_url="${ATLAS_OPS_BOT_URL}")
[ -z "${ATLAS_SMTP_PASSWORD:-}" ] || MONITORING_ARGS+=(--from-literal=smtp_password="${ATLAS_SMTP_PASSWORD}")
put atlas-monitoring "${MONITORING_ARGS[@]}"

BROWSER_KEYS="$(secret_value atlas-browser state_keys)"
[ -n "$BROWSER_KEYS" ] || BROWSER_KEYS="{\"1\": \"$(openssl rand -base64 32)\"}"
BROWSER_VIEW="$(secret_value atlas-browser view_secret)"
[ -n "$BROWSER_VIEW" ] || BROWSER_VIEW="$(openssl rand -hex 24)"
put atlas-browser \
  --from-literal=state_keys="${BROWSER_KEYS}" \
  --from-literal=view_secret="${BROWSER_VIEW}"
