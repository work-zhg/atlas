#!/usr/bin/env bash
# 建各服务要的 K8s Secret。apply.sh 每次部署都跑；也可以单独跑：重复跑不会换掉已经生成的。
#
# ★ 凭据从仓库根的 .env 读，或者在集群里现生成，建成 Secret —— 不进任何 YAML，因为 YAML 会进 git。
# ★ 每个 Secret 挂给哪个服务、当哪个设置用，写在 deploy/services/<服务>.yaml 的 secrets。
# ★ 数据库、Redis、对象存储的运行账号不在这里：账号任务建（deploy/services/accounts.yaml）。
set -euo pipefail
cd "$(dirname "$0")/../.."

[ -f .env ] || { echo "缺 .env"; exit 1; }
# shellcheck disable=SC1091
set -a; . ./.env; set +a

NS=atlas-system
# ★ create --dry-run=client | apply：幂等。直接 create 第二次会 AlreadyExists，
#   而 apply -f 一个 Secret 字面量又会把凭据写进临时文件。
put() { kubectl -n "$NS" create secret generic "$@" --dry-run=client -o yaml | kubectl apply -f -; }
# 集群里现在的值；还没有就是空的。★ 集群没答上来要停下，不能当成「没有」：会另生成一把盖掉现在的，
#   比如浏览器登录态的密钥一换，库里存的登录态就全解不开了
secret_value() { kubectl -n "$NS" get secret "$1" --ignore-not-found -o jsonpath="{.data.$2}" | base64 --decode; }

# 对象存储的管理员（.env 里的）：只给账号任务用，各服务用它建的账号
put atlas-storage-admin \
  --from-literal=username="${OSS_ACCESS_KEY_ID}" \
  --from-literal=password="${OSS_ACCESS_KEY_SECRET}"

# 向量库的口令：沿用集群里已有的，没有才新生成
QDRANT_KEY="$(secret_value atlas-qdrant api_key)"
[ -n "$QDRANT_KEY" ] || QDRANT_KEY="$(openssl rand -hex 24)"
put atlas-qdrant \
  --from-literal=api_key="${QDRANT_KEY}"

# 身份凭据（X-Identity-Grant）的签名密钥：Atlas 打开 CLI 会话时签、MCP 网关验，网关据此给上游写
# 这一轮的 auth-uid（知识库按它判权限）。.env 里有就用；没有就沿用集群里已有的；都没有才新生成。
GRANT_SECRET="${ATLAS_MCP_IDENTITY_GRANT_SECRET:-$(secret_value atlas-mcp-identity-grant secret)}"
[ -n "$GRANT_SECRET" ] || GRANT_SECRET="$(openssl rand -hex 24)"
put atlas-mcp-identity-grant \
  --from-literal=secret="${GRANT_SECRET}"

# 运营接口（/ops/v1）的签名密钥：每个系统一把，各系统的 ops_api_key 取自己那项，运营中心
# 取全部（system_keys，JSON）。沿用集群里已有的，没有才新生成；不放 .env。
# ★ 换某个系统的密钥：删掉 Secret 里那一项再跑本脚本，然后滚动重启那个系统和运营中心
OPS_ARGS=()
OPS_JSON=""
for sys_code in usercenter atlas knowledge skill mcpgateway modelgateway memory teamflow coderepo report \
    dataplatform devicegw monitoring logquery opscenter; do
  key="$(secret_value atlas-ops-keys "$sys_code")"
  [ -n "$key" ] || key="$(openssl rand -hex 32)"
  OPS_ARGS+=(--from-literal="${sys_code}=${key}")
  OPS_JSON="${OPS_JSON:+${OPS_JSON},}\"${sys_code}\":\"${key}\""
done
put atlas-ops-keys "${OPS_ARGS[@]}" \
  --from-literal=system_keys="{${OPS_JSON}}"

# 往报表平台登记连接的平台系统：每个一把签名密钥，报表平台拿全部（provider_keys，JSON），那个系统拿自己的。
# 现在只有数据平台。沿用集群里已有的，没有才新生成（没装数据平台也建，报表平台要挂它）
READER_KEY="$(secret_value atlas-report-providers dataplatform)"
[ -n "$READER_KEY" ] || READER_KEY="$(openssl rand -hex 32)"
put atlas-report-providers \
  --from-literal=dataplatform="${READER_KEY}" \
  --from-literal=provider_keys="{\"dataplatform\":\"${READER_KEY}\"}"

# 模型管理平台 + 模型网关：旧的本地信封加密主密钥（Fernet，逗号分隔）、
# 海外供应商的出网代理。.env 里有就用；没有就沿用集群里已有的；主密钥都没有才新生成。
# ★ 账号密钥已改交 KMS；主密钥只用来读还没搬过去的旧列（apply.sh 最后跑 kms-migrate）。下个版本删旧列之前不能丢
MODELGW_KEYS="${ATLAS_MODELGW_SECRET_KEYS:-$(secret_value atlas-modelgw-creds secret_keys)}"
[ -n "$MODELGW_KEYS" ] || MODELGW_KEYS="$(openssl rand -base64 32 | tr '+/' '-_')"
MODELGW_PROXY="${ATLAS_MODELGW_EGRESS_PROXY:-$(secret_value atlas-modelgw-creds egress_proxy)}"
put atlas-modelgw-creds \
  --from-literal=secret_keys="${MODELGW_KEYS}" \
  --from-literal=egress_proxy="${MODELGW_PROXY}"

# 用户中心签访问 JWT 的私钥（Ed25519，c4-model/apigateway/code-auth.html）：沿用集群里已有的，没有才新生成。
# ★ 丢了不要紧（只是所有人的访问令牌失效、前端自动刷新），但不要随便换：换钥要先发布新公钥，
#   见 usercenter 的 jwt_published_keys 说明。published_keys 是换钥时额外发布的公钥（JSON，平时为空）
UC_JWT_KEY="$(secret_value atlas-uc-jwt signing_key)"
[ -n "$UC_JWT_KEY" ] || UC_JWT_KEY="$(openssl genpkey -algorithm ed25519)"
UC_JWT_PUBLISHED="$(secret_value atlas-uc-jwt published_keys)"
[ -n "$UC_JWT_PUBLISHED" ] || UC_JWT_PUBLISHED='{}'
put atlas-uc-jwt \
  --from-literal=signing_key="${UC_JWT_KEY}" \
  --from-literal=published_keys="${UC_JWT_PUBLISHED}"

# KMS 的根密钥（c4-model/kms/code-material.html）：一行一把「编号=32 字节的 base64」，第一把是当前的。不放 .env。
# ★ 只在 Secret 不存在时生成 r1，存在就绝不碰 —— 不用上面「读不到就新生成再 apply」的写法：kubectl 一次读失败
#   就会覆盖掉现有的根密钥，KMS 库里的材料从此全部解不开 = 各应用存的密文都找不回来。
#   （查询本身失败时 create 会报 AlreadyExists，set -e 停下，不会覆盖）
# ★ 首次生成后把 Secret 离线备份一份。换根不在这里做：步骤见 deploy/services/kms.yaml 顶部
if ! kubectl -n "$NS" get secret atlas-kms-root >/dev/null 2>&1; then
  kubectl -n "$NS" create secret generic atlas-kms-root \
    --from-literal=root_keys="r1=$(openssl rand -base64 32)"
  echo "已生成 KMS 根密钥 r1（Secret atlas-kms-root）：现在就离线备份一份"
fi

# 数据库、Redis 的管理员口令：只给账号任务用。
# ★ 同上，只在 Secret 不存在时生成，存在就绝不碰：收回公用账号以后，库里的管理员口令就是它。
#   真丢了：进数据库的 Pod 用 psql -U atlas 改（在 Pod 里连不要口令）；Redis 删掉 /data/users.acl 再重启
if ! kubectl -n "$NS" get secret atlas-accounts >/dev/null 2>&1; then
  kubectl -n "$NS" create secret generic atlas-accounts \
    --from-literal=database_admin_password="$(openssl rand -hex 24)" \
    --from-literal=redis_admin_password="$(openssl rand -hex 24)"
fi

# 设备网关的内部令牌（atlas-server 连会话流、调 /internal 时带上）：沿用集群里已有的，没有才新生成
DEVICEGW_TOKEN="$(secret_value atlas-devicegw internal_token)"
[ -n "$DEVICEGW_TOKEN" ] || DEVICEGW_TOKEN="$(openssl rand -hex 24)"
put atlas-devicegw \
  --from-literal=internal_token="${DEVICEGW_TOKEN}"

# 监控告警平台：Alertmanager 转告警时带的令牌，沿用集群里已有的，没有才新生成；其余从 .env 来，没有就空着
# （没有运维群机器人的地址，通知只会记下来、发不出去）
ALERT_TOKEN="$(secret_value atlas-monitoring alert_token)"
[ -n "$ALERT_TOKEN" ] || ALERT_TOKEN="$(openssl rand -hex 24)"
MONITORING_ARGS=(--from-literal=alert_token="${ALERT_TOKEN}")
[ -z "${ATLAS_OPS_BOT_URL:-}" ] || MONITORING_ARGS+=(--from-literal=ops_bot_url="${ATLAS_OPS_BOT_URL}")
[ -z "${ATLAS_SMTP_PASSWORD:-}" ] || MONITORING_ARGS+=(--from-literal=smtp_password="${ATLAS_SMTP_PASSWORD}")
if [ -n "${ATLAS_ALERT_SQL_USER:-}" ]; then
  MONITORING_ARGS+=(--from-literal=analytics_user="${ATLAS_ALERT_SQL_USER}"
    --from-literal=analytics_password="${ATLAS_ALERT_SQL_PASSWORD:?写了 ATLAS_ALERT_SQL_USER 就要写它的密码}")
fi
put atlas-monitoring "${MONITORING_ARGS[@]}"

# 沙箱浏览器（c4-model/agent/browser/design-browser.html）：登录态的加密密钥（{版本: base64 32 字节}）、
# 画面口令的派生密钥。沿用集群里已有的，没有才新生成。
# ★ 登录态密钥设了就不能丢：丢了库里存的登录态就解不开。换钥匙是加一个新版本、旧的留着
BROWSER_KEYS="$(secret_value atlas-browser state_keys)"
[ -n "$BROWSER_KEYS" ] || BROWSER_KEYS="{\"1\": \"$(openssl rand -base64 32)\"}"
BROWSER_VIEW="$(secret_value atlas-browser view_secret)"
[ -n "$BROWSER_VIEW" ] || BROWSER_VIEW="$(openssl rand -hex 24)"
put atlas-browser \
  --from-literal=state_keys="${BROWSER_KEYS}" \
  --from-literal=view_secret="${BROWSER_VIEW}"
