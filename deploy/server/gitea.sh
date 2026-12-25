#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -f .env ]; then set -a; . ./.env; set +a; fi
: "${ATLAS_GITEA_HOST:?.env 里要有 ATLAS_GITEA_HOST（Gitea 的域名）}"
SSH_DOMAIN="${GITEA_SSH_DOMAIN:-$(kubectl get nodes -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')}"
ADMIN="${GITEA_ADMIN_USER:-gitea-admin}"

sed -e "s#\${ATLAS_GITEA_HOST}#${ATLAS_GITEA_HOST}#g" -e "s#\${GITEA_SSH_DOMAIN}#${SSH_DOMAIN}#g" \
  deploy/server/12-gitea.yaml | kubectl apply -f -
kubectl -n gitea rollout status deploy/gitea --timeout=300s

gitea() { kubectl -n gitea exec deploy/gitea -- gitea "$@"; }
if ! gitea admin user list --admin | awk 'NR > 1 {print $2}' | grep -qx "$ADMIN"; then
  PASS="${GITEA_ADMIN_PASSWORD:-$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-24)}"
  gitea admin user create --admin --username "$ADMIN" --password "$PASS" \
    --email "${ADMIN}@${ATLAS_GITEA_HOST}" --must-change-password=false
  if ! grep -q '^GITEA_ADMIN_PASSWORD=' .env 2>/dev/null; then
    printf 'GITEA_ADMIN_USER=%s\nGITEA_ADMIN_PASSWORD=%s\n' "$ADMIN" "$PASS" >> .env
  fi
  echo "已建管理员 ${ADMIN}（密码在 .env 的 GITEA_ADMIN_PASSWORD）"
fi
echo "Gitea → https://${ATLAS_GITEA_HOST}/   SSH → ssh://git@${SSH_DOMAIN}:2222/<用户>/<仓库>.git（集群内网）"
