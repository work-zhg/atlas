#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

if [ -f .env ]; then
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
  if [ -n "${ATLAS_WAREHOUSE_S3_ACCESS_KEY:-}" ]; then
    kubectl -n $NS create secret generic atlas-warehouse-s3 --from-literal=access_key="$ATLAS_WAREHOUSE_S3_ACCESS_KEY" \
      --from-literal=secret_key="${ATLAS_WAREHOUSE_S3_SECRET_KEY:?}" --dry-run=client -o yaml | kubectl apply -f -
  else
    minio_account
  fi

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

minio_account() {
  : "${OSS_ACCESS_KEY_ID:?}" "${OSS_ACCESS_KEY_SECRET:?}"
  [ "$(kubectl -n $NS get secret atlas-warehouse-s3 -o jsonpath='{.metadata.labels.ready}' 2>/dev/null)" != true ] || return 0
  kubectl -n $NS delete job atlas-warehouse-bucket --ignore-not-found >/dev/null
  kubectl -n $NS create secret generic atlas-warehouse-s3 --from-literal=access_key="warehouse-$(openssl rand -hex 6)" \
    --from-literal=secret_key="$(openssl rand -hex 24)" --dry-run=client -o yaml | kubectl apply -f -
  kubectl -n $NS create secret generic atlas-warehouse-bucket \
    --from-literal=root="http://${OSS_ACCESS_KEY_ID}:${OSS_ACCESS_KEY_SECRET}@${ATLAS_OSS_ADDR}" \
    --dry-run=client -o yaml | kubectl apply -f -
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
  kubectl -n $NS delete job/atlas-warehouse-bucket secret/atlas-warehouse-bucket configmap/atlas-warehouse-bucket >/dev/null
  kubectl -n $NS label secret atlas-warehouse-s3 ready=true --overwrite
}

DP=(kubectl -n atlas-system exec -i deploy/atlas-dataplatform -c dataplatform -- python -m atlas_dataplatform)

init() {
  : "${ATLAS_PG_ADDR:?}"
  kubectl -n $NS rollout status statefulset/atlas-starrocks-fe --timeout=600s
  kubectl -n $NS rollout status statefulset/atlas-starrocks-cn --timeout=1800s
  local n replicas nodes=()
  replicas="$(kubectl -n $NS get statefulset atlas-starrocks-cn -o jsonpath='{.spec.replicas}')"
  for ((n = 0; n < replicas; n++)); do
    nodes+=(--compute-node "atlas-starrocks-cn-${n}.atlas-starrocks-cn.${NS}.svc.cluster.local:9050")
  done
  secret_value $NS atlas-starrocks-root password | "${DP[@]}" bootstrap "${nodes[@]}"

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

source_account() {
  local role="export_$1" password
  password="$(openssl rand -hex 24)"
  ${ATLAS_PG_EXEC:-docker exec -i atlas-pg} psql -U atlas -d "$2" -v ON_ERROR_STOP=1 -q \
    <<<"ALTER ROLE ${role} LOGIN PASSWORD '${password}';"
  printf '[{"code":"%s","host":"%s","port":%s,"database":"%s","account":"%s","password":"%s"}]' \
    "$1" "${ATLAS_PG_ADDR%:*}" "${ATLAS_PG_ADDR##*:}" "$2" "$role" "$password" | "${DP[@]}" sources register
}

case "${1:-}" in
  up) up ;;
  init) init ;;
  *) echo "用法：warehouse.sh up | init" >&2; exit 1 ;;
esac
