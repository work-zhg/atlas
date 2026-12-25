#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

[ "$(id -u)" = 0 ] || { echo "要以 root 运行"; exit 1; }
[ -r /etc/kubernetes/admin.conf ] || { echo "要在服务器（K8s 节点）上运行"; exit 1; }
export KUBECONFIG=/etc/kubernetes/admin.conf
[ -f .env ] || { echo "缺 .env"; exit 1; }
# shellcheck disable=SC1091
set -a; . ./.env; set +a
: "${ATLAS_PUBLIC_HOST:?.env 要写 ATLAS_PUBLIC_HOST}"
command -v helm >/dev/null || { echo "缺 helm（cluster-setup.sh 装的）"; exit 1; }
HOST="$ATLAS_PUBLIC_HOST"
INGRESS_IP="$(awk '$1 == "clusterIP:" {print $2}' deploy/server/traefik-values.yaml)"

echo "── 1. OpenResty 镜像、certbot、systemd 服务"
deploy/server/gateway.sh install

echo "── 2. 部署新版"
ATLAS_GATEWAY_CUTOVER=1 ATLAS_PUBLIC_SCHEME=https deploy/server/deploy.sh app

echo "── 3. Traefik 退回集群内（ClusterIP ${INGRESS_IP}）"
old_ip="$(kubectl -n traefik get svc traefik -o jsonpath='{.spec.clusterIP}' 2>/dev/null || true)"
[ -z "$old_ip" ] || [ "$old_ip" = "$INGRESS_IP" ] || kubectl -n traefik delete svc traefik
helm repo update traefik >/dev/null
helm upgrade --install traefik traefik/traefik --version 42.0.0 -n traefik --create-namespace \
  -f deploy/server/traefik-values.yaml
kubectl -n traefik rollout status deploy/traefik --timeout=180s
for _ in $(seq 60); do
  [ -z "$(kubectl -n traefik get pods -o jsonpath='{.items[*].spec.containers[*].ports[*].hostPort}')" ] && break
  sleep 2
done
code="$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: uc.internal.techstz.com' \
  "http://${INGRESS_IP}/api/v1/auth/jwks" || true)"
[ "$code" = 200 ] || { echo "✗ 宿主机经内部 Ingress 取不到用户中心的公钥集（${code}）：kubectl get ingress -A 核对"; exit 1; }
echo "内部 Ingress 通了"

echo "── 4. 证书与网关"
deploy/server/gateway.sh cert

echo "── 5. 检查"
for _ in $(seq 15); do curl -fs http://127.0.0.1:8081/readyz >/dev/null && break; sleep 2; done
deploy/server/gateway.sh status
check() {
  local got
  got="$(curl -s -o /dev/null -w '%{http_code}' --resolve "${HOST}:443:127.0.0.1" "https://${HOST}$1" || true)"
  printf '  %-28s %s（期望 %s）\n' "$1" "$got" "$2"
  [ "$got" = "$2" ]
}
ok=1
check /atlas-ui 200 || ok=0
check /uc-ui/login 200 || ok=0
check /atlas/v1/threads 401 || ok=0
check /uc/api/v1/auth/jwks 200 || ok=0
[ "$ok" = 1 ] || { echo "✗ 有地址不对：journalctl -u atlas-gateway、/var/log/atlas-gateway/ 看原因"; exit 1; }
echo "✓ 切换完成：https://${HOST}/（跳 /atlas-ui/）；统一登录 https://${HOST}/uc-ui/login"
echo "  运营中心 https://${HOST}/opscenter-ui/：系统租户的 admin 登录（临时密码见第 2 步的输出），在用户中心给运营人员授运营模块"
