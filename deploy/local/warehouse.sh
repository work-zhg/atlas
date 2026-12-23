#!/usr/bin/env bash
# 数据平台的分析库（60-starrocks.yaml）和初始化。apply.sh 在 ATLAS_DATAPLATFORM=on 时调；也可以单独跑，
# 每一步都能重复做。
#
#   deploy/local/warehouse.sh up      建桶、Secret，部署 StarRocks（不等它起来）
#   deploy/local/warehouse.sh init    等 StarRocks 起来 → 登记计算节点、建库和平台账号 → 给每个业务库建
#                                     只读账号、登记到数据平台。加了计算节点（改 replicas）之后也跑它
#
# 要改的（环境变量或 .env）：
#   ATLAS_WAREHOUSE_FE_MEMORY  入口节点内存上限，默认 2Gi（Java 堆取它的六成）
#   ATLAS_WAREHOUSE_CN_MEMORY  计算节点内存上限，默认 4Gi
#   ATLAS_WAREHOUSE_CACHE_SIZE 计算节点本地缓存最多用多少磁盘，默认 20G
#   ATLAS_WAREHOUSE_S3_ACCESS_KEY / _SECRET_KEY   对象存储里只管桶 atlas-warehouse 的一把密钥。不给就在
#                              MinIO 上建一个；用云厂商的对象存储时先建好桶和密钥，再填这两个
#   ATLAS_PG_EXEC              怎么进业务库所在的 PostgreSQL，默认 docker exec -i atlas-pg（本机 compose）
set -euo pipefail
cd "$(dirname "$0")/../.."

if [ -f .env ]; then
  # .env 里的不盖掉调用方给的
  given="$(export -p)"
  # shellcheck disable=SC1091
  set -a; . ./.env; set +a
  eval "$given"
fi
NS=atlas-warehouse
secret_value() { kubectl -n "$1" get secret "$2" -o jsonpath="{.data.$3}" 2>/dev/null | base64 --decode || true; }

up() {
  : "${ATLAS_HOST_IP:?}" "${ATLAS_OSS_ADDR:?}"
  local fe_memory class
  # ── 对象存储的密钥：单独一把，只碰得到 atlas-warehouse 这个桶。平台的主密钥还管着会话文件、知识库，不给分析库
  if [ -n "${ATLAS_WAREHOUSE_S3_ACCESS_KEY:-}" ]; then
    kubectl -n $NS create secret generic atlas-warehouse-s3 --from-literal=access_key="$ATLAS_WAREHOUSE_S3_ACCESS_KEY" \
      --from-literal=secret_key="${ATLAS_WAREHOUSE_S3_SECRET_KEY:?}" --dry-run=client -o yaml | kubectl apply -f -
  else
    minio_account
  fi

  # ── root 密码：只在没有时生成，存在就绝不碰（换掉 Secret 不等于换掉库里的密码，之后谁都进不去）
  if ! kubectl -n $NS get secret atlas-starrocks-root >/dev/null 2>&1; then
    kubectl -n $NS create secret generic atlas-starrocks-root --from-literal=password="$(openssl rand -hex 24)"
  fi

  fe_memory="${ATLAS_WAREHOUSE_FE_MEMORY:-2Gi}"
  class="$(kubectl get storageclass -o name | sed -n 's#.*/\(local-path-retain\)$#\1#p')"
  [ -n "$class" ] || class="$(kubectl get storageclass \
    -o jsonpath='{range .items[?(@.metadata.annotations.storageclass\.kubernetes\.io/is-default-class=="true")]}{.metadata.name}{"\n"}{end}' | head -1)"
  [ -n "$class" ] || { echo "集群里没有默认的 StorageClass" >&2; exit 1; }
  render() {
    sed -e "s#__OSS_ADDR__#${ATLAS_OSS_ADDR}#g" -e "s#__HOST_IP__#${ATLAS_HOST_IP}#g" \
        -e "s#__WAREHOUSE_FE_HEAP_MB__#$(($(mebibytes "$fe_memory") * 6 / 10))#g" \
        -e "s#__WAREHOUSE_FE_MEMORY__#${fe_memory}#g" \
        -e "s#__WAREHOUSE_CN_MEMORY__#${ATLAS_WAREHOUSE_CN_MEMORY:-4Gi}#g" \
        -e "s#__WAREHOUSE_CACHE_SIZE__#${ATLAS_WAREHOUSE_CACHE_SIZE:-20G}#g" \
        -e "s#__WAREHOUSE_STORAGE_CLASS__#${class}#g" deploy/local/60-starrocks.yaml
  }
  # 配置变了才重启：把两个 ConfigMap 的摘要写进 Pod 模板
  local sum
  sum="$(render | sed '/^kind: Service$/,$d' | openssl dgst -sha256 -r | cut -c1-16)"
  render | sed "s#__WAREHOUSE_CONFIG_SUM__#${sum}#g" | kubectl apply -f -
}

mebibytes() {
  case "$1" in
    *Gi) echo $((${1%Gi} * 1024)) ;;
    *Mi) echo "${1%Mi}" ;;
    *) echo "内存写成 2Gi 或 2048Mi 这样：$1" >&2; return 1 ;;
  esac
}

# 在 MinIO 上建桶，建一个只碰得到这个桶的用户，密钥放进 Secret atlas-warehouse-s3。全部做完才打上 ready 标签；
# 中途断了，下次换一把新密钥从头来
minio_account() {
  : "${OSS_ACCESS_KEY_ID:?}" "${OSS_ACCESS_KEY_SECRET:?}"
  [ "$(kubectl -n $NS get secret atlas-warehouse-s3 -o jsonpath='{.metadata.labels.ready}' 2>/dev/null)" != true ] || return 0
  kubectl -n $NS delete job atlas-warehouse-bucket --ignore-not-found >/dev/null
  kubectl -n $NS create secret generic atlas-warehouse-s3 --from-literal=access_key="warehouse-$(openssl rand -hex 6)" \
    --from-literal=secret_key="$(openssl rand -hex 24)" --dry-run=client -o yaml | kubectl apply -f -
  kubectl -n $NS create secret generic atlas-warehouse-bucket \
    --from-literal=root="http://${OSS_ACCESS_KEY_ID}:${OSS_ACCESS_KEY_SECRET}@${ATLAS_OSS_ADDR}" \
    --dry-run=client -o yaml | kubectl apply -f -
  # 镜像里只有 mc、没有 shell：一步一个容器，按顺序跑
  local mc="${ATLAS_MC_IMAGE:-$(sed -n 's/^ *image: \(cgr.dev\/chainguard\/minio-client@sha256:[0-9a-f]*\)$/\1/p' deploy/server/10-infra.yaml | head -1)}"
  kubectl apply -f - <<YAML
apiVersion: v1
kind: ConfigMap
metadata: {name: atlas-warehouse-bucket, namespace: $NS}
data:
  policy.json: |
    {"Version": "2012-10-17", "Statement": [
      {"Effect": "Allow", "Action": ["s3:ListBucket", "s3:GetBucketLocation", "s3:ListBucketMultipartUploads"],
       "Resource": ["arn:aws:s3:::atlas-warehouse"]},
      {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject",
                                     "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"],
       "Resource": ["arn:aws:s3:::atlas-warehouse/*"]}]}
---
apiVersion: batch/v1
kind: Job
metadata: {name: atlas-warehouse-bucket, namespace: $NS}
spec:
  backoffLimit: 6
  template:
    spec:
      restartPolicy: Never
      enableServiceLinks: false
      automountServiceAccountToken: false
      initContainers:
        - name: bucket
          image: $mc
          args: [mb, --ignore-existing, w/atlas-warehouse]
          env: &env
            - name: MC_HOST_w
              valueFrom: {secretKeyRef: {name: atlas-warehouse-bucket, key: root}}
            - name: ACCESS_KEY
              valueFrom: {secretKeyRef: {name: atlas-warehouse-s3, key: access_key}}
            - name: SECRET_KEY
              valueFrom: {secretKeyRef: {name: atlas-warehouse-s3, key: secret_key}}
        - name: policy
          image: $mc
          args: [admin, policy, create, w, atlas-warehouse, /policy/policy.json]
          env: *env
          volumeMounts: [{name: policy, mountPath: /policy}]
        - name: user
          image: $mc
          args: [admin, user, add, w, \$(ACCESS_KEY), \$(SECRET_KEY)]
          env: *env
      containers:
        - name: attach
          image: $mc
          args: [admin, policy, attach, w, atlas-warehouse, --user, \$(ACCESS_KEY)]
          env: *env
      volumes:
        - {name: policy, configMap: {name: atlas-warehouse-bucket}}
YAML
  kubectl -n $NS wait --for=condition=complete job/atlas-warehouse-bucket --timeout=180s \
    || { kubectl -n $NS logs job/atlas-warehouse-bucket --all-containers --tail=20 >&2; exit 1; }
  # 里面有对象存储的主密钥：用完就删
  kubectl -n $NS delete job/atlas-warehouse-bucket secret/atlas-warehouse-bucket configmap/atlas-warehouse-bucket >/dev/null
  kubectl -n $NS label secret atlas-warehouse-s3 ready=true --overwrite
}

DP=(kubectl -n atlas-system exec -i deploy/atlas-dataplatform -c dataplatform -- python -m atlas_dataplatform)

init() {
  : "${ATLAS_PG_ADDR:?}"
  kubectl -n $NS rollout status statefulset/atlas-starrocks-fe --timeout=600s
  # 首次拉镜像要几分钟（1 GB 以上），在这里等；bootstrap 只等节点登记上来
  kubectl -n $NS rollout status statefulset/atlas-starrocks-cn --timeout=1800s
  local n replicas nodes=()
  replicas="$(kubectl -n $NS get statefulset atlas-starrocks-cn -o jsonpath='{.spec.replicas}')"
  for ((n = 0; n < replicas; n++)); do
    nodes+=(--compute-node "atlas-starrocks-cn-${n}.atlas-starrocks-cn.${NS}.svc.cluster.local:9050")
  done
  secret_value $NS atlas-starrocks-root password | "${DP[@]}" bootstrap "${nodes[@]}"

  # ── 业务库：每个库一个只读账号，只看得到 export 这个 schema。已经登记、读得到的不动
  local known pair code db
  known="$("${DP[@]}" sources list)"
  for pair in usercenter:atlas_usercenter modelgateway:atlas_modelgateway atlas:atlas; do
    code="${pair%%:*}" db="${pair#*:}"
    if [ "$(python3 -c 'import json, sys
print(next((s["status"] for s in json.loads(sys.argv[1]) if s["code"] == sys.argv[2]), "none"))' \
        "$known" "$code")" = ok ]; then
      echo "业务库 ${code} 已登记"
      continue
    fi
    source_account "$code" "$db"
  done
}

source_account() {  # $1 编码 $2 库名
  local role="export_$1" password
  password="$(openssl rand -hex 24)"
  # ★ 默认权限：导出视图每次迁移都撤掉重建，重建后不用再授权。它只管 atlas 这个用户以后建的
  ${ATLAS_PG_EXEC:-docker exec -i atlas-pg} psql -U atlas -d "$2" -v ON_ERROR_STOP=1 -q <<SQL
SELECT 'CREATE ROLE ${role}' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${role}') \gexec
ALTER ROLE ${role} LOGIN PASSWORD '${password}' CONNECTION LIMIT 20 NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
ALTER ROLE ${role} SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE $2 TO ${role};
GRANT USAGE ON SCHEMA export TO ${role};
GRANT SELECT ON ALL TABLES IN SCHEMA export TO ${role};
ALTER DEFAULT PRIVILEGES IN SCHEMA export GRANT SELECT ON TABLES TO ${role};
SQL
  printf '[{"code":"%s","host":"%s","port":%s,"database":"%s","account":"%s","password":"%s"}]' \
    "$1" "${ATLAS_PG_ADDR%:*}" "${ATLAS_PG_ADDR##*:}" "$2" "$role" "$password" | "${DP[@]}" sources register
}

case "${1:-}" in
  up) up ;;
  init) init ;;
  *) echo "用法：warehouse.sh up | init" >&2; exit 1 ;;
esac
