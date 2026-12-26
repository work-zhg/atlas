#!/usr/bin/env bash
set -euo pipefail

usage="用法（在部署平台的服务器上跑）：
  run.sh up   <产品的 itest 目录>     准备：测试 Pod、假的大模型、只读数据库账号
  run.sh test <产品的 itest 目录> …    跑用例，后面的参数原样给 pytest
  run.sh down <产品的 itest 目录> <结果放到哪个目录>
                                      收尾：取回截图，关掉临时企业，删掉上面准备的东西"

here="$(cd "$(dirname "$0")" && pwd)"
ns=atlas-itest
role=itest_ro

env_value() { sed -n "s/^$1=//p" "${ATLAS_ENV_FILE:-/opt/atlas/.env}" | tail -1; }
in_pod() { kubectl -n "$ns" exec itest -c tests -- "$@"; }
sql() { kubectl -n atlas-infra exec -i postgres-0 -- psql -U atlas -d "$1" -qAt -v ON_ERROR_STOP=1; }

copy_code() {
  in_pod sh -c 'rm -rf /work/lib /work/tests && mkdir -p /work/lib /work/tests'
  tar -C "$here" -cf - atlas_itest requirements.txt |
    kubectl -n "$ns" exec -i itest -c tests -- tar -C /work/lib -xf -
  tar -C "$1/tests" -cf - . | kubectl -n "$ns" exec -i itest -c tests -- tar -C /work/tests -xf -
}

grant_read() {
  local password=$1 tables=$2 db table
  sql postgres <<SQL
DO \$\$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$role') THEN CREATE ROLE $role; END IF;
END \$\$;
ALTER ROLE $role LOGIN PASSWORD '$password' VALID UNTIL '$(date -u -d '+2 days' +%F)' CONNECTION LIMIT 5;
SQL
  while IFS=. read -r db table; do
    sql "$db" <<SQL
GRANT CONNECT ON DATABASE $db TO $role;
GRANT USAGE ON SCHEMA public TO $role;
GRANT SELECT ON $table TO $role;
SQL
  done <"$tables"
}

revoke_read() {
  local tables=$1 db
  [ "$(sql postgres <<<"SELECT count(*) FROM pg_roles WHERE rolname = '$role'")" = 1 ] || return 0
  for db in $(cut -d. -f1 "$tables" | sort -u); do
    sql "$db" <<<"DROP OWNED BY $role"
  done
  sql postgres <<<"DROP ROLE $role"
}

up() {
  local product=$1 password
  password="$(openssl rand -hex 24)"
  grant_read "$password" "$product/tests/tables.txt"
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -
  DB_PASSWORD="$password" ADMIN_PASSWORD="$(env_value UC_ADMIN_PASSWORD)" \
    HOST="$(env_value ATLAS_PUBLIC_HOST)" SERVER_IP="$(env_value ATLAS_SERVER_IP)" \
    CODE="itest-$(date +%m%d%H%M)" python3 -c '
import json, os
e = os.environ
print(json.dumps({
    "base_url": "https://" + e["HOST"],
    "platform_tenant": "default",
    "platform_account": "admin",
    "platform_password": e["ADMIN_PASSWORD"],
    "company_code": e["CODE"],
    "model_url": "http://" + e["SERVER_IP"] + ":18080",
    "model_control_url": "http://127.0.0.1:4010",
    "db_host": "postgres.atlas-infra.svc.cluster.local",
    "db_port": 5432,
    "db_user": "itest_ro",
    "db_password": e["DB_PASSWORD"],
}))' | kubectl -n "$ns" create secret generic itest --from-file=config.json=/dev/stdin \
    --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  sed "s/\${ATLAS_SERVER_IP}/$(env_value ATLAS_SERVER_IP)/" "$here/pod.yaml" | kubectl -n "$ns" apply -f -
  kubectl -n "$ns" wait --for=condition=Ready pod/itest --timeout=300s
  copy_code "$product"
  in_pod sh -c 'python3 -m venv /work/venv && /work/venv/bin/pip install -q -r /work/lib/requirements.txt'
}

run_tests() {
  local product=$1
  shift
  copy_code "$product"
  in_pod sh -c 'cd /work/tests && exec /work/venv/bin/python -m pytest -p no:cacheprovider "$@"' pytest "$@"
}

down() {
  local product=$1 out=$2
  mkdir -p "$out"
  if in_pod test -d /work/report; then
    in_pod tar -C /work/report -cf - . | tar -C "$out" -xf -
  fi
  if in_pod test -f /work/company.json; then
    in_pod /work/venv/bin/python -m atlas_itest close
  fi
  kubectl delete namespace "$ns" --wait=true
  revoke_read "$product/tests/tables.txt"
}

case "${1:-}" in
  up) up "${2:?$usage}" ;;
  test) shift; run_tests "$@" ;;
  down) down "${2:?$usage}" "${3:?$usage}" ;;
  *) echo "$usage" >&2; exit 2 ;;
esac
