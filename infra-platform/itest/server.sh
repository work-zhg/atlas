#!/usr/bin/env bash
set -euo pipefail

usage="用法（在部署平台的服务器上跑）：
  server.sh grant  <放口令的文件>   建只读数据库账号，按各产品的 tables.txt 授权；加了表再跑一次
  server.sh fakes                   起假的 MCP 服务和两台测试用的 Gitea
  server.sh database                起报表平台用的测试数据库，账号的密码在 Secret itest-db 里
  server.sh clean                   删掉上面三样"

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
ns=atlas-itest
role=itest_ro

sql() { kubectl -n atlas-infra exec -i postgres-0 -- psql -U atlas -d "$1" -qAt -v ON_ERROR_STOP=1; }
tables() { cat "$root"/*/itest/tests/tables.txt | sort -u; }

grant() {
  local file=$1 db table columns
  umask 077
  [ -s "$file" ] || openssl rand -hex 24 >"$file"
  sql postgres <<SQL
DO \$\$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$role') THEN CREATE ROLE $role; END IF;
END \$\$;
ALTER ROLE $role LOGIN PASSWORD '$(cat "$file")' VALID UNTIL '$(date -u -d '+2 days' +%F)' CONNECTION LIMIT 5;
SQL
  while IFS=. read -r db table; do
    [ -n "$db" ] || continue
    columns="$(sed -n 's/^[^(]*\((.*)\)$/\1/p' <<<"$table")"
    sql "$db" <<<"GRANT CONNECT ON DATABASE $db TO $role; GRANT USAGE ON SCHEMA public TO $role; GRANT SELECT $columns ON ${table%%(*} TO $role;"
  done < <(tables)
}

fakes() {
  local ip
  ip="$(sed -n 's/^ATLAS_SERVER_IP=//p' "${ATLAS_ENV_FILE:-/opt/atlas/.env}" | tail -1)"
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -
  kubectl -n "$ns" get secret fake-tools >/dev/null 2>&1 ||
    openssl rand -hex 16 | tr -d '\n' | kubectl -n "$ns" create secret generic fake-tools --from-file=token=/dev/stdin
  kubectl -n "$ns" create configmap fake-tools --from-file=faketools.py="$here/atlas_itest/faketools.py" \
    --dry-run=client -o yaml | kubectl apply -f -
  sed "s/\${ATLAS_SERVER_IP}/$ip/g" "$here/fakes.yaml" | kubectl -n "$ns" apply -f -
  kubectl -n "$ns" wait --for=condition=Ready pod --all --timeout=300s
}

database() {
  local tests="$root/report/itest/tests"
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -
  kubectl -n "$ns" get secret itest-db >/dev/null 2>&1 ||
    kubectl -n "$ns" create secret generic itest-db \
      --from-literal=owner="$(openssl rand -hex 16)" \
      --from-literal=reader="$(openssl rand -hex 16)" \
      --from-literal=writer="$(openssl rand -hex 16)"
  kubectl -n "$ns" create configmap itest-db --from-file=1-accounts.sh="$tests/accounts.sh" \
    --from-file=2-orders.sql="$tests/orders.sql" --dry-run=client -o yaml | kubectl apply -f -
  kubectl -n "$ns" delete deployment itest-db --ignore-not-found --wait=true
  kubectl apply -f "$tests/postgres.yaml"
  kubectl -n "$ns" rollout status deployment/itest-db --timeout=120s
}

clean() {
  local db
  kubectl delete namespace "$ns" --ignore-not-found --wait=true
  [ "$(sql postgres <<<"SELECT count(*) FROM pg_roles WHERE rolname = '$role'")" = 1 ] || return 0
  for db in $(tables | cut -d. -f1 | sort -u); do
    sql "$db" <<<"DROP OWNED BY $role"
  done
  sql postgres <<<"DROP ROLE $role"
}

case "${1:-}" in
  grant) grant "${2:?$usage}" ;;
  fakes) fakes ;;
  database) database ;;
  clean) clean ;;
  *) echo "$usage" >&2; exit 2 ;;
esac
