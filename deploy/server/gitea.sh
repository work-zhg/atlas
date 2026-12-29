#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

if [ "${1:-}" = backup ]; then
  to="${2:?用法：deploy/server/gitea.sh backup <目录>}"
  umask 077; mkdir -p "$to"
  kubectl -n atlas-infra exec statefulset/postgres -- pg_dump -U atlas -Fc gitea > "$to/gitea.dump"
  kubectl -n gitea exec deploy/gitea -- tar -C / -czf - \
    etc/gitea var/lib/gitea/custom var/lib/gitea/data var/lib/gitea/git var/lib/gitea/jwt var/lib/gitea/ssh > "$to/gitea-files.tgz"
  tar -tzf "$to/gitea-files.tgz" > /dev/null
  echo "已备份 Gitea 的库和文件到 $to"
  exit
fi
[ $# -eq 0 ] || { echo "用法：deploy/server/gitea.sh [backup <目录>]" >&2; exit 1; }
if [ -f .env ]; then set -a; . ./.env; set +a; fi
: "${ATLAS_GITEA_HOST:?.env 里要有 ATLAS_GITEA_HOST（Gitea 的域名）}"
SSH_DOMAIN="${GITEA_SSH_DOMAIN:-$(kubectl get nodes -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')}"
ADMIN="${GITEA_ADMIN_USER:-gitea-admin}"

kubectl create namespace gitea --dry-run=client -o yaml | kubectl apply -f -
if ! kubectl -n gitea get secret gitea-db >/dev/null 2>&1; then
  openssl rand -hex 24 | tr -d '\n' | kubectl -n gitea create secret generic gitea-db --from-file=password=/dev/stdin
fi
kubectl -n atlas-infra exec -i statefulset/postgres -- psql -U atlas -d postgres -v ON_ERROR_STOP=1 -qtA <<SQL
SELECT 'CREATE ROLE gitea' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'gitea') \gexec
ALTER ROLE gitea LOGIN CONNECTION LIMIT 30
  PASSWORD '$(kubectl -n gitea get secret gitea-db -o jsonpath='{.data.password}' | base64 --decode)';
SELECT 'CREATE DATABASE gitea OWNER gitea' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'gitea') \gexec
REVOKE ALL ON DATABASE gitea FROM PUBLIC;
SQL

CODEREPO_IP="$(kubectl -n atlas-system get svc atlas-coderepo --ignore-not-found -o jsonpath='{.spec.clusterIP}')"
[ -n "$CODEREPO_IP" ] || echo "代码仓库服务还没部署：部署以后再跑一次本脚本，Gitea 才能把推送通知发给它"

sed -e "s#\${ATLAS_GITEA_HOST}#${ATLAS_GITEA_HOST}#g" -e "s#\${GITEA_SSH_DOMAIN}#${SSH_DOMAIN}#g" \
  -e "s#\${CODEREPO_IP}#${CODEREPO_IP:+,$CODEREPO_IP/32}#g" \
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
if ! kubectl -n atlas-system get secret atlas-coderepo-gitea >/dev/null 2>&1; then
  TOKEN="$(gitea admin user generate-access-token --username "$ADMIN" \
    --token-name "coderepo-$(date +%Y%m%d%H%M%S)" --scopes all --raw | tail -n 1 | tr -d '\r\n')"
  [ -n "$TOKEN" ] || { echo "没拿到 Gitea 的管理员令牌" >&2; exit 1; }
  printf '%s' "$TOKEN" | kubectl -n atlas-system create secret generic atlas-coderepo-gitea --from-file=token=/dev/stdin
  unset TOKEN
  echo "已把管理员令牌放进 Secret atlas-coderepo-gitea。还要两步才会给用户开通 Git 账号："
  echo "  1. 运营中心「系统 → 系统参数」，代码仓库的 platform_gitea.url 填 https://${ATLAS_GITEA_HOST}"
  echo "  2. kubectl -n atlas-system rollout restart deploy/atlas-coderepo"
fi
echo "Gitea → https://${ATLAS_GITEA_HOST}/   SSH → ssh://git@${SSH_DOMAIN}:2222/<用户>/<仓库>.git（集群内网）"
