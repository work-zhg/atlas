#!/usr/bin/env bash
# 把全部服务和页面部署到 K8s：只更新变了的，没起来的自动退回上一版。
# 本机（Docker Desktop）直接跑它；服务器由 deploy/server/deploy.sh 带着那边的地址调它。
#
#   deploy/local/apply.sh                更新变了的
#   deploy/local/apply.sh plan           只看要更新哪些、为什么，不动集群
#   deploy/local/apply.sh report kms     只更新这几个（连同它们要的 Secret）
#
# 前置：make up（宿主的 PG / Redis / MinIO）、镜像已构建：
#   uv run --script scripts/images.py build                                # 全部服务和页面；没变的不重新构建
#   docker build -f docker/bridge/Dockerfile -t atlas-cli-bridge:0.4.0 .   # CLI 会话的 CLI 镜像
# 会话 Pod（原生沙箱、ACP）由 OpenSandbox 创建：先跑 deploy/local/opensandbox.sh。
#
# 每个服务要几个副本、多少内存、挂哪些 Secret：deploy/services/<服务>.yaml；模板在 deploy/charts/。
# 部署配置在 deploy/local/config/，系统参数的初始值在 deploy/local/params/，Secret 由 secrets.sh 建。
#
# ★ 数据平台默认不装：它要一套 StarRocks（入口节点、计算节点，至少 3 GB 内存）。.env 或环境变量里写
#   ATLAS_DATAPLATFORM=on 才部署（60-starrocks.yaml、warehouse.sh）；要先构建同步镜像：
#     docker build -f docker/seatunnel/Dockerfile -t atlas-seatunnel:2.3.13 docker/seatunnel
#
# ★ 监控告警平台、日志查询，和它们要的指标库、告警、日志库、采集器默认不装：ATLAS_ALERTING=on 才部署
#   （70-observability.yaml、observability.sh）。
#
# ★ 每个服务用自己的数据库、Redis 账号（config/accounts.yaml），由账号任务建，不用配。ATLAS_SEAL=on 时，全部服务
#   起来以后再收回公用账号（accounts.sh seal）：服务器部署打开；本机不打开，测试和 make serve 还要用 atlas/atlas。
set -euo pipefail
cd "$(dirname "$0")/../.."

[ -f .env ] || { echo "缺 .env"; exit 1; }
# shellcheck disable=SC1091
set -a; . ./.env; set +a
DATAPLATFORM="${ATLAS_DATAPLATFORM:-off}"
case "$DATAPLATFORM" in on|off) ;; *) echo "ATLAS_DATAPLATFORM 只能是 on 或 off"; exit 1 ;; esac
ALERTING="${ATLAS_ALERTING:-off}"
case "$ALERTING" in on|off) ;; *) echo "ATLAS_ALERTING 只能是 on 或 off"; exit 1 ;; esac
SEAL="${ATLAS_SEAL:-off}"
case "$SEAL" in on|off) ;; *) echo "ATLAS_SEAL 只能是 on 或 off"; exit 1 ;; esac
# 部署命令用 uv 跑；没装就用固定版本的那份
UV="$(command -v uv || scripts/tool.sh uv)"

# ── 这个集群里的地址 ────────────────────────────────────────────────
# Pod 网段：沙箱出站到集群外的放行要除掉它（08-sandbox-network.yaml）。
# 探测同 egress-rules.sh：有 Calico 读它的 IP 池（不按节点的 podCIDR 分配），没有用各节点的 podCIDR；
# 也可以用 SANDBOX_POD_CIDRS="10.42.0.0/16" 手动指定
pod_cidrs="${SANDBOX_POD_CIDRS:-}"
if [ -z "$pod_cidrs" ]; then
  pod_cidrs="$(kubectl get ippools.crd.projectcalico.org \
    -o jsonpath='{range .items[*]}{.spec.cidr}{"\n"}{end}' 2>/dev/null || true)"
  [ -n "$pod_cidrs" ] || pod_cidrs="$(kubectl get nodes \
    -o jsonpath='{range .items[*]}{.spec.podCIDRs[*]}{"\n"}{end}' | tr ' ' '\n')"
fi
pod_cidrs="$(printf '%s\n' $pod_cidrs | sed '/^$/d' | sort -u | paste -sd, -)"
[ -n "$pod_cidrs" ] || { echo "取不到 Pod 网段，用 SANDBOX_POD_CIDRS 指定" >&2; exit 1; }

# ★ 宿主地址用 LAN IP，不用 host.docker.internal —— 后者会被 Docker Desktop
#   转发到宿主 loopback，命中绑在 127.0.0.1 的本机服务而不是 compose 那个。
HOST_IP="${ATLAS_HOST_IP:-$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1)}"
[ -n "$HOST_IP" ] || { echo "取不到宿主 LAN IP，手动给 ATLAS_HOST_IP="; exit 1; }
echo "宿主地址 = $HOST_IP"

# 依赖服务的地址。本机默认是宿主上 compose 的端口；服务器部署（deploy/server/deploy.sh）换成集群内的服务名。
# ★ 配置里统一写 __HOST_IP__:<compose 端口>（deploy/local/config），按端口换成各自的地址
PG_ADDR="${ATLAS_PG_ADDR:-${HOST_IP}:5433}"
REDIS_ADDR="${ATLAS_REDIS_ADDR:-${HOST_IP}:6380}"
OSS_ADDR="${ATLAS_OSS_ADDR:-${HOST_IP}:9000}"
QDRANT_ADDR="${ATLAS_QDRANT_ADDR:-${HOST_IP}:6333}"
OTEL_ADDR="${ATLAS_OTEL_ADDR:-${HOST_IP}:4318}"
# 平台自己的网段（atlas_netguard，报表的分析库不能落在里面）：Pod 网段（上面探测的）、Service 网段、
# 各节点的地址、宿主地址。Service 网段的探测同 egress-rules.sh；PLATFORM_CIDRS="a,b" 手动指定
platform_cidrs="${PLATFORM_CIDRS:-}"
if [ -z "$platform_cidrs" ]; then
  svc_cidrs="$(kubectl get servicecidrs -o jsonpath='{range .items[*]}{.spec.cidrs[*]}{"\n"}{end}' 2>/dev/null \
    | tr ' ' '\n' || true)"
  [ -n "$svc_cidrs" ] || svc_cidrs="$(kubectl create service clusterip atlas-cidr-probe --tcp=80:80 \
    --clusterip=1.1.1.1 --dry-run=server -o name 2>&1 \
    | sed -n 's/.*valid IPs is \([0-9a-f.:/,]*\).*/\1/p' | tr ',' '\n' || true)"
  [ -n "$svc_cidrs" ] || { echo "取不到 Service 网段，用 PLATFORM_CIDRS 指定" >&2; exit 1; }
  node_ips="$(kubectl get nodes -o jsonpath='{range .items[*].status.addresses[?(@.type=="InternalIP")]}{.address}{"\n"}{end}{range .items[*].status.addresses[?(@.type=="ExternalIP")]}{.address}{"\n"}{end}')"
  platform_cidrs="$( { printf '%s\n' ${pod_cidrs//,/ } $svc_cidrs
    printf '%s\n' $node_ips "$HOST_IP" | awk 'NF && /\//{print; next} NF && /:/{print $0"/128"; next} NF{print $0"/32"}'
  } | sed '/^$/d' | sort -u | paste -sd, -)"
fi
PLATFORM_NETWORKS="[\"${platform_cidrs//,/\",\"}\"]"
echo "平台网段 = $PLATFORM_NETWORKS"
PUBLIC_ORIGIN="${ATLAS_PUBLIC_ORIGIN:-http://localhost:8080}"
# 对外是 HTTPS 时登录 Cookie 加 Secure（用户中心）
case "$PUBLIC_ORIGIN" in https://*) PUBLIC_HTTPS=true ;; *) PUBLIC_HTTPS=false ;; esac
release() {  # release <plan|apply> [服务…]
  local options=(--images "${ATLAS_IMAGES:-docker}"
    --replace "__HOST_IP__:5433=${PG_ADDR}" --replace "__HOST_IP__:6380=${REDIS_ADDR}"
    --replace "__HOST_IP__:9000=${OSS_ADDR}" --replace "__HOST_IP__:6333=${QDRANT_ADDR}"
    --replace "__HOST_IP__:4318=${OTEL_ADDR}" --replace "__HOST_IP__=${HOST_IP}"
    --replace "__PUBLIC_ORIGIN__=${PUBLIC_ORIGIN}" --replace "__PUBLIC_HTTPS__=${PUBLIC_HTTPS}"
    --replace "__PLATFORM_NETWORKS__=${PLATFORM_NETWORKS}")
  [ "$DATAPLATFORM" = on ] || options+=(--without dataplatform)
  [ "$ALERTING" = on ] || options+=(--without monitoring --without logquery)
  "$UV" run --quiet --script scripts/release.py "$@" "${options[@]}"
}
if [ "${1:-}" = plan ]; then release "$@"; exit; fi

# ── 服务之外的东西：命名空间、沙箱的网络、Secret ──────────────────────────
kubectl apply -f deploy/local/00-namespaces.yaml
sed "s#__POD_CIDRS__#${pod_cidrs}#" deploy/local/08-sandbox-network.yaml | kubectl apply -f -
deploy/local/secrets.sh
[ "$ALERTING" = off ] || deploy/local/observability.sh
# 多租户迁移把已有数据归到原平台租户（用户中心里的租户 uuid）。只在 .env 给了时建；
# 已经迁移过的库不再需要它
if [ -n "${TENANT_BACKFILL_UUID:-}" ]; then
  kubectl -n atlas-system create configmap atlas-tenancy \
    --from-literal=backfill_uuid="${TENANT_BACKFILL_UUID}" \
    --dry-run=client -o yaml | kubectl apply -f -
fi
# 报表平台的系统预置看板（主机与容器）：登记指标库、装进平台企业，内容没变就不动。平台企业还没开通报表平台时
# 自己跳过，开通以后再跑一次本脚本就有了。★ 装不上只提醒：看板没装好不该让整次部署算失败
report_presets() {
  [ "$ALERTING" = on ] || return 0
  kubectl -n atlas-system exec deploy/atlas-report -c report -- \
    python -m atlas_report presets --prometheus http://atlas-prometheus.atlas-observability:9090 \
    || echo "★ 报表平台的预置看板没装上，原因在上面；修好以后再跑 deploy/local/apply.sh report" >&2
}
if [ $# -gt 0 ]; then
  release apply "$@"
  case " $* " in *" report "*) report_presets ;; esac
  exit
fi
# 分析库要起一两分钟：先放下去，最后再初始化（warehouse.sh init）
if [ "$DATAPLATFORM" = on ]; then
  sed "s#__HOST_IP__#${HOST_IP}#" deploy/local/09-sync-network.yaml | kubectl apply -f -
  ATLAS_HOST_IP="$HOST_IP" ATLAS_OSS_ADDR="$OSS_ADDR" deploy/local/warehouse.sh up
fi

# ── 服务和页面 ────────────────────────────────────────────────────
release apply
# 沙箱、会话 Pod 挂对象存储用的账号：账号任务建好了，抄一份给挂载的组件（05-csi-s3.yaml）。
# 已经挂着的不受影响，新挂的才用它
storage_login() { kubectl -n atlas-system get secret atlas-oss-sandbox -o jsonpath="{.data.$1}" | base64 --decode; }
kubectl -n kube-system create secret generic atlas-oss-csi \
  --from-literal=accessKeyID="$(storage_login username)" \
  --from-literal=secretAccessKey="$(storage_login password)" \
  --from-literal=endpoint="http://${OSS_ADDR}" --from-literal=region="${OSS_REGION:-us-east-1}" \
  --dry-run=client -o yaml | kubectl apply -f -
# 以前留下、现在没人用的：三个页面共用的一个 Pod、迁移任务、改了名的 ConfigMap，装着对象存储管理员口令的
# 两个 Secret。新的都起来了才删
kubectl -n atlas-system delete --ignore-not-found deployment/atlas-frontends service/atlas-frontends \
  ingress/atlas-frontends job/atlas-server-migrate configmap/atlas-params-atlas \
  secret/atlas-server-creds secret/atlas-oss-creds

# ── 全部起来以后 ───────────────────────────────────────────────────
if [ "$DATAPLATFORM" = on ]; then
  # 登记计算节点、建库和账号、登记业务库（业务服务都起来了，导出视图才有）
  ATLAS_PG_ADDR="$PG_ADDR" deploy/local/warehouse.sh init
fi
# 各应用存的机密从旧列搬到 KMS（design-kms.html 接入 3）：只做新列还空着的，搬完一次以后每次都是 0 条。
# 下个版本删旧列之前，确认这里一直是 0 条
kubectl -n atlas-system exec deploy/atlas-modelgateway -c modelgateway -- \
  python -m atlas_modelgateway kms-migrate
kubectl -n atlas-system exec deploy/atlas-mcpgateway -c mcpgateway -- \
  python -m atlas_mcpgateway kms-migrate
kubectl -n atlas-system exec deploy/atlas-server -c server -- python -m atlas_agent kms-migrate
report_presets
# 全部服务都换成自己的账号了：收回公用账号。★ 之后退回用公用账号的旧版本，要先跑 accounts.sh seal --undo
[ "$SEAL" = off ] || deploy/local/accounts.sh seal
echo "后端和页面只经 API 网关对外（infra-platform/gateway，宿主机上的 OpenResty）；"
echo "运维直连用 kubectl -n atlas-system port-forward svc/<服务> <端口>（评测见 forward.sh）"
